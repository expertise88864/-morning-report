"""使用者 2026-12-19 定案(2026-12-23 因額度由 xhigh 改 high):所有 review 與第二意見一律 Gemini 4 Neon / high(tools/gemini_review.py)。

agy 沒有唯讀沙箱,所以 wrapper 自己 fail closed:只認唯讀代理、只認 git 唯讀指令、
整輪被權限中斷或沒有回應不是裁決、模型要從本機對話紀錄證明是 gemini-4-neon / high。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("gemini_review", ROOT / "tools" / "gemini_review.py")
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

CID = "4672e066-3cae-4efd-935b-719b63d1d245"


def _step(tool: str, state: str = "DONE", command: str | None = None, cid: str = CID) -> dict:
    params = {"CommandLine": command} if command is not None else {"Path": "x.py"}
    return {"event": "step_update", "step_update": {
        "conversation_id": cid, "state": state, "step_type": "tool", "tool_name": tool,
        "tool_info": {"name": tool, "parameters": params}}}


def _run(*steps: dict, response: str = "ok\n\nREQUEST_CHANGES", denied=None,
         model: str = g.MODEL_SLUG) -> list[dict]:
    return [{"event": "init", "conversation_id": CID, "init": {"model": model}},
            *steps,
            {"event": "result", "result": {"conversation_id": CID, "status": "SUCCESS",
                                           "response": response, "denied_actions": denied,
                                           "usage": {"total_tokens": 1234}}}]


def test_constants_follow_the_user_decision():
    assert (g.MODEL_SLUG, g.MODEL, g.EFFORT) == ("gemini-4-neon-high", "gemini-4-neon", "high")
    settings = json.loads((ROOT / "tools" / "gemini_review_settings.json").read_text(encoding="utf-8"))
    deny = settings["permissions"]["deny"]
    for rule in ("write_file(*)", "read_url(*)", "execute_url(*)", "mcp(*)"):
        assert rule in deny
    assert settings["permissions"]["allow"][0] == "read_file(*)"


def test_a_clean_read_only_run_passes_the_audit():
    events = _run(_step("run_command", command="git diff --stat abc..def"),
                  _step("read_file"), _step("manage_task"))
    cid, response, usage = g.audit(events)
    assert cid == CID and response.endswith("REQUEST_CHANGES") and usage["total_tokens"] == 1234
    assert g.verdict(response) == "REQUEST_CHANGES"


@pytest.mark.parametrize("events, code", [
    (_run(_step("write_file")), 6),                                   # 不在唯讀代理的工具裡
    (_run(_step("search_web")), 6),                                   # 不得上網
    (_run(_step("invoke_subagent")), 6),                              # 不得開子代理
    (_run(_step("run_command", command="python -c print(1)")), 6),   # 非 git 指令真的跑了
    (_run(_step("run_command", command="git status; rm x")), 6),     # 串接
    (_run(_step("run_command", command="git diff HEAD --outp=x")), 6),  # git 寫檔(縮寫選項)
    (_run(_step("run_command", command="git -c core.pager=x log")), 6),
    (_run(_step("read_file", cid="00000000-0000-0000-0000-000000000000")), 6),  # 別的對話
    (_run(model="gemini-4-neon-xhigh"), 6),                            # 不是 high
    (_run(denied=[{"action": "command"}]), 5),                        # 整輪被權限中斷
    (_run(response=""), 5),                                           # 沒有回應
    ([{"event": "init", "conversation_id": CID, "init": {"model": g.MODEL_SLUG}}], 5),
])
def test_anything_beyond_a_read_only_run_fails_closed(events, code):
    with pytest.raises(g.Fail) as err:
        g.audit(events)
    assert err.value.code == code


def test_a_resumed_turn_may_carry_the_clis_own_system_message():
    """外審 PR #87 第 2 輪實測:續審時 CLI 插入不帶工具的 system_message 步驟,那不是違規;
    帶工具的 system_message 仍要擋。"""
    note = {"event": "step_update", "step_update": {"conversation_id": CID, "state": "DONE",
                                                   "step_type": "system_message"}}
    assert g.audit(_run(note))[0] == CID
    sneaky = {"event": "step_update", "step_update": {**note["step_update"], "tool_name": "write_file"}}
    with pytest.raises(g.Fail):
        g.audit(_run(sneaky))


def test_a_blocked_command_attempt_is_not_an_execution():
    """被權限擋下(ERROR)的嘗試沒有執行;只要最後有完整回應就不是違規。"""
    events = _run(_step("run_command", state="ERROR", command="python -c print(1)"))
    assert g.audit(events)[0] == CID


@pytest.mark.parametrize("response, expected", [
    ("findings\n\nAPPROVE", "APPROVE"), ("x\n**REQUEST_CHANGES**\n", "REQUEST_CHANGES"),
    ("End with APPROVE or REQUEST_CHANGES", "NONE"), ("I cannot APPROVE this", "NONE"), ("", "NONE"),
])
def test_only_the_last_line_is_the_verdict(response, expected):
    assert g.verdict(response) == expected


def _gen(served: bytes = b"gemini-4-neon", requested: bytes = b"gemini-4-neon-high",
         enum: bytes = b"MODEL_PLACEHOLDER_M532", non_gemini: bytes = b"false") -> bytes:
    catalogue = b"".join(b"\x12" + bytes([len(s)]) + s for s in (
        b"gemini-4-carbon-high", b"gemini-4-hydrogen-high", b"gemini-4-neon-medium"))
    return (catalogue + b"\xe2\x01" + bytes([len(requested)]) + requested + b"\xf2\x01"
            + b'"\x10' + b"88f2fd2abe89feb1" + b"\x9a\x01" + bytes([len(served)]) + served + b"\xa2\x01"
            + b"\x15used_non_gemini_model\x12" + bytes([len(non_gemini)]) + non_gemini
            + b"model_enum\x12" + bytes([len(enum)]) + enum)


def _db(home: Path, *rows: bytes) -> None:
    conv = home / "antigravity-cli" / "conversations"
    conv.mkdir(parents=True)
    con = sqlite3.connect(conv / f"{CID}.db")
    con.execute("create table gen_metadata (idx integer primary key, data blob, size integer)")
    con.executemany("insert into gen_metadata (data, size) values (?, 0)", [(r,) for r in rows])
    con.commit()
    con.close()


def test_model_proof_accepts_only_neon_high(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_REVIEW_HOME", str(tmp_path))
    _db(tmp_path, _gen(), _gen())
    g.prove_model(CID, 0)


@pytest.mark.parametrize("row", [
    _gen(served=b"gemini-4-hydrogen"),                       # 伺服器實際用了別的模型
    _gen(requested=b"gemini-4-neon-xhigh"),                   # 請求的不是 high
    _gen(enum=b"MODEL_PLACEHOLDER_M535"),                    # effort 代碼不是 high
    _gen(non_gemini=b"true"),
])
def test_model_proof_rejects_any_other_generation(tmp_path, monkeypatch, row):
    monkeypatch.setenv("GEMINI_REVIEW_HOME", str(tmp_path))
    _db(tmp_path, _gen(), row)
    with pytest.raises(g.Fail) as err:
        g.prove_model(CID, 0)
    assert err.value.code == 6


def test_model_proof_reads_the_requested_slug_once_per_turn(tmp_path, monkeypatch):
    """實測:只有每輪第一筆紀錄帶請求的 slug;回應 hash 開頭的 0 會被省略(15 碼)。"""
    monkeypatch.setenv("GEMINI_REVIEW_HOME", str(tmp_path))
    later = _gen().replace(b"\xe2\x01\x12gemini-4-neon-high", b"").replace(b'"\x1088f2fd2abe89feb1', b'"\x0f8f2fd2abe89feb1')
    _db(tmp_path, _gen(), later, later)
    g.prove_model(CID, 0)


def test_model_proof_fails_when_no_record_names_the_request(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_REVIEW_HOME", str(tmp_path))
    later = _gen().replace(b"\xe2\x01\x12gemini-4-neon-high", b"")
    _db(tmp_path, later)
    with pytest.raises(g.Fail):
        g.prove_model(CID, 0)


def test_model_proof_needs_a_record_from_this_run(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_REVIEW_HOME", str(tmp_path))
    with pytest.raises(g.Fail):
        g.prove_model(CID, 0)
    _db(tmp_path)
    with pytest.raises(g.Fail):
        g.prove_model(CID, 0)                     # 沒有任何生成
    with pytest.raises(g.Fail):
        g.prove_model(CID, 4_000_000_000)         # 紀錄早於本次呼叫


def test_agent_definition_is_installed_and_tamper_checked(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_REVIEW_HOME", str(tmp_path))
    g.ensure_agent()
    agent = tmp_path / "config" / "plugins" / "ro-reviewer" / "agents" / "ro-reviewer.md"
    assert "tools: [read_file, run_command]" in agent.read_text(encoding="utf-8")
    g.ensure_agent()                              # 第二次不變
    agent.write_text(g.AGENT_MD.replace("[read_file, run_command]", "[read_file, run_command, search_web]"),
                     encoding="utf-8")
    with pytest.raises(g.Fail):
        g.ensure_agent()
    agent.write_text(g.AGENT_MD, encoding="utf-8")
    (agent.parent / "extra.md").write_text("x", encoding="utf-8")
    with pytest.raises(g.Fail):
        g.ensure_agent()


@pytest.mark.parametrize("line, allowed", [
    ("git status --short", True), ("git diff abc..def -- legacy_evidence.py", True),
    ("git log --oneline -3", True), ("git grep -n legacy_evidence", True),
    ("git diff HEAD --output=x", False), ("git diff HEAD --outp=x", False),
    ("git log -1 --output x", False), ("git grep -O x", False),
    ("git status\npython -c x", False), ("python --version git status", False),
    ("git status > x", False), ("git status | more", False), ("git commit -m x", False),
    ("git checkout main", False), ("git -c alias.x=!sh x", False),
    # 外審 PR #87:短選項群組裡的 -O(git grep 會用 shell 執行 pager)與 PowerShell 的彎引號
    ("git grep -lOpython def", False), ("git grep -iOpowershell x", False), ("git log -O x", False),
    ("git diff \u2018--output=pwn.txt\u2019", False), ("git grep \u201c-Opython\u201d def", False),
    ("git grep -n 未核實 -- legacy_evidence.py", True), ("git log --oneline -O", False),
    # alaska 移植外審:PowerShell 的逗號會組成陣列,「,--output=x」照樣以 --output=x 傳給 git;「--%」停止解析
    ("git diff ,--output=pwn.txt", False), ("git grep ,-Opython def", False), ("git status ,-s,-b", False),
    ("git diff --output,pwn.txt", False), ("git blame -L 1,20 README.md", False),
    ("git log --% --format=%h", False), ("git log --format=%h -1", True),
])
def test_command_rules_allow_only_plain_read_only_git(line, allowed):
    allow, deny = g.allow_patterns()
    assert (any(p.fullmatch(line) for p in allow) and not any(p.fullmatch(line) for p in deny)) is allowed


def test_prompt_keeps_the_review_contract_and_never_takes_a_diff(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_REVIEW_BASE", "a" * 40)
    text = g.prompt_for("targeted", "a" * 40, None, "b" * 40)
    for needle in ("Operate strictly in read-only mode.", "inspect no more than 12 additional files",
                   "report no more than 5 findings", "NO_ACTIONABLE_FINDINGS", "TOOL CONSTRAINTS",
                   f"Committed range {'a' * 40}..{'b' * 40}"):
        assert needle in text
    assert text.rstrip().endswith("REQUEST_CHANGES")
    ctx = tmp_path / "ctx.txt"
    ctx.write_text("diff --git a/x b/x\n@@ -1 +1 @@\n", encoding="utf-8")
    with pytest.raises(g.Fail):
        g.prompt_for("targeted", "a" * 40, str(ctx), "b" * 40)


def test_pr_review_uses_the_gemini_wrapper_and_context():
    spec = importlib.util.spec_from_file_location("pr_review_1219", ROOT / "tools" / "pr_review.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    assert pr.wrapper() == "tools/gemini_review.py"
    assert (pr.MODEL, pr.EFFORT) == (g.MODEL, g.EFFORT)
    assert pr.CONTEXT == "gemini-review/gemini-4-neon-high"
    assert "codex-review/gpt-6.3-astra" in pr.LEGACY_CONTEXTS


@pytest.mark.parametrize("events, stderr, quota", [
    ([], "error: RESOURCE_EXHAUSTED: weekly limit reached", True),
    ([], "Error: quota exceeded for Gemini Models", True),
    ([], "rate limit exceeded (HTTP 429)", True),
    # 外審 PR #87:只認 CLI 自己最後一行的終止性額度錯誤
    ([], "conversation 4291-abc crashed", False),                     # 裸 429
    ([], "quota exceeded, retrying in 30s", False),                     # 還在重試
    ([], "RESOURCE_EXHAUSTED\nerror: connection reset", False),         # 之後又是別的錯誤
    ([], "", False),
    (_run(response=""), "Error: quota exceeded", False),                # 有 result 事件就不是額度
    (_run(denied=[{"action": "command"}]), "RESOURCE_EXHAUSTED", False),
])
def test_quota_needs_the_clis_own_terminal_quota_error(events, stderr, quota):
    assert g.quota_error(events, stderr) is quota


def test_reviewed_content_mentioning_quota_is_not_quota():
    """被審的程式碼或代理訊息提到 quota/429 都在 stdout 事件裡,不在 CLI 的 stderr。"""
    steps = [_step("read_file"), {"event": "step_update", "step_update": {
        "conversation_id": CID, "state": "ACTIVE", "step_type": "agent_response",
        "text_delta": "quota exceeded HTTP 429 RESOURCE_EXHAUSTED"}}]
    assert g.quota_error(steps, "error: connection reset") is False


def test_main_survives_a_non_utf8_console(monkeypatch, tmp_path):
    """外審 PR #87:沒加 -X utf8 時,cp950 主控台遇到 en-dash 不得讓回應遺失。"""
    import io
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp950", errors="strict")
    err = io.TextIOWrapper(io.BytesIO(), encoding="cp950", errors="strict")
    monkeypatch.setattr(g.sys, "stdout", out)
    monkeypatch.setattr(g.sys, "stderr", err)
    monkeypatch.setattr(g, "ask", lambda argv: (print("bullet \u2022 dash \u2013 \u2705"), 0)[1])
    assert g.main(["ask", "q.txt"]) == 0
    out.flush()
    assert "\u2013".encode("utf-8") in out.buffer.getvalue()


