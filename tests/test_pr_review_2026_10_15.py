"""tools/pr_review.py: whole-PR review bookkeeping. Offline; no GitHub or Codex calls."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("pr_review", ROOT / "tools" / "pr_review.py")
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)

SHA = "a" * 40


class FakeAPI:
    repo = "owner/repo"

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def call(self, method, path, body=None):
        self.calls.append(path)
        return self.routes(path)


class QuotaClassificationTests(unittest.TestCase):
    def test_reviewed_content_mentioning_quota_is_not_a_quota_error(self):
        raw = "\n".join([
            json.dumps({"type": "item.completed", "item": {"type": "command_execution",
                        "aggregated_output": "+QUOTA = re.compile('usage limit|rate limit')"}}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message",
                        "text": "checking quota-pending handling"}}),
            "[codex-review] ERROR: rate limit text in a wrapper line is not provider evidence",
        ])
        self.assertFalse(pr.provider_quota_error(raw))

    def test_provider_error_events_are_quota(self):
        for raw in (json.dumps({"type": "error", "message": "You've hit your usage limit. Try again at 5pm"}),
                    json.dumps({"type": "turn.failed", "error": {"message": "rate limit exceeded"}}),
                    "ERROR: You've hit your usage limit."):
            with self.subTest(raw=raw):
                self.assertTrue(pr.provider_quota_error(raw))

    def test_other_provider_errors_are_not_quota(self):
        self.assertFalse(pr.provider_quota_error(json.dumps({"type": "error", "message": "stream disconnected"})))


class StaleRoundTests(unittest.TestCase):
    def test_wrapper_refusing_early_cannot_reuse_previous_quota_log(self):
        import subprocess
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / ".codex-review"
            state.mkdir()
            (state / "last_raw.log").write_text(json.dumps({"type": "error", "message": "usage limit"}),
                                                encoding="utf-8")
            (state / "last_message.txt").write_text("", encoding="utf-8")
            with patch.object(pr, "ROOT", Path(tmp)), patch.object(pr, "bash", return_value="bash"), \
                 patch.object(pr, "wrapper", return_value="tools/codex_review.sh"), \
                 patch.object(pr.subprocess, "run", return_value=subprocess.CompletedProcess([], 64)):
                verdict, _, _ = pr.run_review("targeted", "b" * 40, SHA, None, None)
            self.assertEqual(verdict, "ERROR")
            self.assertFalse((state / "last_raw.log").exists())


class PendingAndBackfillTests(unittest.TestCase):
    def test_pending_reads_every_page(self):
        pages = {1: [{"n": i} for i in range(100)], 2: [{"n": i} for i in range(100)], 3: [{"n": 0}]}

        def routes(path):
            page = int(path.rsplit("page=", 1)[1])
            return pages[page]
        api = FakeAPI(routes)
        self.assertEqual(len(pr.all_prs(api)), 201)
        self.assertEqual(len(api.calls), 3)

    def test_backfill_reuses_newest_owner_reviewed_base(self):
        statuses = [
            {"id": 1, "context": pr.CONTEXT, "creator": {"login": "owner"},
             "description": f"REQUEST_CHANGES base={'b' * 40}"},
            {"id": 3, "context": pr.CONTEXT, "creator": {"login": "intruder"},
             "description": f"APPROVE base={'d' * 40}"},
            {"id": 2, "context": pr.CONTEXT, "creator": {"login": "Owner"},
             "description": f"quota-pending base={'c' * 40}"},
        ]
        self.assertEqual(pr.reviewed_base(FakeAPI(lambda path: statuses), SHA), "c" * 40)
        self.assertEqual(pr.reviewed_base(FakeAPI(lambda path: []), SHA), "")


class TerminalQuotaTests(unittest.TestCase):
    """PR #17 review round 1 (P1): only the terminal provider error decides quota-pending."""

    def test_recovered_rate_limit_then_other_failure_is_not_quota(self):
        for raw in ("\n".join([json.dumps({"type": "error", "message": "rate limit exceeded, retrying"}),
                               json.dumps({"type": "turn.failed", "error": {"message": "401 Unauthorized"}})]),
                    "ERROR: rate limit exceeded; retrying\nERROR: 401 Unauthorized"):
            with self.subTest(raw=raw):
                self.assertFalse(pr.provider_quota_error(raw))

    def test_recovered_rate_limit_then_crash_or_silence_is_not_quota(self):
        """PR #17 review round 2 (P1): quota-pending needs the run to END on a quota error."""
        recovered = "ERROR: rate limit exceeded; retrying"
        for tail in ("exec git diff --stat\nsucceeded in 120ms", "panic: failed to write final output",
                     json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}})):
            with self.subTest(tail=tail):
                self.assertFalse(pr.provider_quota_error(f"{recovered}\n{tail}\n[codex-review] ERROR: x"))

    def test_terminal_quota_after_other_error_is_quota(self):
        self.assertTrue(pr.provider_quota_error("ERROR: stream disconnected\nERROR: You've hit your usage limit."))


