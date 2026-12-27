"""月營收總表、行事曆補洞(2026-12-27 使用者同意)。"""
import datetime as dt
import inspect
import re
from zoneinfo import ZoneInfo

import econ_dates
import fomc_calendar
import morning_report as mr
import official_numbers
import pytest
import revenue_table as rt
import us_earnings

DAY = dt.date(2027, 1, 11)
TPE = ZoneInfo("Asia/Taipei")


def _row(ym="11512", rev=110.0, last=100.0, ago=50.0, sector="半導體業", listed=True):
    return {"ym": ym, "rev": rev, "last": last, "ago": ago, "sector": sector, "listed": listed,
            "mom": (rev / last - 1) * 100, "yoy": (rev / ago - 1) * 100}


def _data(count=1100, **kw):
    data = {str(3000 + n): _row(sector=("半導體業", "金融保險業", "水泥工業", "其他")[n % 4], **kw) for n in range(count)}
    return data | {code: _row(**kw) for code, _ in rt.COMPANIES}


def _text(page):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


def test_the_table_adds_up_and_names_its_scope():
    card = rt.build(_data(), [], DAY)
    assert card["month"] == 12 and card["yoy"] == pytest.approx(120) and card["mom"] == pytest.approx(10)
    page = _text(rt.render(card))
    assert "12 月營收總表" in page and "年增 120.0%、月增 10.0%" in page and "不含上櫃" in page
    assert page.count("+120.0%") == len(rt.COMPANIES)
    assert "&lt;b&gt;" in rt.render({**card, "best": [("<b>", 1.0)]})
    assert "其他" not in page and "金融業營收受資產評價影響大，沒有列入" in page


def test_it_waits_until_the_month_is_complete():
    assert rt.build(_data(ym="11511"), [], DAY) == {}                      # 還是前一個月
    assert rt.build(_data(count=500), [], DAY) == {}                       # 還沒到齊
    assert rt.build(_data(listed=False), [], DAY) == {}                    # 只有上櫃
    assert rt.build({k: v for k, v in _data().items() if k != "2330"}, [], DAY) == {}
    assert rt.build(_data(), [], dt.date(2027, 1, 28)) == {}               # 太晚就不補


def test_it_appears_once_a_month_but_a_rerun_keeps_it():
    assert rt.build(_data(), [{"date": "2027-01-08", "revenue_table": "11512@2027-01-08"}], DAY) == {}
    assert rt.build(_data(), [{"date": "2027-01-11", "revenue_table": "11512@2027-01-11"}], DAY)
    assert rt.build(_data(), [{"date": "2026-12-14", "revenue_table": "11511@2026-12-14"}, "壞資料"], DAY)


def test_a_table_first_shown_on_saturday_is_not_repeated_after_monday_overwrites_the_row():
    """週六與週一的紀錄指向同一個目標交易日,週一會覆蓋週六(外審 PR #131)。"""
    saturday, monday, tuesday = (dt.date(2027, 1, d) for d in (9, 11, 12))
    card = rt.build(_data(), [], saturday)
    first = {"date": str(saturday), "revenue_table": rt.marker(card, [], str(saturday))}
    assert first["revenue_table"] == "11512@2027-01-09" and rt.build(_data(), [first], monday) == {}
    second = {"date": str(monday), "revenue_table": rt.marker({}, [first], str(monday))}
    assert rt.build(_data(), [second], monday) == {} == rt.build(_data(), [second], tuesday)
    assert rt.marker(None, [], "2027-01-11") is None


def test_the_sentence_follows_the_direction():
    def say(month, yoy, mom):
        return rt._reading({"month": month, "yoy": yoy, "mom": mom})
    assert "和 11 月幾乎持平" in say(12, 46, 0.2) and "少了 4.0%" in say(12, 46, -4) and "動能還在往上" in say(12, 5, 6)
    assert "衰退" in say(12, -3, 2) and "要等 2 月" in say(1, 80, 30) and "合併起來看" in say(2, -20, -30) and "要等" not in say(2, -20, -30)
    assert "年減 3.0%" in _text(rt.render({**rt.build(_data(), [], DAY), "yoy": -3.0}))


