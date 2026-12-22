# -*- coding: utf-8 -*-
"""2026-12-22:抓新聞全文時 segfault(exit 139),整班沒信。當機而信還沒寄 → 同一班重跑一次。"""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import fulltext_fetch as ftf
import morning_report as mr
from tools import native_crash_retry as ncr

ROOT = Path(__file__).resolve().parents[1]
SEGV = -int(signal.SIGSEGV)


@pytest.fixture
def runs(tmp_path, monkeypatch):
    """假的晨報:`script` 依序給每一次的 (結束碼, 動作);回每一次收到的環境變數。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("ARTICLE_EXTRACTOR", raising=False)
    (tmp_path / "state").mkdir()
    (tmp_path / "state/run_manifest.json").write_text("yesterday", encoding="utf-8")
    seen, script = [], []

    def run(cmd, env=None, **_k):
        seen.append(env)
        code, action = script.pop(0)
        if action:
            action()
        return SimpleNamespace(returncode=code)

    monkeypatch.setattr(ncr.subprocess, "run", run)
    return SimpleNamespace(seen=seen, script=script, state=tmp_path / "state")


def test_a_crash_before_sending_is_retried_without_the_extractor(runs):
    runs.script[:] = [(SEGV, None), (0, None)]
    assert ncr.main(["morning_report.py"]) == 0
    first, second = runs.seen
    assert "ARTICLE_EXTRACTOR" not in first and second["ARTICLE_EXTRACTOR"] == "off"
    assert first["PYTHONFAULTHANDLER"] == second["PYTHONFAULTHANDLER"] == "1"


def test_only_one_retry_and_the_crash_stays_visible(runs):
    runs.script[:] = [(SEGV, None), (SEGV, None)]
    assert ncr.main(["morning_report.py"]) == 128 - SEGV
    assert len(runs.seen) == 2


@pytest.mark.parametrize("name", ["run_manifest.json", "delivery_receipt.json"])
def test_never_retried_once_the_run_reached_delivery(runs, name):
    """寄信前先寫 manifest、寄完寫收據:動過任一個就可能已寄出,不可再寄一封。"""
    runs.script[:] = [(SEGV, lambda: (runs.state / name).write_text("today", encoding="utf-8"))]
    assert ncr.main(["morning_report.py"]) == 128 - SEGV
    assert len(runs.seen) == 1


@pytest.mark.parametrize("code", [0, 1, 2, -int(signal.SIGTERM), -9])
def test_ordinary_failures_and_cancellation_are_not_retried(runs, code):
    runs.script[:] = [(code, None)]
    assert ncr.main(["morning_report.py"]) == (code if code >= 0 else 128 - code)
    assert len(runs.seen) == 1


def test_a_late_crash_is_not_retried(runs, monkeypatch):
    clock = iter([0.0, ncr.RETRY_WINDOW_SECONDS + 1.0])
    monkeypatch.setattr(ncr.time, "monotonic", lambda: next(clock))
    runs.script[:] = [(SEGV, None)]
    assert ncr.main(["morning_report.py"]) == 128 - SEGV
    assert len(runs.seen) == 1


def test_half_written_state_is_reset_only_in_ci(monkeypatch):
    calls = []
    monkeypatch.setattr(ncr.subprocess, "run", lambda cmd, **_k: calls.append(cmd))
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    ncr._reset_state()
    assert calls == [], "本機的 state 絕不能被還原"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    ncr._reset_state()
    assert [c[:2] for c in calls] == [["git", "checkout"], ["git", "clean"]]
    assert all(c[-2:] == ["--", "state"] for c in calls)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 訊號語意;Linux CI 會跑")
def test_a_real_segfault_is_recovered_end_to_end(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "report.py").write_text(
        "import os, signal\n"
        "if os.environ.get('ARTICLE_EXTRACTOR') == 'off':\n"
        "    print('SENT')\n"
        "else:\n"
        "    os.kill(os.getpid(), signal.SIGSEGV)\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "ARTICLE_EXTRACTOR")}
    done = subprocess.run([sys.executable, str(ROOT / "tools/native_crash_retry.py"), "report.py"],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "SENT" in done.stdout
    assert "Segmentation fault" in done.stderr and "report.py" in done.stderr, "log 要看得到當在哪一行"


def test_the_disabled_extractor_falls_back_and_is_recorded(monkeypatch):
    monkeypatch.setenv("ARTICLE_EXTRACTOR", "off")
    monkeypatch.setattr(mr, "_TRAFILATURA_UNAVAILABLE", False)
    monkeypatch.setattr(mr, "_DEGRADED_STEPS", [])
    text, extracted = mr._extract_article_text("<html><body><p>台積電今日公告</p></body></html>")
    assert "台積電今日公告" in text and extracted is False
    assert mr._DEGRADED_STEPS == ["article_extractor"]


def test_articles_are_extracted_one_at_a_time(monkeypatch):
    """trafilatura 的解析器是整個模組共用的 C 物件:並行下載可以,並行抽取不行。"""
    active, peak, guard = [0], [0], threading.Lock()

    def extract(html, favor_precision):
        with guard:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.01)
        with guard:
            active[0] -= 1
        return html

    monkeypatch.delenv("ARTICLE_EXTRACTOR", raising=False)
    monkeypatch.setitem(sys.modules, "trafilatura", SimpleNamespace(extract=extract))
    news = [{"source_item_id": f"s{i}"} for i in range(12)]
    got = ftf.fetch_targets(news, [n["source_item_id"] for n in news],
                            lambda item, _t, _l: bool(ftf.extract_article(item["source_item_id"])),
                            lambda: 999.0, 1.0)
    assert got == 12 and peak[0] == 1


def test_the_workflow_runs_the_report_through_the_launcher():
    wf = yaml.safe_load((ROOT / ".github/workflows/morning-report-b.yml").read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["send-report"]["steps"] if s.get("id") == "report")
    assert step["run"] == "python tools/native_crash_retry.py morning_report.py"