class ResumeScopeTests(unittest.TestCase):
    """PR #17 review round 1 (P2): a resume reviews every commit since the last verdict."""

    def test_resume_base_requires_a_newer_descendant_head(self):
        import subprocess
        from unittest.mock import patch
        prev, head = "b" * 40, SHA
        for saved in ({}, {"head": "short"}, {"head": head}):
            with self.subTest(saved=saved), self.assertRaises(pr.Blocked):
                pr.resume_base(saved, head)
        with patch.object(pr.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)), \
             self.assertRaises(pr.Blocked):
            pr.resume_base({"head": prev}, head)
        with patch.object(pr.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(pr.resume_base({"head": prev}, head), prev)
        self.assertEqual(run.call_args.args[0][-2:], [prev, head])

    def test_previous_head_reaches_the_wrapper_only_on_resume(self):
        import os
        import subprocess
        import tempfile
        from unittest.mock import patch
        envs = []

        def fake_run(args, **kwargs):
            envs.append(kwargs["env"])
            return subprocess.CompletedProcess(args, 64)
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"CODEX_REVIEW_PREV_TIP": "c" * 40}), \
             patch.object(pr, "ROOT", Path(tmp)), patch.object(pr, "bash", return_value="bash"), \
             patch.object(pr, "wrapper", return_value="tools/codex_review.sh"), \
             patch.object(pr.subprocess, "run", side_effect=fake_run):
            pr.run_review("targeted", "b" * 40, SHA, None, None, "d" * 40)
            pr.run_review("targeted", "b" * 40, SHA, None, "0" * 8 + "-0000-0000-0000-" + "0" * 12, "d" * 40)
        self.assertNotIn("CODEX_REVIEW_PREV_TIP", envs[0])
        self.assertEqual(envs[1]["CODEX_REVIEW_PREV_TIP"], "d" * 40)

    def test_wrapper_widens_the_resume_scope_to_every_new_commit(self):
        text = (ROOT / "tools" / "codex_review.sh").read_text(encoding="utf-8")
        assert 'PREV_TIP="${CODEX_REVIEW_PREV_TIP:-}"' in text
        assert 'merge-base --is-ancestor "$PREV_TIP" "$TIP"' in text
        assert "Review EVERY change in ${PREV_TIP}..${TIP}" in text
        main_src = (ROOT / "tools" / "pr_review.py").read_text(encoding="utf-8")
        assert '"head": head,' in main_src and "previous_head = resume_base(saved, head, bool(rebuttal))" in main_src


if __name__ == "__main__":
    unittest.main()


class RetryingQuotaTests(unittest.TestCase):
    """PR #1 round 4 (P1): an interrupted retry is not terminal quota exhaustion."""

    def test_retrying_or_transient_rate_limit_last_is_not_quota(self):
        for raw in (json.dumps({"type": "error", "message": "rate limit exceeded, retrying"}),
                    json.dumps({"type": "error", "message": "rate limit exceeded"}),
                    json.dumps({"type": "turn.failed", "error": {"message": "usage limit; retrying in 5s"}}),
                    "ERROR: rate limit exceeded"):
            with self.subTest(raw=raw):
                self.assertFalse(pr.provider_quota_error(raw))


