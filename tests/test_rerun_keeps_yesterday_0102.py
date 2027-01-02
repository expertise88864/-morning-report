"""2027-01-02 補寄:同一天第二封要拿 1/1 的信對答案,不是 12/31。

1/1、1/2、1/4 三天的信都預估 1/4 開盤,歷史只留最後一筆。當天第一封存檔時已取代 1/1 那筆,
第二封於是重複回顧 12/31 列過的結果,1/1 說的「台積電站上 2,185 元就算看錯」也沒人再追。
"""
import gzip
import json

import morning_report as mr

import call_ledger as cl
import news_corrections
import period_card
import plain_terms
import second_source
from session_calendar import replaced_letters, with_replaced

OLD = {"on": "2026-12-31", "t": "今早開低", "m": "TAIEX", "op": "above", "lv": 39750.0, "due": "2026-12-31"}
FRI = {"on": "2027-01-01", "t": "單日外資轉賣", "m": "2330", "op": "above", "lv": 2185.0, "due": "2027-01-04"}
SAT = {"on": "2027-01-02", "t": "中期還沒轉空", "m": "2330", "op": "below", "lv": 2135.0, "due": "2027-01-04"}
CLOSES = {"TAIEX": [["2026-12-30", 39076.0], ["2026-12-31", 38835.0]], "2330": [["2026-12-31", 2150.0]]}


def _save(monkeypatch, tmp_path, *entries):
    """照正式流程一封一封存檔,回最後的歷史。"""
    monkeypatch.setattr(mr, "STATE_FILE", tmp_path / "history.json")
    monkeypatch.setattr(mr, "backfill_actual_opens", lambda *_a, **_k: None)
    for entry in entries:
        assert mr.save_history_state(entry, days_to_keep=36500, push=False) is True
    return json.loads((tmp_path / "history.json").read_text(encoding="utf-8"))


def _letter(day, target, *calls, **more):
    return {"date": day, "target_session_date": target, "headline": f"{day} 的標題", "calls": list(calls), **more}


def _through_saturday(monkeypatch, tmp_path, *more):
    return _save(monkeypatch, tmp_path, _letter("2026-12-31", "2026-12-31", OLD), _letter("2027-01-01", "2027-01-04", FRI, pred_taiex=38577.5),
                 _letter("2027-01-02", "2027-01-04"), *more)


def test_the_second_letter_of_the_day_answers_to_yesterday(monkeypatch, tmp_path):
    history = _through_saturday(monkeypatch, tmp_path)
    assert [r["date"] for r in history] == ["2026-12-31", "2027-01-02"]           # 每個目標交易日仍只有一筆
    review = cl.review({"HISTORY": history, "MARKET_HISTORY": CLOSES}, "2027-01-02")
    assert [(c["on"], c["lv"], c["status"]) for c in review["calls"]] == [("2027-01-01", 2185.0, "open")]
    assert [c["lv"] for c in cl.carried(review, [SAT])] == [2185.0]                # 還沒到期,跟著補寄的信帶走


def test_a_third_letter_and_the_next_trading_day_still_remember(monkeypatch, tmp_path):
    again = _letter("2027-01-02", "2027-01-04", FRI, SAT)
    history = _through_saturday(monkeypatch, tmp_path, again, again)
    assert cl.previous(history, "2027-01-02")["date"] == "2027-01-01"
    assert cl.previous(history, "2027-01-04")["date"] == "2027-01-02"
    history = _through_saturday(monkeypatch, tmp_path, again, _letter("2027-01-04", "2027-01-04"))
    assert [x["date"] for x in history[-1]["replaced"]] == ["2027-01-01", "2027-01-02"]
    assert cl.previous(history, "2027-01-04")["calls"] == [FRI, SAT]               # 週一當天補寄,對的是週六的信


def test_predictions_of_a_replaced_letter_are_not_kept(monkeypatch, tmp_path):
    """留下來的只有說過的話;預測值再算一次會重複計入準確度。"""
    kept, = _through_saturday(monkeypatch, tmp_path)[-1]["replaced"]
    assert kept == {"date": "2027-01-01", "headline": "2027-01-01 的標題", "calls": [FRI]}


def test_an_ordinary_day_stores_nothing_extra(monkeypatch, tmp_path):
    history = _save(monkeypatch, tmp_path, _letter("2026-12-30", "2026-12-30"), _letter("2026-12-31", "2026-12-31"), _letter("2026-12-31", "2026-12-31"))
    assert not any("replaced" in r for r in history) and with_replaced(history) == history


def test_broken_records_are_skipped():
    assert replaced_letters([{"date": None}, {"date": "2027-01-01", "replaced": ["x", {"calls": []}]}], {"date": "2027-01-02"}) == [{"date": "2027-01-01"}]
    assert with_replaced([None, {"date": "2027-01-02", "replaced": ["x", {"calls": []}]}])[0]["date"] == "2027-01-02"
    assert with_replaced(None) == []


def test_the_weekly_card_and_corrections_see_the_replaced_letter(monkeypatch, tmp_path):
    history = _through_saturday(monkeypatch, tmp_path)
    assert [c["t"] for c in period_card._judged(history, CLOSES, "2026-12-28", "2027-01-03")] == ["今早開低", "單日外資轉賣"]
    log = tmp_path / "c.json"
    log.write_text(json.dumps([{"mail": "2026-12-30", "wrong": "甲", "right": "乙", "source": "s", "confirmed": "2026-12-31"}]), encoding="utf-8")
    with gzip.open(tmp_path / "2026-12-30.html.gz", "wt", encoding="utf-8") as mail:
        mail.write("<p>甲</p>")
    assert len(news_corrections.load("2027-01-02", tmp_path, history, log)) == 1
    history[-1]["replaced"][0]["corrected"] = ["2026-12-30:甲"]
    assert news_corrections.load("2027-01-02", tmp_path, history, log) == []


def test_terms_and_closes_of_the_replaced_letter_are_read(monkeypatch, tmp_path):
    """台股放假、美股有開盤的日子(228 前後):被取代的信存過前一個美股交易日的收盤(外審 PR #166)。"""
    history = _save(monkeypatch, tmp_path,
                    _letter("2027-02-26", "2027-03-01", terms=["HBM"], us_closes={"SOX": ["2027-02-25", 9000.0]}),
                    _letter("2027-02-27", "2027-03-01", sox_pct=1.0, us_closes={"SOX": ["2027-02-26", 9450.0]}))
    assert plain_terms.recent(history, "2027-02-27") == {"HBM"}
    live = {"MACRO": {"SOX": {"close": 9450.0, "prev_close": 9356.4, "change_pct": 1.0, "session": "2027-02-26"}}}
    assert second_source.recall(live, history) == ["SOX"] and live["MACRO"]["SOX"]["change_pct"] == 5.0
    # 現在抓到的 2/25 收盤和當時存的不同:不能拿它說前一封寫錯
    rows = {"MARKET_HISTORY": {"SOX": [["2027-02-25", 9130.0], ["2027-02-26", 9450.0]]}}
    assert cl.corrections({"HISTORY": history, **rows}, "2027-03-01") == []
    del history[-1]["replaced"]
    assert [f["real"] for f in cl.corrections({"HISTORY": history, **rows}, "2027-03-01")] == [3.5]


def test_the_prompt_lists_yesterdays_headline(monkeypatch, tmp_path):
    quotes = {"HISTORY": _through_saturday(monkeypatch, tmp_path), "REPORT_DAY": "2027-01-02"}
    assert "2027-01-01 的標題" in cl.prompt_block(quotes, lambda text, _n: text)
