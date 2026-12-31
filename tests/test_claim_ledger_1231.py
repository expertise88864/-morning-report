"""Podcast 看多看空收緊,以及「先記後看」的主張紀錄(使用者 2026-12-31 同意;不做排行榜)。"""
import datetime as dt
import json

import pandas as pd
import pytest

import claim_ledger as cl
import podcast_card
import podcast_stance as stance
import state_store

TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2027, 1, 5, 6, 30, tzinfo=TPE)


def _said(name="甲公司", code="1101", quote="我覺得甲公司明年會繼續漲。", **more):
    return {"name": name, "code": code, "market": "TW", "direction": "bullish", "stance_basis": "investment_view",
            "claim_type": "direction", "speaker": "host", "stance_quote": quote, **more}


def _digest(*tickers, guid="g1"):
    text = "".join(t["stance_quote"] for t in tickers)
    return {"show": {"name": "節目", "episodes": [{"guid": guid, "published": "Mon, 04 Jan 2027 18:00:00 +0800",
                                                 "digest": stance.validate_digest({"tickers": list(tickers)}, text)}]}}


@pytest.mark.parametrize("change,status", [
    ({"claim_type": "description"}, "non_investment"),            # 「2020 年用 28.9 元買進」這類往事
    ({"speaker": "company"}, "non_investment"),                   # 總經理講自家公司
    ({"claim_type": "condition", "condition": "跌回 900 元以下"}, "conditional"),
    ({"claim_type": None}, "unverified"), ({"speaker": "narrator"}, "unverified"),
])
def test_only_a_plain_view_becomes_a_label(change, status):
    row = stance.validate_ticker(_said() | change, _said()["stance_quote"])
    assert stance.direction(row) == "unknown" and row["direction_evidence"]["status"] == status
    assert stance.direction(stance.validate_ticker(_said(claim_type="level"), _said()["stance_quote"])) == "bullish"


def test_one_sentence_about_a_whole_industry_is_nobodys_label():
    quote = "大家在手訂單都創新高，廠務公司都不錯。"
    got = stance.validate_digest({"tickers": [_said(quote=quote), _said("乙公司", "1102", quote)]}, quote)
    assert [stance.direction(t) for t in got["tickers"]] == ["unknown", "unknown"]
    assert got["direction_quality"]["non_investment"] == 2


def test_the_card_says_who_said_it():
    quote = "我覺得乙公司會跌，不要碰。"
    shown = podcast_card.render({"show": "節目", "title": "一集", "digest": _digest(
        _said(), _said("乙公司", "1102", quote, direction="bearish", speaker="guest"))["show"]["episodes"][0]["digest"]}, "")
    assert "<b>主持人看多</b> 甲公司（1101）" in shown and "<b>來賓看空</b> 乙公司（1102）" in shown


def test_a_claim_is_written_once_and_repeats_are_kept_but_not_scored():
    rows = []
    assert cl.collect(rows, _digest(_said(horizon="明年")), NOW) == 1 and cl.collect(rows, _digest(_said(horizon="明年")), NOW) == 0
    assert (rows[0]["horizon"], rows[0]["skip"], rows[0]["recorded"]) == ("明年", "", "2027-01-05T06:30:00+08:00")
    cl.collect(rows, _digest(_said(quote="甲公司我還是看好它會漲。"), guid="g2"), NOW + dt.timedelta(days=3))
    cl.collect(rows, _digest(_said(quote="甲公司我還是一直看好它。"), guid="g3"), NOW + dt.timedelta(days=40))
    cl.collect(rows, _digest(_said(claim_type="condition"), guid="g4"), NOW)
    cl.collect(rows, _digest(_said(code="聽不清"), guid="g5"), NOW)
    assert [r["skip"] for r in rows] == ["", "28 天內重複", "", "有前提", "代號無法確認"]
    old = _digest(_said())
    old["show"]["episodes"][0]["digest"]["tickers"][0]["direction_evidence"]["version"] = 1
    assert cl.collect([], old, NOW) == 0                          # 收緊以前的標籤三成是錯的,不進帳本


def _bars(closes, start="2027-01-04"):
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, periods=len(closes))]
    return [(d, c - 1.0, c) for d, c in zip(days, closes)]


def test_prices_fill_in_once_from_the_first_open_after_recording():
    rows = []
    cl.collect(rows, _digest(_said()), NOW)
    bars = {"1101.TWO": _bars([10.0, 11, 12, 13, 14, 15, 16]), "0050.TW": _bars([101.0] * 7)}
    assert cl.settle(rows, bars, NOW) == 0                        # 今天還沒開盤
    cl.settle(rows, bars, NOW + dt.timedelta(days=1))
    assert rows[0]["entry"] == ["2027-01-05", 10.0] and rows[0]["symbol"] == "1101.TWO" and rows[0]["r5"] is None
    cl.settle(rows, bars, NOW + dt.timedelta(days=7))
    assert rows[0]["r5"] == ["2027-01-11", 50.0, 1.0] and rows[0]["r20"] is None
    kept = json.loads(json.dumps(rows))
    cl.settle(rows, {"1101.TWO": _bars([99.0] * 7), "0050.TW": _bars([1.0] * 7)}, NOW + dt.timedelta(days=7))
    assert rows == kept                                           # 已填的不再改