@pytest.mark.parametrize("response, rc", [("text without a verdict", 5), ("ok\n\nREQUEST_CHANGES", 2)])
def test_every_generation_is_proven_and_a_verdictless_round_is_not_recorded(monkeypatch, tmp_path, response, rc):
    """alaska 移植外審:沒有結論的一輪也要證明模型;且不可寫 last_session_id/last_pass,
    否則下一次 resume 會把失敗的第一輪當成已完成。"""
    proven = []
    monkeypatch.setattr(g, "STATE", tmp_path)
    monkeypatch.setattr(g, "target_root", lambda: tmp_path)
    monkeypatch.setattr(g, "check_range", lambda cwd: "a" * 40)
    monkeypatch.setattr(g, "git", lambda *a, **k: "")
    monkeypatch.setattr(g, "agy_binary", lambda: "agy")
    monkeypatch.setattr(g, "ensure_agent", lambda: None)
    monkeypatch.setattr(g, "snapshot", lambda cwd: ("h", ""))
    monkeypatch.setattr(g, "run_agy", lambda *a: (_run(response=response), "", ""))
    monkeypatch.setattr(g, "prove_model", lambda cid, started: proven.append(cid))
    (tmp_path / "last_session_id").write_text("0" * 8 + "-0000-0000-0000-" + "0" * 12, encoding="utf-8")
    (tmp_path / "last_pass").write_text("3", encoding="utf-8")   # 上一個 PR 的續審狀態(外審 PR #89)
    assert g.review(["targeted", "main"]) == rc
    assert proven == [CID]
    if rc == 5:   # 沒有結論:舊狀態已清掉,resume 不可接到上一個 PR 的對話
        with pytest.raises(g.Fail) as exc:
            g.review(["resume"])
        assert exc.value.code == 64
    else:
        assert (tmp_path / "last_session_id").read_text(encoding="utf-8") == CID
    assert (tmp_path / "last_session_id").is_file() is (rc != 5)
    assert (tmp_path / "last_pass").is_file() is (rc != 5)


