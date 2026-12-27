"""早上補寄(ops/cloudflare-morning-trigger)只在確定信沒交出去時重跑:交給郵件伺服器之前要先留記號。"""
import smtplib

import pytest

import morning_report as mr
import receipt_handoff


@pytest.fixture
def mark(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_STARTED_MARK", str(tmp_path / "mail_started"))
    monkeypatch.setattr(mr.time, "sleep", lambda _: None)
    monkeypatch.setattr(mr, "GMAIL_USER", "sender@example.com")
    monkeypatch.setattr(mr, "GMAIL_APP_PASSWORD", "x")
    monkeypatch.setattr(mr, "RECIPIENTS", ["reader@example.com"])
    return tmp_path / "mail_started"


def _server(fail_at, mark):
    class Server:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a):
            if fail_at == "login":
                raise smtplib.SMTPServerDisconnected("closed")
        def send_message(self, *a, **k):
            assert mark.exists(), "記號要在交出去之前就寫好"
            raise smtplib.SMTPServerDisconnected("closed after DATA")
    return Server


@pytest.mark.parametrize("fail_at", ["login", "data"])
def test_the_mark_appears_only_when_the_message_may_have_left(mark, monkeypatch, fail_at):
    monkeypatch.setattr(mr.smtplib, "SMTP_SSL", _server(fail_at, mark))
    with pytest.raises(smtplib.SMTPServerDisconnected):
        mr.send_email("<p>晨報</p>", "晨報")
    assert mark.exists() == (fail_at == "data")


def test_a_mark_that_cannot_be_written_does_not_stop_the_mail(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MAIL_STARTED_MARK", str(tmp_path / "missing" / "mark"))
    receipt_handoff.mark_mail_started()
    assert "::error::寄信記號寫入失敗" in capsys.readouterr().out
    monkeypatch.delenv("MAIL_STARTED_MARK")
    receipt_handoff.mark_mail_started()