def test_an_american_claim_waits_for_the_evening_session():
    rows = []
    cl.collect(rows, _digest(_said("Apple", "AAPL", market="US")), NOW)
    bars = {"AAPL": _bars([200.0] * 3), "SPY": _bars([600.0] * 3)}
    cl.settle(rows, bars, dt.datetime(2027, 1, 6, 5, 0, tzinfo=TPE))
    assert rows[0]["entry"] is None                               # 05:00 那天可能還沒收完
    cl.settle(rows, bars, dt.datetime(2027, 1, 6, 6, 30, tzinfo=TPE))
    assert rows[0]["entry"] == ["2027-01-05", 199.0]


class _Yahoo:
    def __init__(self, bars):
        self.bars, self.asked = bars, []

    def download(self, symbols, **how):
        self.asked.append((symbols, how["start"], how["auto_adjust"]))
        return pd.concat({s: pd.DataFrame({"Open": [b[1] for b in self.bars[s]], "Close": [b[2] for b in self.bars[s]]},
                                          index=pd.to_datetime([b[0] for b in self.bars[s]]))
                          for s in symbols if s in self.bars}, axis=1)


def test_the_file_survives_a_failed_download_and_a_broken_file_is_not_overwritten(tmp_path):
    ledger, source = tmp_path / "claims.json", tmp_path / "digest.json"
    source.write_text(json.dumps(_digest(_said())), encoding="utf-8")
    write = lambda path, text: path.write_text(text, encoding="utf-8")   # noqa: E731
    broken = type("Y", (), {"download": staticmethod(lambda *a, **k: None)})
    with pytest.raises(TypeError):                                # 股價抓不到:要說出來,但說法先記下
        cl.update(ledger, source, broken, write, NOW)
    assert len(json.loads(ledger.read_text(encoding="utf-8"))) == 1
    yahoo = _Yahoo({"1101.TW": _bars([10.0, 11, 12]), "0050.TW": _bars([101.0] * 3)})
    assert "新增 0 筆、補上 1 個" in cl.update(ledger, source, yahoo, write, NOW + dt.timedelta(days=1))
    assert yahoo.asked == [(["0050.TW", "1101.TW", "1101.TWO"], "2027-01-05", True)]
    assert json.loads(ledger.read_text(encoding="utf-8"))[0]["entry"] == ["2027-01-05", 10.0]
    ledger.write_text("{壞", encoding="utf-8")
    with pytest.raises(state_store.StateCorrupt):
        cl.update(ledger, source, yahoo, write, NOW)
    assert ledger.read_text(encoding="utf-8") == "{壞"


def test_production_records_before_the_push_and_a_failure_does_not_stop_it(monkeypatch, capsys):
    import morning_report as mr
    order = []
    monkeypatch.setattr(mr, "_git_commit_and_push_state", lambda paths, msg: order.append(paths))
    monkeypatch.setattr(mr._claims, "update", lambda path, *a: order.append(path) or "好")
    mr.persist_delivered_report_state(None, [], mark_podcasts=False)
    assert order[0] == mr.CLAIM_LEDGER_FILE and str(mr.CLAIM_LEDGER_FILE) in order[1]
    monkeypatch.setattr(mr._claims, "update", lambda *a: 1 / 0)
    mr.persist_delivered_report_state(None, [], mark_podcasts=False)
    assert len(order) == 3 and "::warning title=claim-ledger::" in capsys.readouterr().out


def test_a_claim_that_can_never_settle_stops_holding_the_download_back():
    rows = []
    cl.collect(rows, _digest(_said()), NOW)
    rows[0].update(symbol="1101.TW", entry=["2027-01-05", 10.0])
    assert cl._open_rows(rows, NOW + dt.timedelta(days=60)) == rows      # 春節連假也夠 20 個交易日
    assert cl._open_rows(rows, NOW + dt.timedelta(days=100)) == []
    rows[0]["entry"] = None
    assert cl._open_rows(rows, NOW + dt.timedelta(days=cl.GIVE_UP_DAYS - 1)) == rows and cl._open_rows(rows, NOW + dt.timedelta(days=cl.GIVE_UP_DAYS + 1)) == []


def test_a_zero_volume_day_is_not_a_trading_day():
    days = pd.to_datetime(["2027-01-05", "2027-01-06", "2027-01-07"])
    frame = pd.concat({"1101.TW": pd.DataFrame({"Open": [10.0, 11, 12], "Close": [10.0, 11, 12], "Volume": [0, 500, 500]}, index=days)}, axis=1)
    yahoo = type("Y", (), {"download": staticmethod(lambda *a, **k: frame)})
    assert [bar[0] for bar in cl.fetch(yahoo, ["1101.TW"], "2027-01-05")["1101.TW"]] == ["2027-01-06", "2027-01-07"]


@pytest.mark.parametrize("quote", ["", "逐字稿裡沒有的一句話。"])
def test_a_shared_missing_quote_still_counts_as_missing_evidence(quote):
    got = stance.validate_digest({"tickers": [_said(quote=quote), _said("乙公司", "1102", quote)]}, "節目裡真正說的是別的事。")
    assert got["direction_quality"]["unverified"] == 2 and got["direction_quality"]["non_investment"] == 0
