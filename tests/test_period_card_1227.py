"""週日的本週成績單與 1/1 的年終檢討(2026-12-27 使用者同意)。"""
import datetime as dt
import re

import morning_report as mr
import period_card as pc
import pytest

SUNDAY = dt.date(2026, 12, 27)


def _text(page):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


def _year_rows(last="2026-12-31", start=100.0):
    day, value, rows = dt.date(2025, 12, 31), start, []
    while str(day) <= last:
        if day.weekday() < 5:
            rows.append((str(day), value))
            value += 1
        day += dt.timedelta(days=1)
    return rows


class Reply:
    def __init__(self, data=None, text=""):
        self.data, self.text = data, text

    def json(self):
        return self.data


def _flows(title, foreign="1,000,000,000", trust="-200,000,000", total="900,000,000"):
    return {"stat": "OK", "title": title, "data": [["自營商(自行買賣)", "0", "0", "60,000,000"], ["自營商(避險)", "0", "0", "40,000,000"],
                                                    ["投信", "0", "0", trust], ["外資及陸資(不含外資自營商)", "0", "0", foreign],
                                                    ["外資自營商", "0", "0", "0"], ["合計", "0", "0", total]]}


@pytest.fixture(autouse=True)
def _holidays(monkeypatch):
    monkeypatch.setattr(pc.tw_holidays, "CLOSED", frozenset({"2026-12-25", "2027-01-01"}))


def test_week_card_shows_week_and_year_moves():
    closes = {"TAIEX": [("2025-12-31", 100.0), ("2026-12-18", 200.0), ("2026-12-21", 210.0), ("2026-12-22", 205.0), ("2026-12-23", 190.0), ("2026-12-24", 220.0)],
              "10Y": [("2025-12-31", 4.0), ("2026-12-18", 5.0), ("2026-12-24", 5.1)]}
    page = _text(pc.week(closes, {"外資": 705.4, "投信": -124.0}, [], SUNDAY))
    assert "+10.0% +120.0%" in page and "+10bp +110bp" in page
    assert "台股 4 個交易日，12/25休市" in page and "+10、-5、-15、+30 點" in page
    assert "外資買超 705 億元，投信賣超 124 億元" in page


def test_a_missing_day_drops_the_daily_list_only():
    closes = {"TAIEX": [("2025-12-31", 100.0), ("2026-12-18", 200.0), ("2026-12-21", 210.0), ("2026-12-24", 220.0)]}
    page = _text(pc.week(closes, {"外資": 1.0, "投信": 2.0}, [], SUNDAY))
    assert "每天的漲跌" not in page and "全市場法人" in page and "+10.0%" in page


def test_week_across_new_year_counts_the_old_year_to_its_last_close():
    closes = {"GSPC": [("2025-12-31", 100.0), ("2026-12-24", 150.0), ("2026-12-31", 160.0), ("2027-01-02", 320.0)]}
    page = _text(pc.week(closes, {}, [], dt.date(2027, 1, 3)))
    assert "2026 年" in page and "+60.0%" in page and "+113.3%" in page


def test_no_prices_means_no_card():
    assert pc.week({}, {"外資": 1.0, "投信": 1.0}, [], SUNDAY) == ""


def test_the_weeks_calls_are_scored_once():
    call = {"on": "2026-12-22", "t": "加權守得住", "m": "TAIEX", "op": "below", "lv": 200.0, "due": "2026-12-28", "px": 205.0}
    closes = {"TAIEX": [("2025-12-31", 100.0), ("2026-12-18", 210.0), ("2026-12-21", 210.0), ("2026-12-22", 205.0), ("2026-12-23", 190.0), ("2026-12-24", 220.0)]}
    page = _text(pc.week(closes, {}, [{"calls": [call]}, {"calls": [call, {"on": "2026-12-24", "t": "看新聞", "w": "有沒有公告"}]}], SUNDAY))
    assert "這週寫下的 2 條判斷" in page and "看錯 1 條" in page and "1 條要看事件" in page
    assert "12/22說「加權守得住」" in page and page.count("加權守得住") == 1