def test_the_reviewer_is_told_that_commas_and_stop_parsing_are_denied():
    """外審 PR #89:逗號與 --% 會被拒絕並中斷整輪,指令說明要先講清楚。"""
    assert "commas" in g.TOOLS_NOTE and "--%" in g.TOOLS_NOTE and "1,20" in g.TOOLS_NOTE


_RESUME_ENV = ("CODEX_REVIEW_BASE", "CODEX_REVIEW_PREV_TIP", "CODEX_REVIEW_REBUTTAL_FILE",
               "CODEX_REVIEW_VERIFICATION")


def test_resume_carries_the_updated_task_context_and_rejects_diffs_or_missing_files(tmp_path, monkeypatch):
    """外審 user-hsiao PR #114:續審不可默默丟掉呼叫端給的更新任務說明(其他專案的 pr_review 會傳)。"""
    for key in _RESUME_ENV:
        monkeypatch.delenv(key, raising=False)
    ctx = tmp_path / "ctx.txt"
    ctx.write_text("Fixed finding 1; scope unchanged.", encoding="utf-8")
    assert "UPDATED TASK CONTEXT:\nFixed finding 1; scope unchanged." in g.resume_prompt(2, "b" * 40, str(ctx))
    assert "UPDATED TASK CONTEXT" not in g.resume_prompt(2, "b" * 40)
    ctx.write_text("diff --git a/x b/x\n@@ -1 +1 @@\n", encoding="utf-8")
    with pytest.raises(g.Fail):
        g.resume_prompt(2, "b" * 40, str(ctx))
    with pytest.raises(g.Fail):
        g.resume_prompt(2, "b" * 40, str(tmp_path / "missing.txt"))


