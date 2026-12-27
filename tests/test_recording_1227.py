# -*- coding: utf-8 -*-
"""現行寫稿路徑(`deepseek_legacy_v1`)整條走一次,同時錄下輸入,再用錄存重播出同一份提示詞與版面。

`test_hermetic_pipeline_0904` 只走特化路徑,而每天寄出的信走的是這一條:2026-12-27 前沒有
任何一個測試從 `main()` 走到底。
"""
import collections
import datetime as dt
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import fixtures_analysis as fx
import morning_report as mr
import run_recording as rec
import test_hermetic_pipeline_0904 as hp

_ROOT = Path(mr.__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("recording_tool", _ROOT / "tools" / "recording.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

LINK = "https://news.example/cloud-capex"
WHY = "雲端業者把資本支出往後延一季,伺服器供應鏈的拉貨會先慢下來"
NEWS = [{"title": "Cloud providers push back capital spending by a quarter", "summary": "Server orders slow.",
         "source": "Reuters", "link": LINK, "published": "Thu, 03 Sep 2026 20:00:00 GMT", "importance": "critical",
         "category": "tech"}]
TEXT = f"""## 七、昨夜三大重點
- **雲端支出放緩**:{WHY}。[來源]({LINK})

## 八、科技板塊脈動
- **伺服器拉貨**:{WHY},下一季財報可以驗證。[來源]({LINK})

## 十一、我的明確立場
立場:中性
今天維持觀望,等利率方向確定。
- 判斷｜開高有限｜夜盤漲幅收斂。｜夜盤收在前高之上

## 十二、一句話總結
利率沒有下來之前,評價沒有再往上的空間。
"""


@pytest.fixture
def legacy(monkeypatch, tmp_path):
    original = hp._install

    def install(patch, **kw):
        net = original(patch, **kw)
        patch.setattr(mr, "LLM_PRIMARY_PROMPT_PROFILE", "deepseek_legacy_v1")
        patch.setattr(mr, "fetch_news", lambda *a, **k: [dict(n) for n in NEWS])
        patch.setattr(mr, "_call_deepseek", lambda prompt, role="primary": TEXT)
        return net
    monkeypatch.setattr(hp, "_install", install)
    monkeypatch.setenv("RECORD_DIR", str(tmp_path / "recording"))
    return tmp_path / "recording"


@pytest.mark.slow
def test_the_daily_path_reaches_the_letter_and_replays_from_its_recording(monkeypatch, legacy):
    monkeypatch.setattr(mr, "PORTFOLIO_1_NAME", "秘密帳戶")
    rc, _ = hp._run(monkeypatch, llm_json=fx.valid_analysis(), market_rows=3)
    assert rc == 0 and len(hp._SMTP.sent) == 1
    assert hp._manifest()["llm"]["analysis_origin"] == "legacy_primary"
    body = hp._SMTP.sent[0].get_payload()[-1].get_payload(decode=True).decode("utf-8")
    for sentence in ("伺服器供應鏈的拉貨會先慢下來", "暫不提供方向性結論"):   # 測試行情不足,總結由程式改寫
        assert sentence in body, sentence

    rows = rec.load(legacy)
    assert [r[0] for r in rows] == ["inputs", "llm", "render"]
    raw = "".join(p.read_text(encoding="utf-8") for p in legacy.glob("*.json"))
    assert '"~": "repr"' not in raw, "有型別還原不了,重播會少資料"
    assert "PORTFOLIO" not in raw and "秘密帳戶" not in raw

    out = tool.replay(legacy)
    assert out["prompt"] == out["recorded_prompt"]
    assert "伺服器供應鏈的拉貨會先慢下來" in out["html"]


def test_the_replay_clock_still_sees_timed_events_and_restored_datetimes(monkeypatch, tmp_path):
    """重播把「現在」固定住之後,錄存還原的時間仍要被認成時間,否則 48 小時事件整段消失(外審 PR #121)。"""
    monkeypatch.setenv("RECORD_DIR", str(tmp_path))
    at = dt.datetime.now(mr.TPE)
    soon = (at + dt.timedelta(hours=20)).replace(second=0, microsecond=0)
    calendar = [{"date": soon.replace(tzinfo=None), "time": f"{soon:%H:%M}", "title": "CPI y/y", "note": "預期 2.7%"}]
    rec.save("inputs", quotes={"EVENT_CALENDAR": calendar}, news=[])
    recorded = mr._format_event_scenarios(calendar)
    assert f"{soon:%H:%M}" in recorded

    monkeypatch.setattr(mr.dt, "datetime", mr.dt.datetime)   # 測試結束後還原真正的時鐘
    tool._freeze(tmp_path)
    assert abs(mr.dt.datetime.now(mr.TPE) - at) < dt.timedelta(minutes=1)
    (_, _, _, parts), = rec.load(tmp_path)
    assert mr._format_event_scenarios(parts["quotes"]["EVENT_CALENDAR"]) == recorded


def test_a_sunday_recording_says_it_cannot_be_replayed(monkeypatch, tmp_path):
    monkeypatch.setenv("RECORD_DIR", str(tmp_path))
    rec.save("llm", prompt="週日", text="週日綜合")
    with pytest.raises(SystemExit, match="週日綜合"):
        tool.main(["replay", str(tmp_path)])
    assert not (tmp_path / "replay.html").exists()


def test_pack_restores_types_json_would_lose():
    value = {"tuple": (1, "a"), 3: {"~": 1}, "set": {"x"}, "day": dt.date(2026, 12, 27), "none": None,
             "at": dt.datetime(2026, 12, 27, 6, 6, tzinfo=mr.TPE), "n": np.float64(1.5), "b": np.bool_(True),
             "od": collections.OrderedDict(k=[1, (2,)])}
    back = rec.unpack(json.loads(json.dumps(rec.pack(value))))
    assert back == {**value, "n": 1.5, "b": True, "od": {"k": [1, (2,)]}}
    assert type(back["n"]) is float and type(back["b"]) is bool


@pytest.mark.parametrize("tz", [None, "America/New_York", "Asia/Taipei"])
def test_daily_bars_come_back_with_their_dates(tz):
    frame = pd.DataFrame({"Close": [1.5, float("nan")], "Volume": [10, 20]},
                         index=pd.DatetimeIndex(["2026-12-24", "2026-12-25"], tz=tz))
    back = rec.unpack(json.loads(json.dumps(rec.pack({"f": frame, "s": frame["Close"]}))))
    pd.testing.assert_frame_equal(back["f"], frame, check_freq=False, check_index_type=False)
    assert back["s"].index.equals(back["f"].index) and back["s"].iloc[0] == 1.5
    assert str(back["f"].index.tz) == str(frame.index.tz)


def test_nothing_is_written_without_a_folder_and_failures_stay_quiet(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("RECORD_DIR", raising=False)
    rec.save("inputs", quotes={"QQQ": 1})
    assert not list(tmp_path.iterdir())
    blocked = tmp_path / "file"
    blocked.write_text("x", encoding="utf-8")
    monkeypatch.setenv("RECORD_DIR", str(blocked))
    rec.save("inputs", quotes={"QQQ": "內容不進 log"})
    assert "略過 inputs" in capsys.readouterr().err


def test_portfolio_never_enters_the_recording(monkeypatch, tmp_path):
    monkeypatch.setenv("RECORD_DIR", str(tmp_path))
    rec.save("inputs", quotes={"QQQ": 1, "PORTFOLIO_ACTUAL": {"p1": 5}})
    assert rec.load(tmp_path)[0][3] == {"quotes": {"QQQ": 1}}


@pytest.mark.skipif(not shutil.which("openssl"), reason="需要 openssl")
def test_the_workflow_encryption_opens_with_the_local_tool(tmp_path):
    key, cert = tmp_path / "k.key", tmp_path / "ops" / "c.pem"
    tool.make_key(key, cert)
    with pytest.raises(SystemExit):
        tool.make_key(key, cert)
    folder = tmp_path / "recording"
    folder.mkdir()
    (folder / "00_inputs.json").write_text("晨報", encoding="utf-8")
    import tarfile
    with tarfile.open(tmp_path / "recording.tgz", "w:gz") as tar:
        tar.add(folder, "recording")
    workflow = (_ROOT / ".github/workflows/morning-report-b.yml").read_text(encoding="utf-8")
    assert "openssl cms -encrypt -binary -aes-256-cbc -outform DER" in workflow
    subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-cbc", "-outform", "DER", "-in",
                    str(tmp_path / "recording.tgz"), "-out", str(tmp_path / "r.cms"), str(cert)], check=True)
    assert "晨報".encode() not in (tmp_path / "r.cms").read_bytes()
    opened = tool.open_recording(tmp_path / "r.cms", tmp_path / "out", key)
    assert (opened / "00_inputs.json").read_text(encoding="utf-8") == "晨報"


def test_only_the_encrypted_file_leaves_the_runner():
    workflow = (_ROOT / ".github/workflows/morning-report-b.yml").read_text(encoding="utf-8")
    assert 'if [ -f ops/recording/recording-cert.pem ]; then echo "RECORD_DIR=$RUNNER_TEMP/recording"' in workflow
    assert workflow.count("runner.temp }}/recording") == 1 and "path: ${{ runner.temp }}/recording.cms" in workflow
    upload = workflow.index("上傳加密錄存")
    assert workflow.index("交棒寄送收據(不等契約") < workflow.index("加密本班錄存") < upload
    assert "hashFiles('ops/recording/recording-cert.pem') != ''" in workflow