class RecordRetryTests(unittest.TestCase):
    """PR #1 round 4 (P2): a failed GitHub recording keeps the verdict for --retry-record."""

    def test_failed_recording_keeps_verdict_and_old_binding_then_retry_records(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            binding = Path(tmp) / "pr_review.json"
            unrecorded = Path(tmp) / "pr_review_unrecorded.json"
            binding.write_text(json.dumps({"head": "b" * 40}), encoding="utf-8")
            entry = {"repo": "owner/repo", "pr": 7, "verdict": "APPROVE", "base": "c" * 40, "head": SHA,
                     "session": "s", "bound_session": "s", "message": "APPROVE", "resume": True,
                     "model": pr.MODEL, "effort": pr.EFFORT}
            unrecorded.write_text(json.dumps(entry), encoding="utf-8")
            api, pull = FakeAPI(lambda path: None), {"number": 7}
            with patch.object(pr, "record", side_effect=pr.Blocked("HTTP 502")), \
                 self.assertRaises(pr.Blocked):
                pr.finish(api, pull, entry, binding, unrecorded)
            self.assertEqual(json.loads(binding.read_text(encoding="utf-8"))["head"], "b" * 40)
            self.assertTrue(unrecorded.is_file())
            with patch.object(pr, "record") as record:
                self.assertEqual(pr.retry_record(api, pull, SHA, binding, unrecorded), 0)
            record.assert_called_once()
            self.assertEqual(json.loads(binding.read_text(encoding="utf-8"))["head"], SHA)
            self.assertFalse(unrecorded.exists())

    def test_retry_refuses_another_head_or_pr(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            unrecorded = Path(tmp) / "u.json"
            unrecorded.write_text(json.dumps({"repo": "owner/repo", "pr": 7, "head": SHA}), encoding="utf-8")
            for pull, head in (({"number": 8}, SHA), ({"number": 7}, "b" * 40)):
                with self.subTest(pull=pull, head=head), self.assertRaises(pr.Blocked):
                    pr.retry_record(FakeAPI(lambda path: None), pull, head, Path(tmp) / "b.json", unrecorded)


    def test_retry_refuses_a_verdict_from_the_previous_reviewer(self):
        """2026-11-18 換 gpt-6.2-astra:切換前沒登錄的 gpt-6.1-sol 裁決不可用新 context 重送。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            unrecorded = Path(tmp) / "u.json"
            for extra in ({}, {"model": "gpt-6.1-sol", "effort": "xhigh"}, {"model": "gpt-6.2-astra", "effort": "medium"},
                          {"model": "gpt-6.3-astra", "effort": "medium"}, {"model": pr.MODEL, "effort": "xhigh"}):
                unrecorded.write_text(json.dumps({"repo": "owner/repo", "pr": 7, "head": SHA, **extra}),
                                      encoding="utf-8")
                with self.subTest(extra=extra), self.assertRaisesRegex(pr.Blocked, "configured reviewer"):
                    pr.retry_record(FakeAPI(lambda path: None), {"number": 7}, SHA, Path(tmp) / "b.json", unrecorded)


class RebuttalTests(unittest.TestCase):
    """User decision 2026-10-15: one evidence-based rebuttal per unchanged head."""

    def test_same_head_needs_rebuttal_of_request_changes_once(self):
        saved = {"head": SHA, "verdict": "REQUEST_CHANGES"}
        with self.assertRaises(pr.Blocked):
            pr.resume_base(saved, SHA)
        self.assertIsNone(pr.resume_base(saved, SHA, rebuttal=True))
        for bad in ({**saved, "verdict": "APPROVE"}, {**saved, "rebutted_head": SHA}, {"head": SHA}):
            with self.subTest(saved=bad), self.assertRaises(pr.Blocked):
                pr.resume_base(bad, SHA, rebuttal=True)

    def test_changed_head_cannot_be_rebutted_before_its_own_verdict(self):
        """PR #2 round 1 (P2): a rebuttal on a new head would skip eligibility and the once-only limit."""
        for saved in ({"head": "b" * 40, "verdict": "APPROVE"},
                      {"head": "b" * 40, "verdict": "REQUEST_CHANGES"}):
            with self.subTest(saved=saved), self.assertRaises(pr.Blocked):
                pr.resume_base(saved, SHA, rebuttal=True)

    def test_rebuttal_reaches_the_wrapper_only_on_resume(self):
        import os
        import subprocess
        import tempfile
        from unittest.mock import patch
        envs = []

        def fake_run(args, **kwargs):
            envs.append(kwargs["env"])
            return subprocess.CompletedProcess(args, 64)
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"CODEX_REVIEW_REBUTTAL_FILE": "stale"}), \
             patch.object(pr, "ROOT", Path(tmp)), patch.object(pr, "bash", return_value="bash"), \
             patch.object(pr, "wrapper", return_value="tools/codex_review.sh"), \
             patch.object(pr.subprocess, "run", side_effect=fake_run):
            pr.run_review("targeted", "b" * 40, SHA, None, None, None, "r.txt")
            pr.run_review("targeted", "b" * 40, SHA, None, "0" * 8 + "-0000-0000-0000-" + "0" * 12, None, "r.txt")
        self.assertNotIn("CODEX_REVIEW_REBUTTAL_FILE", envs[0])
        self.assertEqual(envs[1]["CODEX_REVIEW_REBUTTAL_FILE"], "r.txt")
        self.assertNotIn("CODEX_REVIEW_PREV_TIP", envs[1])

    def test_finish_marks_a_same_head_rebuttal_so_it_cannot_repeat(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            binding, unrecorded = Path(tmp) / "b.json", Path(tmp) / "u.json"
            entry = {"repo": "owner/repo", "pr": 7, "verdict": "REQUEST_CHANGES", "base": "c" * 40, "head": SHA,
                     "session": "s", "bound_session": "s", "message": "", "resume": True,
                     "rebuttal": True, "same_head_rebuttal": True}
            with patch.object(pr, "record") as record:
                pr.finish(FakeAPI(lambda path: None), {"number": 7}, entry, binding, unrecorded)
            self.assertTrue(record.call_args.args[-1])
            saved = json.loads(binding.read_text(encoding="utf-8"))
            self.assertEqual((saved["verdict"], saved["rebutted_head"]), ("REQUEST_CHANGES", SHA))
            with self.assertRaises(pr.Blocked):
                pr.resume_base(saved, SHA, rebuttal=True)

    def test_wrapper_passes_the_rebuttal_and_rejects_diffs(self):
        text = (ROOT / "tools" / "codex_review.sh").read_text(encoding="utf-8")
        assert 'REBUTTAL_FILE="${CODEX_REVIEW_REBUTTAL_FILE:-}"' in text
        assert "Never withdraw a finding on assertion alone" in text
        assert "rebuttal 檔看起來含 diff" in text


DIFF_SAMPLES = ("diff --git a/x.py b/x.py", "    diff --git a/x.py b/x.py", "\t@@ -1,2 +1,2 @@",
                "  index 1234abc..5678def 100644", "    --- a/x.py", "    +++ b/x.py")
EVIDENCE_SAMPLES = ("Finding 1 is REJECTED: _delivery_review.py:40 already checks the owner.",
                    "---", "See the delivery suite, test_y (line 12) -- it covers this path.")


class RebuttalDiffMarkerTests(unittest.TestCase):
    """PR #18 review round 1 (P2): indented diffs must not pass as rebuttal evidence."""

    def test_python_check_rejects_indented_diffs_and_keeps_evidence(self):
        for line in DIFF_SAMPLES:
            with self.subTest(line=line):
                self.assertTrue(pr.DIFF_MARKER.search(f"evidence\n{line}\nmore"))
        for line in EVIDENCE_SAMPLES:
            with self.subTest(line=line):
                self.assertIsNone(pr.DIFF_MARKER.search(line))

    def test_wrapper_check_rejects_indented_diffs_and_keeps_evidence(self):
        import re
        import shutil
        import subprocess
        import tempfile
        grep = shutil.which("grep")
        if not grep:
            self.skipTest("grep not available")
        text = (ROOT / "tools" / "codex_review.sh").read_text(encoding="utf-8")
        block = text.split('REBUTTAL_FILE="${CODEX_REVIEW_REBUTTAL_FILE:-}"', 1)[1]
        pattern = re.search(r"grep -qE '([^']+)' \"\$REBUTTAL_FILE\"", block).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "rebuttal.txt"
            for line, expected in [(x, 0) for x in DIFF_SAMPLES] + [(x, 1) for x in EVIDENCE_SAMPLES]:
                sample.write_text(f"evidence\n{line}\n", encoding="utf-8")
                with self.subTest(line=line):
                    rc = subprocess.run([grep, "-qE", pattern, str(sample)]).returncode
                    self.assertEqual(rc, expected)


class LegacyContextTests(unittest.TestCase):
    """2026-11-18 審查模型改 gpt-6.2-astra(2026-12-12 再改 gpt-6.3-astra):切換前以舊模型 APPROVE 的 PR 不再被列成待審;
    舊 context 的 quota-pending 仍要以新模型補審。推 main 只認新 context。"""

    def _api(self, statuses):
        def routes(path):
            if path.startswith("/pulls"):
                return [{"number": n, "title": f"PR{n}", "state": "open" if n == 4 else "closed",
                         "merged_at": None if n == 4 else "x", "head": {"sha": sha}}
                        for n, sha in ((1, "1" * 40), (2, "2" * 40), (3, "3" * 40), (4, "4" * 40))]
            return statuses.get(path.split("/")[2], [])
        return FakeAPI(routes)

    def test_pending_list_skips_legacy_approvals_but_keeps_legacy_quota_pending(self):
        owner = {"login": "owner"}
        api = self._api({
            "1" * 40: [{"id": 1, "context": pr.LEGACY_CONTEXT, "state": "success", "creator": owner,
                        "description": "APPROVE base=" + "a" * 40}],
            "2" * 40: [{"id": 2, "context": pr.LEGACY_CONTEXT, "state": "pending", "creator": owner,
                        "description": "quota-pending base=" + "a" * 40}],
            "4" * 40: [{"id": 4, "context": pr.LEGACY_CONTEXT, "state": "success", "creator": owner,
                        "description": "APPROVE base=" + "a" * 40}],   # 還開著:推 main 仍要新模型審
        })
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pr.list_pending(api)
        text = out.getvalue()
        self.assertNotIn("#1 ", text)
        self.assertIn("#2 ", text)
        self.assertIn("quota-pending", text)
        self.assertIn("#3 ", text)
        self.assertIn("#4 ", text)
        self.assertIn("3 PR(s)", text)

    def test_promotion_gate_only_accepts_the_new_context(self):
        import importlib
        import sys
        sys.path.insert(0, str(ROOT))
        gate = importlib.import_module("_delivery_review")
        self.assertEqual(gate.REVIEW_CONTEXT, pr.CONTEXT)
        self.assertEqual(pr.CONTEXT, "gemini-review/gemini-4-neon-high")
        self.assertEqual((pr.MODEL, pr.EFFORT), ("gemini-4-neon", "high"))
        self.assertNotIn(pr.CONTEXT, pr.LEGACY_CONTEXTS)

    def test_every_earlier_reviewer_is_legacy(self):
        """2026-12-23 改 high:gemini-4-neon-xhigh 與所有 codex-review/gpt-* 都是舊 context ——
        已合併的舊 APPROVE 不再列成待審,舊 quota-pending 仍要以新模型補審。"""
        self.assertEqual(pr.LEGACY_CONTEXTS, ("gemini-review/gemini-4-neon-xhigh", "codex-review/gpt-6.3-astra", "codex-review/gpt-6.2-astra",
                                              "codex-review/gpt-6.1-sol"))
        owner = {"login": "owner"}
        older = pr.LEGACY_CONTEXTS[1]
        api = self._api({
            "1" * 40: [{"id": 1, "context": older, "state": "success", "creator": owner,
                        "description": "APPROVE base=" + "a" * 40}],
            "2" * 40: [{"id": 2, "context": older, "state": "pending", "creator": owner,
                        "description": "quota-pending base=" + "a" * 40}],
            "3" * 40: [{"id": 3, "context": pr.LEGACY_CONTEXT, "state": "success", "creator": owner,
                        "description": "APPROVE base=" + "a" * 40}],
        })
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pr.list_pending(api)
        text = out.getvalue()
        self.assertNotIn("#1 ", text)
        self.assertNotIn("#3 ", text)
        self.assertIn("#2 ", text)
        self.assertIn("#4 ", text)
        self.assertIn("2 PR(s)", text)
        legacy = [{"id": 1, "context": older, "creator": owner,
                   "description": "quota-pending base=" + "c" * 40}]
        self.assertEqual(pr.reviewed_base(FakeAPI(lambda path: legacy), SHA), "c" * 40)


class AstraBackfillTests(unittest.TestCase):
    """使用者 2026-12-24:額度不足、已合併的 PR 改由 gpt-6.3-astra / medium 補審,審過不必再審。"""

    def setUp(self):
        for name in pr.ASTRA:
            patcher = mock.patch.object(pr, name, getattr(pr, name))
            patcher.start()
            self.addCleanup(patcher.stop)

    def _pending(self, astra_state, merged="2026-12-24", primary="pending"):
        import contextlib
        import io
        owner = {"login": "owner"}
        statuses = [{"id": 1, "context": pr.PRIMARY_CONTEXT, "state": primary, "creator": owner,
                     "description": "quota-pending base=" + "a" * 40}]
        if astra_state:
            statuses.append({"id": 2, "context": pr.ASTRA["CONTEXT"], "state": astra_state, "creator": owner,
                             "description": "x base=" + "a" * 40})
        rows = [{"number": 7, "title": "t", "state": "closed", "merged_at": merged, "head": {"sha": SHA}}]
        api = FakeAPI(lambda path: rows if path.startswith("/pulls") else statuses)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pr.list_pending(api)
        return "#7 " in out.getvalue()

    def test_only_a_merged_pending_pr_is_settled_by_the_backfill(self):
        self.assertFalse(self._pending("success"))
        self.assertTrue(self._pending(None))
        self.assertTrue(self._pending("failure"))
        self.assertTrue(self._pending("success", merged=None))          # 尚未合併:仍要目前的模型
        self.assertTrue(self._pending("success", primary="failure"))    # 目前的模型已要求修改,不可被蓋掉

    def test_only_a_quota_pending_head_is_accepted(self):
        base = "a" * 40
        self.assertTrue(pr.quota_pending({"state": "pending", "description": "quota-pending base=" + base}))
        for state, text in (("pending", "review in progress"), ("pending", "quota-pending"), ("failure", "quota-pending base=" + base),
                            ("failure", "REQUEST_CHANGES base=" + base), ("success", "APPROVE base=" + base)):
            status = {"id": 1, "context": pr.PRIMARY_CONTEXT, "state": state, "creator": {"login": "owner"}, "description": text}
            self.assertFalse(pr.quota_pending(status))
            api = FakeAPI(lambda path, status=status: [status])
            for argv in (["x", "--astra"], ["x", "--astra", "--pr", "7"]):
                err = io.StringIO()
                with mock.patch.object(pr, "API", lambda repo, api=api: api), mock.patch.object(sys, "argv", argv), \
                        mock.patch.object(pr, "git", lambda *a, **k: SHA), mock.patch.object(pr, "run_review") as review, \
                        contextlib.redirect_stderr(err):
                    self.assertEqual(pr.main(), 1)
                review.assert_not_called()
                self.assertIn("quota-pending Gemini review", err.getvalue())
        self.assertFalse(pr.quota_pending(None))
        self.assertEqual(pr.CONTEXT, pr.PRIMARY_CONTEXT)

    def test_the_codex_wrapper_is_used_and_the_base_comes_from_the_pending_status(self):
        for name, value in pr.ASTRA.items():
            setattr(pr, name, value)
        with mock.patch.object(pr.subprocess, "run") as run, mock.patch.object(pr, "bash", lambda: "bash"):
            run.return_value.returncode = 5
            pr.run_review("targeted", "a" * 40, SHA, None, None)
        self.assertEqual(run.call_args[0][0][:3], ["bash", "tools/codex_review.sh", "targeted"])
        pending = [{"id": 1, "context": pr.PRIMARY_CONTEXT, "creator": {"login": "owner"},
                    "description": "quota-pending base=" + "c" * 40}]
        self.assertEqual(pr.reviewed_base(FakeAPI(lambda path: pending), SHA), "c" * 40)


class LegacyBaseTests(unittest.TestCase):
    def test_backfill_recovers_the_base_from_the_legacy_status(self):
        """外審 PR #58:舊模型留下 quota-pending、main 已含該 head → 補審範圍要從舊 context 取回。"""
        owner = {"login": "owner"}
        legacy = [{"id": 1, "context": pr.LEGACY_CONTEXT, "creator": owner,
                   "description": "quota-pending base=" + "c" * 40}]
        self.assertEqual(pr.reviewed_base(FakeAPI(lambda path: legacy), SHA), "c" * 40)
        both = legacy + [{"id": 2, "context": pr.CONTEXT, "creator": owner,
                          "description": "REQUEST_CHANGES base=" + "d" * 40}]
        self.assertEqual(pr.reviewed_base(FakeAPI(lambda path: both), SHA), "d" * 40)   # 目前 context 優先


class BackfillWorktreeTests(unittest.TestCase):
    """外審 PR #79:補審歷史 PR 不可 checkout 舊 head 再跑 —— 那會連 pr_review.py / wrapper
    一起退回舊版,用舊模型審、寫舊 status context。工具與模型留在目前 checkout,被審的 exact
    head 放在同一 repo 的另一個乾淨 worktree(--worktree),wrapper 以 CODEX_REVIEW_TARGET 接收。"""

    def setUp(self):
        import subprocess
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.repo = base / "repo"
        self.repo.mkdir()

        def run(*args, cwd=self.repo):
            subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)
        self.run_git = run
        run("init", "-q")
        run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "x")
        self.wt = base / "wt"
        run("worktree", "add", "-q", "--detach", str(self.wt), "HEAD")
        self.other = base / "other"
        self.other.mkdir()
        run("init", "-q", cwd=self.other)

    def test_accepts_only_a_clean_separate_worktree_of_this_repo(self):
        from unittest.mock import patch
        with patch.object(pr, "ROOT", self.repo.resolve()):
            self.assertEqual(pr.backfill_target(str(self.wt)), self.wt.resolve())
            with self.assertRaisesRegex(pr.Blocked, "separate worktree"):
                pr.backfill_target(str(self.repo))
            with self.assertRaisesRegex(pr.Blocked, "this repository"):
                pr.backfill_target(str(self.other))
            (self.wt / "stray.txt").write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(pr.Blocked, "clean"):
                pr.backfill_target(str(self.wt))

    def test_review_runs_current_tools_against_the_target(self):
        import subprocess
        from unittest.mock import patch
        seen = {}

        def fake_run(args, cwd=None, env=None, stdin=None):
            seen.update(cwd=cwd, env=env)
            return subprocess.CompletedProcess(args, 64)
        with patch.object(pr, "ROOT", self.repo), patch.object(pr, "TARGET", self.wt), \
             patch.object(pr, "bash", return_value="bash"), \
             patch.object(pr, "wrapper", return_value="tools/codex_review.sh"), \
             patch.object(pr.subprocess, "run", side_effect=fake_run):
            pr.run_review("targeted", "b" * 40, SHA, None, None)
        self.assertEqual(seen["cwd"], self.repo, "工具從目前 checkout 執行")
        self.assertEqual(seen["env"]["CODEX_REVIEW_TARGET"], str(self.wt))
        with patch.object(pr, "ROOT", self.repo), patch.object(pr, "TARGET", None), \
             patch.dict(pr.os.environ, {"CODEX_REVIEW_TARGET": "stale"}), \
             patch.object(pr, "bash", return_value="bash"), \
             patch.object(pr, "wrapper", return_value="tools/codex_review.sh"), \
             patch.object(pr.subprocess, "run", side_effect=fake_run):
            pr.run_review("targeted", "b" * 40, SHA, None, None)
        self.assertNotIn("CODEX_REVIEW_TARGET", seen["env"], "一般審查不可沿用外部殘留的 target")

    def test_wrapper_reviews_and_proves_the_target_worktree(self):
        text = (ROOT / "tools" / "codex_review.sh").read_text(encoding="utf-8")
        self.assertEqual(text.count("--git-common-dir)"), 2, "target 必須與本 repo 共用 git-common-dir")
        for needle in ('--cd "$TARGET_ROOT"', '( cd "$TARGET_ROOT" && "$CODEX_BIN" exec resume',
                       '[ "$(git -C "$TARGET_ROOT" rev-parse HEAD)" = "$TIP" ]', '--repo "$TARGET_ROOT"',
                       '"$REPO_ROOT/tools/gpt_diff_review.py" which'):
            self.assertIn(needle, text)
        self.assertNotIn('--cd "$REPO_ROOT"', text)

    def test_wrapper_refuses_a_target_from_another_repository(self):
        import os
        import shutil
        import subprocess
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash not available")
        env = {**os.environ, "CODEX_REVIEW_TARGET": str(self.other)}
        r = subprocess.run([bash, str(ROOT / "tools" / "codex_review.sh"), "targeted", "HEAD"],
                           cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 64)
        self.assertIn("CODEX_REVIEW_TARGET", r.stderr)

    def test_verify_session_only_accepts_worktrees_of_this_repo(self):
        spec = importlib.util.spec_from_file_location("gpt_diff_review_t", ROOT / "tools" / "gpt_diff_review.py")
        gpt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gpt)
        from unittest.mock import patch
        with patch.object(gpt, "ROOT", self.repo):
            self.assertEqual(gpt.review_target(None), self.repo)
            self.assertEqual(gpt.review_target(str(self.wt)), self.wt)
            with self.assertRaisesRegex(gpt.ReviewError, "this repository"):
                gpt.review_target(str(self.other))