def test_calls_without_prices_are_unknown_not_open(monkeypatch):
    """週日抓不到收盤時,已經看錯的判斷不可以說成「還沒到期」(外審 PR #130)。"""
    call = {"on": "2026-12-22", "t": "加權守得住", "m": "TAIEX", "op": "below", "lv": 200.0, "due": "2026-12-28", "px": 205.0}
    event = {"on": "2026-12-24", "t": "看新聞", "w": "有沒有公告"}
    history = [{"calls": [call, event]}]
    gspc = {"GSPC": [("2025-12-31", 100.0), ("2026-12-18", 110.0), ("2026-12-24", 120.0)]}
    page = _text(pc.week(gspc, {}, history, SUNDAY))
    assert "還沒到期 0 條，1 條要看事件，1 條沒有收盤價可以核對。" in page
    monkeypatch.setattr(pc, "_SEEN", gspc)
    said = pc.spoken(history, SUNDAY)
    assert len(said) == 1 and "看新聞" in said[0]
    monkeypatch.setattr(pc, "_SEEN", {})
    assert pc.spoken(history, SUNDAY) == []


def test_flows_must_match_the_period_and_add_up():
    good = _flows("115年12月21日 至 115年12月24日 三大法人買賣金額統計表")
    assert pc.week_flow(lambda url, **k: Reply(good), dt.date(2026, 12, 21)) == {"外資": 10.0, "投信": -2.0}
    old = _flows("115年12月14日 至 115年12月18日 三大法人買賣金額統計表")
    assert pc.week_flow(lambda url, **k: Reply(old), dt.date(2026, 12, 21)) == {}
    wrong = _flows("115年12月21日 至 115年12月24日", total="9,000,000,000")
    assert pc.week_flow(lambda url, **k: Reply(wrong), dt.date(2026, 12, 21)) == {}


def _year_get(broken=None):
    def get(url, **_):
        if "DGS2" in url:
            return Reply(text="observation_date,DGS2\n2025-12-31,3.47\n2026-12-29,4.80\n2026-12-30,4.85\n2026-12-31,.\n")
        month = int(url.split("monthDate=2026")[1][:2])
        return Reply(None if month == broken else _flows(f"115年{month:02d}月01日 至 115年{month:02d}月28日"))
    return get


def test_year_facts_need_all_twelve_months():
    naps = []
    facts = pc.year_facts(_year_get(), 2026, naps.append)
    assert facts["flow"] == {"外資": 120.0, "投信": -24.0} and facts["two"] == [3.47, "2026-12-30", 4.85]
    assert len(naps) == 12 and min(naps) >= 2
    assert "flow" not in pc.year_facts(_year_get(broken=6), 2026, naps.append)


def test_year_end_review_uses_only_facts_from_the_data():
    rows = _year_rows()
    rows[100:102] = [(rows[100][0], rows[99][1] * 1.1), (rows[101][0], rows[99][1] * 0.9)]
    ten = [(d, 4.0 + i * 0.004) for i, (d, _) in enumerate(rows)]
    page = _text(pc.year_end({"TAIEX": rows, "10Y": ten}, {"flow": {"外資": -34942.8, "投信": 13217.6}, "two": [3.47, "2026-12-30", 4.85]}, [], 2026))
    assert "2026 年終檢討" in page and "外資賣超 3.49 兆元，投信買超 1.32 兆元" in page
    assert "到 12/30，美國 2 年期利率從 3.47% 到 4.85%" in page and "從 0.53 變成" in page
    assert page.count(" 點） ") == 4


def test_year_end_review_waits_for_the_last_close(capsys):
    assert pc.year_end({"TAIEX": _year_rows("2026-12-30")}, {}, [], 2026) == ""
    assert "年終檢討略過" in capsys.readouterr().out


def test_year_end_review_is_only_on_new_years_day():
    quotes = {"MARKET_HISTORY": {"TAIEX": _year_rows()}, "YEAR_FACTS": {}, "HISTORY": []}
    assert "2026 年終檢討" in pc.new_year(quotes, "2027-01-01")
    assert pc.new_year(quotes, "2027-01-02") == "" and pc.new_year(quotes, "2026-12-31") == ""


def test_accuracy_says_which_forecast_lost_to_yesterdays_close():
    def row(day, pred):
        return {"target_session_date": day, "weighted_final_2330": pred, "actual_open_2330": 100.0, "actual_2330_prev_close": 99.0}
    keys = pc.forecast_review.FIELDS["台積電"]
    history = [{k: v for k, v in zip(("target_session_date", *keys), (day, pred, 100.0, 99.0))}
               for day, pred in (("2026-12-22", 95.0), ("2026-12-23", 95.0))]
    page = _text(pc._accuracy(history, "2026-12-21", "2026-12-27", 2, "準不準"))
    assert "台積電 5.00% 1.00%" in page and "台積電沒有贏過昨收" in page
    assert pc._accuracy(history, "2026-12-21", "2026-12-27", 3, "準不準") == ""


