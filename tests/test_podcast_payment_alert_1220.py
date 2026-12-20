"""2026-12-20:DeepSeek 擋下 Podcast 摘要(402 餘額不足/401 金鑰)時當班就告警。

12-19 生產:餘額在週六晚上用完,三班 Podcast 全被 402 擋下,workflow 卻是綠的、沒有告警,
直到隔天晨報寄出才由品質信說出來。所有供應商請求一律 mock,不呼叫付費 API。
"""
import datetime as dt
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
import yaml

import podcast_digest as pd
from tools import podcast_alert, quality_alert

ROOT = Path(__file__).resolve().parents[1]


def _http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"offline HTTP {status}", response=response)


@pytest.mark.parametrize("status,reason", [(402, "payment"), (401, "auth")])
def test_a_refused_request_is_raised_as_provider_refused(monkeypatch, status, reason):
    post, sleep = Mock(side_effect=_http_error(status)), Mock()
    monkeypatch.setattr(pd.requests, "post", post)
    monkeypatch.setattr(pd.time, "sleep", sleep)
    with pytest.raises(pd.ProviderRefused, match=f"HTTP {status}") as info:
        pd.deepseek_digest("離線逐字稿")
    assert info.value.reason == reason and post.call_count == 1
    sleep.assert_not_called()


@pytest.mark.parametrize("status", [400, 403, 404, 422, 500])
def test_other_failures_are_not_provider_refusals(monkeypatch, status):
    monkeypatch.setattr(pd.requests, "post", Mock(side_effect=_http_error(status)))
    monkeypatch.setattr(pd.time, "sleep", Mock())
    with pytest.raises(RuntimeError) as info:
        pd.deepseek_digest("離線逐字稿")
    assert not isinstance(info.value, pd.ProviderRefused)


def _run_main(monkeypatch, tmp_path, outcomes):
    cfg = {"key": "show", "name": "Show", "search": "Show", "priority": 1}
    monkeypatch.setattr(pd, "DEEPSEEK_API_KEY", "test")
    monkeypatch.setattr(pd, "PODCASTS", [cfg])
    monkeypatch.setattr(pd, "load_state", lambda: {})
    entries = [({"id": f"ep{i}", "title": f"ep{i}"}, f"https://example.com/{i}.mp3", 10)
               for i in range(len(outcomes))]
    monkeypatch.setattr(pd, "find_new_episodes", lambda *a, **k: entries)
    tried, saved = [], []

    def process(cfg, state, entry, audio_url):
        tried.append(entry["id"])
        outcome = outcomes[len(tried) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(pd, "process_episode", process)
    monkeypatch.setattr(pd, "save_state", lambda state: saved.append(True))
    out = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    code = pd.main()
    return code, tried, saved, (out.read_text(encoding="utf-8") if out.exists() else "")


def test_a_refusal_stops_the_run_keeps_finished_digests_and_raises_the_alert(monkeypatch, tmp_path):
    refused = pd.ProviderRefused("payment", "DeepSeek 摘要失敗: offline HTTP 402")
    code, tried, saved, output = _run_main(monkeypatch, tmp_path, [True, refused, True, True])
    assert code == 0, "已完成的摘要仍要 commit,告警交給獨立步驟"
    assert tried == ["ep0", "ep1"], "被拒之後其餘新集不再白白下載與轉錄"
    assert saved == [True], "被拒之前完成的那集照常落盤"
    assert output == "refused=payment\n"


def test_an_ordinary_failure_does_not_raise_the_alert(monkeypatch, tmp_path):
    code, tried, _, output = _run_main(monkeypatch, tmp_path, [RuntimeError("timeout"), True])
    assert code == 0 and tried == ["ep0", "ep1"] and output == ""


@pytest.mark.parametrize("reason,needle", [("payment", "餘額不足"), ("auth", "金鑰無效")])
def test_the_alert_says_what_to_do_and_that_it_recovers_by_itself(reason, needle):
    msg = podcast_alert.build_message(reason, "https://run", dt.datetime(2026, 12, 19, 21, 40))
    assert msg["Subject"].startswith("[晨報品質] 2026-12-19 21:40 Podcast 摘要被 DeepSeek 擋下")
    assert needle in msg["Subject"]
    body = msg.get_content()
    for text in ("重試不會好", "72 小時", "自動補做", "https://run"):
        assert text in body


def test_the_alert_uses_the_quality_mailbox_and_never_prints_it(monkeypatch, capsys):
    sent = []

    class FakeSMTP:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, **k):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg: EmailMessage):
            sent.append(msg)

    monkeypatch.setattr(quality_alert.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(podcast_alert.quality_alert.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("GMAIL_USER", "bot@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "x")
    monkeypatch.setenv("RECIPIENT", "main@example.com")
    monkeypatch.setenv("QUALITY_RECIPIENT", "ops@example.com")
    monkeypatch.setenv("PODCAST_REFUSED", "payment")
    assert podcast_alert.main() == 0
    assert sent and sent[0]["To"] == "ops@example.com"
    assert "ops@example.com" not in capsys.readouterr().out
    monkeypatch.delenv("GMAIL_APP_PASSWORD")
    assert podcast_alert.main() == 1, "缺憑證要失敗,不可假裝寄出"


def test_the_workflow_alerts_after_the_commit_whenever_the_digest_reports_a_refusal():
    flow = yaml.safe_load((ROOT / ".github/workflows/podcast-digest.yml").read_text(encoding="utf-8"))
    steps = flow["jobs"]["digest"]["steps"]
    names = [s.get("name") for s in steps]
    digest = steps[names.index("Run podcast digest")]
    alert = steps[names.index("DeepSeek 拒絕告警")]
    assert digest["id"] == "digest"
    assert names.index("DeepSeek 拒絕告警") > names.index("Commit & push state")
    assert "always()" in alert["if"] and "steps.digest.outputs.refused" in alert["if"]
    assert alert["run"] == "python tools/podcast_alert.py"
    assert alert["env"]["PODCAST_REFUSED"] == "${{ steps.digest.outputs.refused }}"
    assert "continue-on-error" not in alert