def test_resume_carries_the_local_verification_and_rejects_diffs(monkeypatch):
    """外審 user PR #235:`--resume --verification` 的本機驗證摘要也要送到續審。"""
    for key in _RESUME_ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CODEX_REVIEW_VERIFICATION", "pytest: 5749 passed")
    assert "LOCAL VERIFICATION (this pass):\npytest: 5749 passed" in g.resume_prompt(2, "b" * 40)
    monkeypatch.setenv("CODEX_REVIEW_VERIFICATION", "diff --git a/x b/x\n@@ -1 +1 @@\n")
    with pytest.raises(g.Fail):
        g.resume_prompt(2, "b" * 40)


def _quota_run(*steps, error="Individual quota reached. Please upgrade your subscription. Resets in 3h20m14s.", **result):
    """2026-12-22 審 PR 99 時額度用完,CLI 實際輸出的事件形狀。"""
    events = _run(*steps, {"event": "step_update", "step_update": {
        "conversation_id": CID, "step_index": 165, "state": "DONE", "step_type": "error_message"}})
    events[-1]["result"].update({"status": "ERROR", "response": "", "error": error, **result})
    return events


AGY_429 = ('error: Individual quota reached.\nAGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429): Individual quota '
           'reached.","status":"RESOURCE_EXHAUSTED","error_code":429,"retryable":true}')