def test_the_start_date_belongs_to_the_reviewed_year():
    keys = pc.forecast_review.FIELDS["台積電"]
    history = [dict(zip(("target_session_date", *keys), (day, 95.0, 100.0, 99.0))) for day in ("2026-05-15", "2027-01-04", "2027-01-05")]
    page = _text(pc._accuracy(history, "2027-01-01", "2027-12-31", 2, "準不準", dated=True))
    assert "1/4 起，2 個交易日" in page and "5/15" not in page


@pytest.mark.parametrize("second", ["raise", None])
def test_a_failed_retry_keeps_what_was_already_downloaded(second):
    import pandas as pd
    asked = []

    class Yahoo:
        @staticmethod
        def download(symbols, **_):
            asked.append(list(symbols))
            if len(asked) == 2:
                if second:
                    raise OSError("429")
                return None
            days = pd.bdate_range("2026-10-01", periods=40)
            return pd.DataFrame({(s, "Close"): [100.0] * 40 for s in symbols if s != "^SOX"}, index=days)

    out = mr._mt.fetch(Yahoo)
    assert "SOX" not in out and "TAIEX" in out and len(asked) == 2


def test_dropped_symbols_are_downloaded_once_more():
    import pandas as pd
    asked = []

    class Yahoo:
        @staticmethod
        def download(symbols, **_):
            asked.append(list(symbols))
            got = [s for s in symbols if s != "^SOX" or len(asked) == 2]
            days = pd.bdate_range("2026-10-01", periods=40)
            return pd.DataFrame({(s, "Close"): [100.0] * 40 for s in got}, index=days)

    out = mr._mt.fetch(Yahoo)
    assert "SOX" in out and asked[1] == ["^SOX"] and len(asked) == 2


def test_both_mails_carry_the_cards():
    import inspect
    assert "_period.sunday" in inspect.getsource(mr.run_weekend_digest)
    assert "_period.new_year" in inspect.getsource(mr.render_html)


# ---- 週日回顧的寫稿素材 ----
def test_the_sunday_writer_gets_the_scored_calls_and_two_weeks_of_dates(monkeypatch, tmp_path):
    call = {"on": "2026-12-22", "t": "加權守得住", "m": "TAIEX", "op": "below", "lv": 200.0, "due": "2026-12-28", "px": 205.0}
    monkeypatch.setattr(pc, "_SEEN", {"TAIEX": [("2026-12-21", 210.0), ("2026-12-22", 205.0), ("2026-12-23", 190.0), ("2026-12-24", 220.0)]})
    monkeypatch.setattr(mr, "load_history_state", lambda: [{"date": "2026-12-22", "critical_news": ["眾院通過晶片管制"], "calls": [call]}])
    monkeypatch.setattr(mr, "NEWS_MEMORY_DIR", tmp_path)
    monkeypatch.setattr(mr, "EVENT_TIMELINE_FILE", tmp_path / "none.json")
    soon = [{"date": dt.date(2026, 12, 31), "title": "Fed 會議紀要"}, {"date": dt.date(2027, 1, 8), "title": "美國非農"},
            {"date": dt.date(2027, 1, 14), "title": "台積電法說"}]
    prompt = mr._build_week_review_prompt(dt.datetime(2026, 12, 27, 6, tzinfo=mr.TPE), soon)
    fenced, rules = prompt.split("</UNTRUSTED_SOURCE_DATA>")
    assert "12/22說「加權守得住」→ 12/23" in fenced and "看錯了" in fenced and "### 我們這週說了什麼" in rules
    assert fenced.index("Fed 會議紀要") < fenced.index("■ 再下一週") < fenced.index("美國非農") and "台積電法說" not in fenced


def test_sunday_prices_are_kept_for_the_writer(monkeypatch):
    monkeypatch.setattr(pc, "_SEEN", {"舊": []})
    monkeypatch.setattr(pc, "fetch", lambda yf: {"GSPC": [("2025-12-31", 100.0), ("2026-12-18", 110.0), ("2026-12-24", 121.0)]})
    page = pc.sunday(None, lambda *a, **k: 1 / 0, [], SUNDAY)
    assert "+10.0%" in _text(page) and set(pc._SEEN) == {"GSPC"}