def test_it_sits_under_the_taiwan_heading_or_at_the_end():
    card = rt.build(_data(), [], DAY)
    page = rt.place('<h2>科技</h2>甲<h2 style="x">台灣</h2>乙', card)
    assert page.index("台灣</h2>") < page.index("營收總表") < page.index("乙")
    raw = rt.place("<h2>十、台灣本地動態（必寫，不可略）</h2>乙<h2>台灣大選</h2>丙", card)
    assert raw.index("營收總表") < raw.index("乙")
    assert rt.place("<h2>台灣大選</h2>丙", card).index("丙") < rt.place("<h2>台灣大選</h2>丙", card).index("營收總表")
    assert rt.place("<h2>科技</h2>甲", card).startswith("<h2>科技</h2>甲") and rt.place("甲", {}) == "甲"


def test_the_prompt_rule_only_exists_on_the_day_of_the_table():
    assert rt.rule({}) == "" == rt.rule(None)
    assert "12 月營收總表" in rt.rule(rt.build(_data(), [], DAY))
    source = inspect.getsource(mr)
    assert '_revenue.rule(quotes.get("REVENUE_TABLE"))' in source and '"revenue_table": _revenue.marker(quotes.get("REVENUE_TABLE"), quotes.get("HISTORY")' in source


def test_companies_are_fixed_and_not_read_from_holdings():
    assert "PORTFOLIO" not in inspect.getsource(rt).upper()


def test_official_rows_carry_what_the_table_needs(monkeypatch):
    row = {"資料年月": "11512", "公司代號": "2330", "公司名稱": "台積電", "產業別": "半導體業", "營業收入-當月營收": "600000000",
           "營業收入-上月營收": "500000000", "營業收入-去年當月營收": "300000000", "營業收入-上月比較增減(%)": "20",
           "營業收入-去年同月增減(%)": "100"}

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return [row]
    monkeypatch.setattr(official_numbers, "SOURCES", (("revenue", official_numbers._TWSE + "t187ap05_L"),))
    assert rt.load(lambda *a, **k: Reply(), [], DAY) == {}
    data = official_numbers._DATA["2330"]
    assert (data["ym"], data["last"], data["ago"], data["sector"], data["listed"]) == ("11512", 5000.0, 3000.0, "半導體業", True)
    official_numbers.reset()


def test_ecb_days_use_frankfurt_time_and_do_not_repeat_the_weekly_calendar():
    times = {when.date(): when for code, when in econ_dates._table() if code == "ECB"}
    assert times[dt.date(2027, 2, 4)].strftime("%H:%M") == "21:15" and times[dt.date(2027, 6, 10)].strftime("%H:%M") == "20:15"
    rows = [{"code": "ECB", "date": dt.date(2027, 2, 4)}]
    assert econ_dates.missing(rows, [{"date": "2027-02-04", "title": "[EUR] Main Refinancing Rate"}]) == []
    assert econ_dates.missing(rows, [{"date": "2027-02-04", "title": "[USD] Unemployment Claims"}]) == rows


def test_projection_meetings_are_marked():
    notes = {e["date"]: e["note"] for e in fomc_calendar.events(fomc_calendar.MEETINGS_2027, dt.date(2027, 1, 1), dt.date(2027, 4, 1))
             if "決策" in e["title"]}
    assert "點陣圖" not in notes[dt.date(2027, 1, 28)] and "點陣圖" in notes[dt.date(2027, 3, 18)]


def test_later_earnings_start_after_the_first_week(monkeypatch):
    seen = {}

    def events(yf, start, end, tz):
        seen.update(start=start, end=end)
        return [{"date": start, "title": "AMZN 財報", "note": "美東 1/28（四）盤後公布", "impact": "high"}]
    monkeypatch.setattr(us_earnings, "events", events)
    rows = us_earnings.later(None, DAY, 21, TPE)
    assert seen == {"start": DAY + dt.timedelta(days=8), "end": DAY + dt.timedelta(days=21)}
    assert rows[0]["note"] == "日期以公司公告為準" and "AMZN" in us_earnings.TICKERS
    assert econ_dates.missing(rows, []) == rows
