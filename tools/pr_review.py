#!/usr/bin/env python3
"""One review per pull request (user decision 2026-10-15).

Reviews the whole PR range merge-base(main, head)..head with the repository's
read-only Gemini wrapper tools/gemini_review.py (Gemini 4 Neon since 2026-12-19, high since 2026-12-23,
model and read-only run verified by the wrapper),
then records the outcome on GitHub instead of in commits:

* a PR comment with the verdict, exact base/head SHAs, session and findings;
* a commit status ``gemini-review/gemini-4-neon-high`` on the exact head SHA, which
  ``_delivery.py`` checks before promoting that SHA to main.

Usage (clean checkout of the exact, already pushed codex/* head):
    python tools/pr_review.py                       # first round; opens the PR if missing
    python tools/pr_review.py --resume              # after fixing CONFIRMED findings
    python tools/pr_review.py --mode deep --ctx task.txt
    python tools/pr_review.py --pr 12               # backfill a PR (HEAD must equal its head)
    python tools/pr_review.py --pr 12 --worktree W --astra  # quota-pending PR, gpt-6.3-astra/medium
    python tools/pr_review.py --pending             # list PRs whose head is not approved
    python tools/pr_review.py --retry-record        # re-post a verdict GitHub did not accept
    python tools/pr_review.py --resume --rebuttal r.txt  # once per head: evidence for REJECTED findings

Exit codes: 0 APPROVE, 2 REQUEST_CHANGES, 3 quota pending, 1 blocked/error.
Quota pending is not approval; rerun when quota returns (same PR, same head).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
CONTEXT = "gemini-review/gemini-4-neon-high"   # 使用者 2026-12-23:xhigh 太花額度,改 high
#: 切換前的 context(新到舊):它們的 APPROVE 只代表「當時的規定下已審過」(--pending 不再列出);
#: 它們的 quota-pending 仍要以新模型補審。推 main 只認 CONTEXT(_delivery_review.py)。
LEGACY_CONTEXTS = ("gemini-review/gemini-4-neon-xhigh", "codex-review/gpt-6.3-astra", "codex-review/gpt-6.2-astra", "codex-review/gpt-6.1-sol")
LEGACY_CONTEXT = LEGACY_CONTEXTS[0]
MODEL = "gemini-4-neon"
EFFORT = "high"
REVIEWER = "Gemini"
#: 使用者 2026-12-24:Gemini 額度用完時,標記未審的 PR 可改由 GPT 補審(--astra);已合併的審過不必再審一次。
#: 寫在自己的 context,推 main 的 hook 不認它:尚未合併的 PR(補審產生的修正)可以先審,放行仍看上面的模型。
ASTRA = {"CONTEXT": "codex-review/gpt-6.3-astra", "MODEL": "gpt-6.3-astra", "EFFORT": "medium", "REVIEWER": "GPT"}
PRIMARY_CONTEXT = CONTEXT
MARKER = "<!-- codex-pr-review -->"
SHA = re.compile(r"^[0-9a-f]{40}$")
QUOTA = re.compile(r"usage limit|rate limit|try again at|quota", re.I)
BASE_IN_STATUS = re.compile(r"base=([0-9a-f]{40})")
# A quota/usage message that still says it is retrying did not end the run.
RETRYING = re.compile(r"retry|retrying|reconnect", re.I)
# Wording of an exhausted plan, as opposed to a transient rate limit.
EXHAUSTED = re.compile(r"usage limit|try again at|quota exceeded|insufficient_quota", re.I)
MAX_COMMENT = 60000
# Diff markers, indented or not (same contract as tools/codex_review.ps1): a rebuttal
# is evidence text and must never smuggle a patch into the reviewer prompt.
DIFF_MARKER = re.compile(r"^[ \t]*(diff --git[ \t]|@@|index [0-9a-f]+\.\.|(?:---|\+\+\+)[ \t]+\S)", re.M)


class Blocked(RuntimeError):
    pass


#: 補審歷史 PR 時被審的 worktree(--worktree);None = 審這份 checkout 本身。
TARGET: Path | None = None


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd or ROOT, text=True, encoding="utf-8").strip()


def backfill_target(path: str) -> Path:
    """補審歷史 PR 的 worktree(外審 PR #79)。審查工具與模型一律用目前這份 checkout:
    直接 checkout 舊 head 會連 pr_review.py / wrapper 一起退回舊版,用舊模型審、寫舊 context。
    只接受本 repo 的另一個 worktree,且必須乾淨。"""
    target = Path(path).resolve()
    try:
        top = Path(git("rev-parse", "--show-toplevel", cwd=target)).resolve()
        same = (Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=target)).resolve()
                == Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve())
    except (subprocess.CalledProcessError, OSError) as exc:
        raise Blocked(f"--worktree is not a git worktree: {path}") from exc
    if not same:
        raise Blocked("--worktree must be a worktree of this repository")
    if top == ROOT.resolve():
        raise Blocked("--worktree must be a separate worktree; the review tools stay in this checkout")
    if git("status", "--porcelain", "--untracked-files=all", cwd=top):
        raise Blocked("--worktree must be clean: the review covers committed history only")
    return top


def repository() -> str:
    repo = json.loads((ROOT / "_delivery_policy.json").read_text(encoding="utf-8"))["repository"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise Blocked("Invalid repository in _delivery_policy.json")
    return repo


def token() -> str:
    value = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if value:
        return value
    result = subprocess.run(
        ["git", "credential", "fill"], cwd=ROOT, input="protocol=https\nhost=github.com\n\n",
        text=True, capture_output=True, timeout=30,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "Never"},
    )
    found = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line).get("password", "")
    if result.returncode != 0 or not found:
        raise Blocked("No GitHub credential available (git credential helper or GH_TOKEN)")
    return found


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Blocked("GitHub API redirects are not accepted")


class API:
    def __init__(self, repo: str):
        self.repo = repo
        self.base = "https://api.github.com/repos/" + repo
        self.auth = token()

    def call(self, method: str, path: str, body: dict | None = None):
        if not path.startswith("/") or "://" in path:
            raise Blocked("Only relative repository API paths are accepted")
        request = urllib.request.Request(
            self.base + path, method=method,
            data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.auth, "User-Agent": "pr-review",
                     "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=60) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise Blocked(f"GitHub API {method} {path}: HTTP {exc.code} {exc.read()[:300]!r}") from exc
        return json.loads(raw) if raw else None


def bash() -> str:
    """Git for Windows' bash; System32\\bash.exe is WSL and cannot run the wrapper."""
    if os.name == "nt":
        exec_path = Path(git("--exec-path"))
        for parent in exec_path.parents:
            candidate = parent / "bin" / "bash.exe"
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("bash")
    if not found:
        raise Blocked("bash not found")
    return found


def wrapper() -> str:
    for rel in ("tools/gemini_review.py", "scripts/gemini_review.py"):
        if (ROOT / rel).is_file():
            return rel
    raise Blocked("No Gemini review wrapper (tools/ or scripts/gemini_review.py) in this repository")


def find_pr(api: API, branch: str, number: int | None) -> dict | None:
    if number:
        return api.call("GET", f"/pulls/{number}")
    owner = api.repo.split("/")[0]
    rows = api.call("GET", f"/pulls?state=open&base=main&head={owner}:{branch}")
    return rows[0] if rows else None


def open_pr(api: API, branch: str, base: str, head: str) -> dict:
    subjects = git("log", "--reverse", "--format=%s", f"{base}..{head}").splitlines()
    title = subjects[0] if len(subjects) == 1 else (subjects[0] if subjects else branch)
    body = ("Opened by tools/pr_review.py for one whole-PR review "
            f"(`{MODEL}` / `{EFFORT}`, read-only). The verdict is posted below and as the "
            f"`{CONTEXT}` commit status on the exact head SHA.\n\nCommits:\n"
            + "\n".join(f"- {s}" for s in subjects)
            + "\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)")
    return api.call("POST", "/pulls", {"title": title[:200], "head": branch, "base": "main", "body": body})


def provider_quota_error(raw: str) -> bool:
    """Quota only from the CLI's own terminal error, never from reviewed content.

    Agent messages and command output (for example a diff mentioning "quota")
    arrive as other JSON events and must not turn a failure into quota-pending.
    Quota-pending needs affirmative evidence that quota ended the run: the CLI's
    last output (wrapper lines aside) must itself be a quota error. A rate limit
    the CLI recovered from, followed by more activity, another error, a crash
    line or silence, is an ERROR (fail closed), never publishable quota-pending.
    The last line must also be terminal: a `turn.failed` event naming quota, or an
    error stating the plan is exhausted (usage limit / try again at); anything
    still retrying, or a bare transient rate-limit error, is not."""
    lines = [line.strip() for line in raw.splitlines()]
    lines = [line for line in lines if line and not line.startswith(("[codex-review]", "[gemini-review]"))]
    if not lines:
        return False
    text = lines[-1]
    try:
        event = json.loads(text)
    except ValueError:
        event = None
    if isinstance(event, dict):
        kind = event.get("type")
        if kind not in ("error", "turn.failed"):
            return False
        text = json.dumps(event.get("message") or event.get("error") or "", ensure_ascii=False)
        failed_turn = kind == "turn.failed"
    elif text.upper().startswith("ERROR"):
        failed_turn = False
    else:
        return False
    if RETRYING.search(text):
        return False
    return bool((QUOTA if failed_turn else EXHAUSTED).search(text))


def run_review(mode: str, base: str, head: str, ctx: str | None,
               resume_session: str | None, previous_head: str | None = None,
               rebuttal: str | None = None) -> tuple[str, str, str]:
    """Return (verdict, session_id, last_message)."""
    env = {**os.environ, "CODEX_REVIEW_TIP": head, "CODEX_REVIEW_BASE": base}
    env.pop("CODEX_REVIEW_TARGET", None)
    if TARGET is not None:
        env["CODEX_REVIEW_TARGET"] = str(TARGET)
    env.pop("CODEX_REVIEW_PREV_TIP", None)
    env.pop("CODEX_REVIEW_REBUTTAL_FILE", None)
    if resume_session and previous_head:
        # The wrapper must review every change since the last verdict, not only fixes.
        env["CODEX_REVIEW_PREV_TIP"] = previous_head
    if resume_session and rebuttal:
        # Evidence for findings Claude Code REJECTED; the reviewer re-checks it itself.
        env["CODEX_REVIEW_REBUTTAL_FILE"] = rebuttal
    args = ([bash(), "tools/codex_review.sh"] if MODEL == ASTRA["MODEL"]
            else [sys.executable, "-X", "utf8", wrapper()])
    args += ["resume", resume_session] if resume_session else [mode, base] + ([ctx] if ctx else [])
    state = ROOT / ".codex-review"
    # A wrapper that refuses before calling the CLI leaves the previous round's
    # files behind; they must never be read as this head's verdict or quota error.
    for stale in ("last_message.txt", "last_raw.log"):
        (state / stale).unlink(missing_ok=True)
    rc = subprocess.run(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL).returncode
    message = (state / "last_message.txt").read_text(encoding="utf-8", errors="replace") \
        if (state / "last_message.txt").is_file() else ""
    raw = (state / "last_raw.log").read_text(encoding="utf-8", errors="replace") \
        if (state / "last_raw.log").is_file() else ""
    session = (state / "last_session_id").read_text(encoding="utf-8").strip() \
        if (state / "last_session_id").is_file() else "unavailable"
    if rc == 0:
        return "APPROVE", session, message
    if rc == 2:
        return "REQUEST_CHANGES", session, message
    if not message.strip() and (rc == 4 or provider_quota_error(raw)):
        # rc 4: tools/gemini_review.py saw the CLI end on a quota/rate-limit error with no result.
        return "QUOTA_PENDING", session, raw[-2000:]
    return "ERROR", session, message or raw[-2000:]


def record(api: API, pr: dict, verdict: str, base: str, head: str, session: str,
           message: str, resume: bool, rebuttal: bool = False) -> None:
    state = {"APPROVE": "success", "REQUEST_CHANGES": "failure",
             "QUOTA_PENDING": "pending", "ERROR": "error"}[verdict]
    prefix = "quota-pending" if verdict == "QUOTA_PENDING" else verdict
    api.call("POST", f"/statuses/{head}", {
        "state": state, "context": CONTEXT,
        "description": f"{prefix} base={base}"[:140],
        "target_url": pr["html_url"]})
    findings = message.strip() or "(no review message)"
    if len(findings) > MAX_COMMENT:
        findings = findings[:MAX_COMMENT] + "\n\n…(truncated)"
    note = {"QUOTA_PENDING": f"{REVIEWER} quota exhausted. **Pending is not approval**; rerun "
                             "`python tools/pr_review.py` on this head when quota returns.",
            "ERROR": "Review did not produce a verified verdict; this round does not count."}.get(verdict, "")
    body = (f"{MARKER}\n### {REVIEWER} PR review: **{verdict}**\n\n"
            f"| | |\n|---|---|\n| model / effort | `{MODEL}` / `{EFFORT}` (read-only, identity verified) |\n"
            f"| range | `{base}..{head}` |\n| round | {('resume + rebuttal' if rebuttal else 'resume') if resume else 'first'} |\n"
            f"| session | `{session}` |\n\n"
            + (note + "\n\n" if note else "")
            + "Findings are validated by Claude Code before any fix (CONFIRMED / REJECTED / UNCERTAIN).\n\n"
            + "<details><summary>Review output</summary>\n\n```text\n"
            + findings.replace("```", "ˋˋˋ") + "\n```\n</details>")
    api.call("POST", f"/issues/{pr['number']}/comments", {"body": body})


def reviewed_base(api: API, sha: str) -> str:
    """Base of the newest owner review status on this head (any verdict), or ''.
    目前 context 沒有紀錄時,退回切換前的舊 context —— 只用來重建補審範圍(外審 PR #58);
    推 main 仍只認目前 context。"""
    owner = api.repo.split("/")[0].lower()
    statuses = api.call("GET", f"/commits/{sha}/statuses?per_page=100") or []
    for context in dict.fromkeys((CONTEXT, PRIMARY_CONTEXT, *LEGACY_CONTEXTS)):
        base = _base_in(statuses, context, owner)
        if base:
            return base
    return ""


def _base_in(statuses: list, context: str, owner: str) -> str:
    rows = [s for s in statuses if s.get("context") == context
            and str(s.get("creator", {}).get("login", "")).lower() == owner]
    for status in sorted(rows, key=lambda s: s["id"], reverse=True):
        match = BASE_IN_STATUS.search(str(status.get("description", "")))
        if match:
            return match.group(1)
    return ""


def latest_status(api: API, sha: str, context: str = CONTEXT) -> dict | None:
    owner = api.repo.split("/")[0].lower()
    rows = api.call("GET", f"/commits/{sha}/statuses?per_page=100") or []
    mine = [s for s in rows if s.get("context") == context
            and str(s.get("creator", {}).get("login", "")).lower() == owner]
    return max(mine, key=lambda s: s["id"]) if mine else None


def quota_pending(status: dict | None) -> bool:
    """Same wording the main-push hook requires; any other pending status is not a quota failure."""
    return bool(status and status["state"] == "pending"
                and re.fullmatch(r"quota-pending base=[0-9a-f]{40}", str(status.get("description", ""))))


def all_prs(api: API) -> list:
    rows = []
    for page in range(1, 51):
        batch = api.call("GET", f"/pulls?state=all&base=main&per_page=100&page={page}") or []
        rows.extend(batch)
        if len(batch) < 100:
            return rows
    raise Blocked("More than 5000 PRs; pending list would be incomplete")


def list_pending(api: API) -> int:
    rows = all_prs(api)
    count = 0
    for pr in rows:
        head = pr["head"]["sha"]
        status = latest_status(api, head)
        if status and status["state"] == "success":
            continue
        if quota_pending(status) and pr.get("merged_at"):
            backfill = latest_status(api, head, ASTRA["CONTEXT"])
            if backfill and backfill["state"] == "success":
                continue   # 已合併、額度不足時改由 GPT 補審並 APPROVE(使用者 2026-12-24)
        legacy = None if status else next(filter(None, (latest_status(api, head, c) for c in LEGACY_CONTEXTS)), None)
        if legacy and legacy["state"] == "success" and pr.get("merged_at"):
            continue   # 已合併、切換前依當時規定(舊模型)APPROVE;還開著的仍要新模型審
        status = status or legacy
        label = status["description"] if status else "never reviewed"
        merged = "merged" if pr.get("merged_at") else pr["state"]
        print(f"#{pr['number']} [{merged}] {head[:12]} {label} — {pr['title']}")
        count += 1
    print(f"{count} PR(s) without an APPROVE status on their head")
    return 0


def resume_base(saved: dict, head: str, rebuttal: bool = False) -> str | None:
    """The head of the last verdict in this session; a resume reviews saved..head.

    An unchanged head may resume only with a rebuttal of a REQUEST_CHANGES verdict
    (user decision 2026-10-15), once per head; it then returns None (nothing new
    to review, only the rejected findings to re-examine)."""
    previous = str(saved.get("head", ""))
    if not SHA.fullmatch(previous):
        raise Blocked("The recorded review has no reviewed head; run a first round")
    if rebuttal and previous != head:
        # A rebuttal answers the verdict on this exact head; new commits get an ordinary
        # --resume first, and its verdict is what may then be rebutted (once).
        raise Blocked("--rebuttal only answers the last verdict on this unchanged head; "
                      "run --resume for the new commits first")
    if previous == head:
        if not rebuttal:
            raise Blocked("No new commits since the last verdict; push the fixes, or pass "
                          "--rebuttal with evidence for REJECTED findings")
        if saved.get("verdict") != "REQUEST_CHANGES":
            raise Blocked("Only a REQUEST_CHANGES verdict can be rebutted")
        if saved.get("rebutted_head") == head:
            raise Blocked("This head was already rebutted once; change the code or accept the findings")
        return None
    if subprocess.run(["git", "merge-base", "--is-ancestor", previous, head], cwd=ROOT).returncode != 0:
        raise Blocked("The last reviewed head is not an ancestor of this head; run a first round")
    return previous


def finish(api: API, pr: dict, entry: dict, binding: Path, unrecorded: Path) -> int:
    verdict, head = entry["verdict"], entry["head"]
    record(api, pr, verdict, entry["base"], head, entry["session"], entry["message"],
           entry["resume"], entry.get("rebuttal", False))
    if verdict in ("APPROVE", "REQUEST_CHANGES"):
        # Remember the head this session last judged, only once GitHub has the verdict;
        # the next --resume reviews every commit after it (fixes and anything else).
        binding.write_text(json.dumps({"repo": api.repo, "pr": pr["number"],
                                       "session": entry["bound_session"], "head": head,
                                       "verdict": verdict,
                                       "rebutted_head": head if entry.get("same_head_rebuttal") else ""}),
                           encoding="utf-8")
    unrecorded.unlink(missing_ok=True)
    print(f"[pr-review] {verdict} recorded on PR #{pr['number']} and status {CONTEXT}@{head[:12]}")
    return {"APPROVE": 0, "REQUEST_CHANGES": 2, "QUOTA_PENDING": 3}.get(verdict, 1)


def current_model(entry: dict) -> bool:
    """未登錄的裁決只有出自目前的審查者(2026-12-12 起 gpt-6.3-astra / medium)才可重送;
    切換前留下的沒有記模型,一律作廢(外審 CMUH PR #25 同一問題)。"""
    return entry.get("model") == MODEL and entry.get("effort") == EFFORT


def retry_record(api: API, pr: dict, head: str, binding: Path, unrecorded: Path) -> int:
    if not unrecorded.is_file():
        raise Blocked("No unrecorded verdict in this checkout")
    entry = json.loads(unrecorded.read_text(encoding="utf-8"))
    if not current_model(entry):
        raise Blocked("The unrecorded verdict was not produced by the configured reviewer "
                      f"({MODEL}/{EFFORT}); run a first round")
    if entry.get("repo") != api.repo or entry.get("pr") != pr["number"] or entry.get("head") != head:
        raise Blocked("The unrecorded verdict is for another PR or head")
    return finish(api, pr, entry, binding, unrecorded)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=("diff", "targeted", "deep"), default="targeted")
    parser.add_argument("--ctx", help="task-context file (summary, acceptance, tests; never a diff)")
    parser.add_argument("--resume", action="store_true", help="continue the recorded session")
    parser.add_argument("--rebuttal", help="with --resume: evidence for REJECTED findings (never a diff); "
                                           "allows one re-examination of an unchanged head")
    parser.add_argument("--pr", type=int, help="PR number (default: open PR of the current branch)")
    parser.add_argument("--pending", action="store_true", help="list PRs whose head lacks APPROVE")
    parser.add_argument("--worktree", help="backfill: separate clean worktree checked out at the PR head "
                                           "(review tools and model stay those of this checkout)")
    parser.add_argument("--astra", action="store_true",
                        help="review a quota-pending PR with gpt-6.3-astra/medium while Gemini quota is out")
    parser.add_argument("--retry-record", action="store_true",
                        help="re-post a verdict whose GitHub recording failed (no new review)")
    args = parser.parse_args()
    try:
        api = API(repository())
        if args.pending:
            return list_pending(api)
        global TARGET
        if args.worktree and not args.pr:
            raise Blocked("--worktree is for backfills: use it with --pr")
        TARGET = backfill_target(args.worktree) if args.worktree else None
        head = git("rev-parse", "HEAD", cwd=TARGET)
        if args.astra:
            if not args.pr or not quota_pending(latest_status(api, head)):   # exact head under review
                raise Blocked("--astra only stands in for a quota-pending Gemini review: use it with --pr")
            globals().update(ASTRA)
        if git("status", "--porcelain", "--untracked-files=all"):
            raise Blocked("Working tree must be clean: the review covers committed history only")
        subprocess.run(["git", "fetch", "--no-tags", "-q", "origin", "main"], cwd=ROOT, check=True)
        if args.pr:
            pr = find_pr(api, "", args.pr)
            if pr["head"]["sha"] != head:
                raise Blocked("Check out the PR head in a separate worktree first: git worktree add --detach "
                              f"<path> {pr['head']['sha']}, then pass --worktree <path>")
        else:
            branch = git("branch", "--show-current")
            if not branch.startswith("codex/"):
                raise Blocked("Run on a codex/* branch (or pass --pr for a backfill)")
            remote = subprocess.run(["git", "ls-remote", "origin", f"refs/heads/{branch}"], cwd=ROOT,
                                    capture_output=True, text=True, check=True).stdout.split()
            if not remote or remote[0] != head:
                raise Blocked("Push this exact head to origin first; the PR must show what was reviewed")
            pr = find_pr(api, branch, None)
        base = git("merge-base", git("rev-parse", "FETCH_HEAD"), head)
        if base == head and args.pr:
            # Backfill of a head already published to main: reuse the base the PR's
            # recorded review covered, else the PR's own base.
            base = reviewed_base(api, head) or git("merge-base", pr["base"]["sha"], head)
        if not SHA.fullmatch(base) or base == head:
            raise Blocked("Nothing to review: head has no commits beyond main")
        if pr is None:
            pr = open_pr(api, branch, base, head)
            print(f"[pr-review] opened PR #{pr['number']}: {pr['html_url']}")
        print(f"[pr-review] PR #{pr['number']} range {base[:12]}..{head[:12]} model={MODEL}/{EFFORT}")
        # The wrapper resumes the session recorded in this checkout; make sure that
        # session belongs to this PR, never to another PR reviewed here earlier.
        binding = ROOT / ".codex-review" / "pr_review.json"
        unrecorded = ROOT / ".codex-review" / "pr_review_unrecorded.json"
        if args.retry_record:
            return retry_record(api, pr, head, binding, unrecorded)
        if unrecorded.is_file() and not current_model(json.loads(unrecorded.read_text(encoding="utf-8"))):
            unrecorded.unlink()   # 舊審查者的裁決不重送;這次照常重審
        if unrecorded.is_file() and json.loads(unrecorded.read_text(encoding="utf-8")).get("head") == head:
            raise Blocked("A verdict for this head was not recorded on GitHub; run --retry-record")
        resume_session = None
        previous_head = None
        rebuttal = None
        if args.rebuttal:
            if not args.resume:
                raise Blocked("--rebuttal continues a session: use it with --resume")
            rebuttal = str(Path(args.rebuttal).resolve())
            text = Path(rebuttal).read_text(encoding="utf-8")
            if not text.strip() or len(text) > 20000 or DIFF_MARKER.search(text):
                raise Blocked("The rebuttal must be non-empty evidence text (<= 20000 chars), never a diff")
        if args.resume:
            saved = json.loads(binding.read_text(encoding="utf-8")) if binding.is_file() else {}
            recorded = ROOT / ".codex-review" / "last_session_id"
            current = recorded.read_text(encoding="utf-8").strip().lower() if recorded.is_file() else ""
            resume_session = str(saved.get("session", "")).lower()
            if saved.get("pr") != pr["number"] or saved.get("repo") != api.repo \
                    or not resume_session or resume_session != current:
                raise Blocked("The recorded review session is not this PR's; run a first round")
            previous_head = resume_base(saved, head, bool(rebuttal))
        else:
            binding.unlink(missing_ok=True)
        verdict, session, message = run_review(args.mode, base, head, args.ctx, resume_session,
                                               previous_head, rebuttal)
        # Keep the verdict until GitHub has it: a failed POST is retried with
        # --retry-record instead of being lost (or blocking the next --resume).
        entry = {"repo": api.repo, "pr": pr["number"], "verdict": verdict, "base": base, "head": head,
                 "model": MODEL, "effort": EFFORT,
                 "session": session, "bound_session": resume_session or session,
                 "message": message, "resume": args.resume, "rebuttal": bool(rebuttal),
                 "same_head_rebuttal": bool(rebuttal) and previous_head is None}
        unrecorded.write_text(json.dumps(entry), encoding="utf-8")
        return finish(api, pr, entry, binding, unrecorded)
    except (Blocked, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"[pr-review] BLOCKED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