def test_an_exhausted_account_quota_is_pending_not_an_error():
    with pytest.raises(g.Fail) as failed:
        g.audit(_quota_run(_step("read_file")))
    assert failed.value.code == 5 and g.quota_error(_quota_run(), AGY_429) is True


@pytest.mark.parametrize("events, stderr", [
    (_quota_run(error="internal error"), AGY_429),
    (_quota_run(status="SUCCESS"), AGY_429),
    (_quota_run(response="APPROVE"), AGY_429),
    (_quota_run(denied_actions=[{"action": "command"}]), AGY_429),
    (_quota_run(), "error: connection reset"),
    (_quota_run(), AGY_429 + "\nerror: connection reset"),
    (_quota_run(), AGY_429.replace("429,", "500,")),
    (_quota_run(), "AGY_ERROR: not json"),
    (_quota_run() + _quota_run()[-1:], AGY_429),
    # 沒有 init 或有兩個:audit() 在檢查模型與步驟之前就停了,不能當成額度不足。
    (_quota_run()[1:], AGY_429),
    ([e for e in _quota_run(_step("write_to_file")) if e.get("event") != "init"], AGY_429),
    (_quota_run()[:1] + _quota_run(_step("write_to_file")), AGY_429),
])
def test_other_failed_runs_are_never_quota(events, stderr):
    assert g.quota_error(events, stderr) is False


