"""早上補寄(ops/cloudflare-morning-trigger)只在確定對方沒收下信時重跑:寄送失敗要記下「有沒有可能已收下」。"""
import json
import smtplib

import pytest

import morning_report as mr


@pytest.fixture
def manifest(tmp_path, monkeypatch):
    path = tmp_path / "run_manifest.json"
    path.write_text(json.dumps({"date": "2026-12-27 06:06"}), encoding="utf-8")
    monkeypatch.setattr(mr, "RUN_MANIFEST_FILE", path)
    monkeypatch.setattr(mr, "_git_commit_and_push_state", lambda *a, **k: None)
    monkeypatch.setattr(mr, "_publish_terminal_outcome", lambda *a, **k: None)
    monkeypatch.setattr(mr.time, "sleep", lambda _: None)
    monkeypatch.setattr(mr, "GMAIL_USER", "sender@example.com")
    monkeypatch.setattr(mr, "GMAIL_APP_PASSWORD", "x")
    monkeypatch.setattr(mr, "RECIPIENTS", ["reader@example.com"])
    return path


def _server(fail_at):
    class Server:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a):
            if fail_at == "login":
                raise smtplib.SMTPServerDisconnected("closed")
        def send_message(self, *a, **k):
            raise smtplib.SMTPServerDisconnected("closed after DATA")
    return Server


@pytest.mark.parametrize("fail_at, uncertain", [("login", False), ("data", True)])
def test_a_failed_send_says_whether_gmail_may_have_taken_it(manifest, monkeypatch, fail_at, uncertain):
    monkeypatch.setattr(mr.smtplib, "SMTP_SSL", _server(fail_at))
    with pytest.raises(smtplib.SMTPServerDisconnected) as caught:
        mr.send_email("<p>晨報</p>", "晨報")
    mr._record_delivery_failure(caught.value)
    delivery = json.loads(manifest.read_text(encoding="utf-8"))["delivery"]
    assert (delivery["attempted"], delivery["success"], delivery["uncertain"]) == (True, False, uncertain)
    mr._mark_delivery_in_manifest(attempted=True, success=False, error="X")
    assert "uncertain" not in json.loads(manifest.read_text(encoding="utf-8"))["delivery"]   # 不沿用上一次的