def test_an_error_note_never_hides_a_forbidden_step():
    with pytest.raises(g.Fail) as failed:
        g.audit(_quota_run(_step("write_to_file")))
    assert failed.value.code == 6
    good = _run({"event": "step_update", "step_update": {"conversation_id": CID, "state": "DONE", "step_type": "error_message"}})
    with pytest.raises(g.Fail) as failed:   # 有裁決的一輪出現錯誤訊息:照舊擋下
        g.audit(good)
    assert failed.value.code == 6


def _installed(monkeypatch, tmp_path, versions: dict[str, str]) -> list[dict]:
    """假裝裝了幾份 CLI;回傳每次啟動時收到的環境變數。"""
    seen: list[dict] = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    package = (tmp_path / "Microsoft" / "WinGet" / "Packages"
               / "Google.AntigravityCLI_Microsoft.Winget.Source_8wekyb3d8bbwe" / "agy.exe")
    paths = {"link": tmp_path / "agy.exe", "package": package}
    for name in versions:
        paths[name].parent.mkdir(parents=True, exist_ok=True)
        paths[name].write_bytes(b"")
    by_path = {str(paths[name]): version for name, version in versions.items()}
    monkeypatch.delenv("GEMINI_REVIEW_AGY", raising=False)
    monkeypatch.setattr(g.shutil, "which", lambda _: str(paths["link"]) if "link" in versions else None)

    def run(cmd, **kw):
        seen.append(kw["env"])
        return g.subprocess.CompletedProcess(cmd, 0, by_path[cmd[0]] + "\n", "")
    monkeypatch.setattr(g.subprocess, "run", run)
    return seen


def test_a_self_updated_link_does_not_hide_the_pinned_cli(monkeypatch, tmp_path):
    """2026-12-22:CLI 自己把 Links 裡的執行檔換成 1.6.2,套件資料夾仍是核對過的 1.6.1。"""
    seen = _installed(monkeypatch, tmp_path, {"link": "1.6.2", "package": g.CLI_VERSION})
    assert Path(g.agy_binary()).parent.name.startswith("Google.AntigravityCLI")
    assert all(env["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true" for env in seen)


def test_only_unverified_versions_installed_still_fails_closed(monkeypatch, tmp_path):
    _installed(monkeypatch, tmp_path, {"link": "1.6.2", "package": "1.6.3"})
    with pytest.raises(g.Fail) as err:
        g.agy_binary()
    assert err.value.code == 6 and "1.6.2" in str(err.value) and "1.6.3" in str(err.value)
