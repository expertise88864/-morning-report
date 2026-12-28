"""下週以後的經濟數據日程與前值(2026-12-25 使用者同意新增)。"""
from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

import ahead
import econ_dates as ed
import morning_report as mr

TPE = ZoneInfo("Asia/Taipei")
NOW = dt.datetime(2026, 12, 28, 6, 0, tzinfo=TPE)
BEA = {"Gross Domestic Product": {"release_dates": ["2026-12-23T13:30:00+00:00", "2027-01-28T13:30:00+00:00"]},
       "Personal Income and Outlays": {"release_dates": ["2027-01-28T13:30:00+00:00"]}, "file_last_updated": "x"}


def _cell(date, notice, time="16:00"):
    return {"date": date, "time": time, "notice": notice}


def _tw_page(names=tuple(ed._TAIWAN_NAMES)):
    """形狀照 2026-12-25 的官方頁面:第一欄是 115 年 10 月,往後每欄一個月。"""
    cells = {"景氣指標－景氣對策信號": [[], [], [_cell("28", "(11511)")], [_cell("28", "(11512)")], []],
             "台灣採購經理人指數": [[], [], [], [_cell("4", "(11512)")], [_cell("3日以前", "(11601)")]],
             "消費者物價指數": [[_cell("7", "(11509)")], [], [], [_cell("8", "(11512)")], []],
             "海關進出口貿易初步統計": [[], [], [], [_cell("8", "(11512)"), _cell("12", "(115年第1次年修正)")], []],
             "外銷訂單統計": [[], [], [], [_cell("20", "(11512)")], []],
             "國民所得概估統計": [[], [], [], [_cell("29", "(115Q4)")], []]}
    items = [{"name": n, "timedatas": cells[n]} for n in names]
    items.append({"name": "進、出口物價指數", "timedatas": [[], [], [], [_cell("8", "(11512)")]]})
    return "<script>var x = {};var VueData = " + json.dumps({"list": items, "year": 115, "month": 10}, ensure_ascii=False) + ";new Vue({});</script>"


class _Reply:
    def __init__(self, body):
        self.body = body
        self.content = body.encode("utf-8") if isinstance(body, str) else b""
        self.text = body if isinstance(body, str) else ""

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def _get(url, **kwargs):
    if url == ed.BEA:
        return _Reply(BEA)
    if url == ed.TAIWAN:
        return _Reply(_tw_page())
    assert url == ed.FRED and "headers" not in kwargs and "api_key" not in kwargs["params"]
    want = (kwargs["params"]["id"], kwargs["params"]["transformation"])
    value = {("CPIAUCSL", "pch"): "0.3", ("CPIAUCNS", "pc1"): "3.1", ("PAYEMS", "chg"): "-50",
             ("UNRATE", "lin"): "4.6", ("JTSJOL", "lin"): "7620"}.get(want, "-0.2")
    return _Reply(f"observation_date,{want[0]}\n2026-10-01,9.9\n2026-11-01,{value}\n")


def test_three_weeks_of_releases_in_taipei_time_with_previous_values():
    rows = {r["code"]: r for r in ed.fetch(NOW, 21, _get) if not r["code"].startswith("TW_")}
    assert set(rows) == {"JOLTS", "ISM", "ISMS", "ADP", "JOBS", "CPI", "PPI", "RETAIL"}          # GDP、PCE 在三週以外
    assert (rows["CPI"]["date"], rows["CPI"]["time"], rows["CPI"]["note"]) == (dt.date(2027, 1, 13), "21:30", "前值 月增 0.3%、年增 3.1%")
    assert rows["JOBS"]["note"] == "前值 減少 5.0 萬人、失業率 4.6%" and rows["PPI"]["note"] == "前值 月減 0.2%"
    assert (rows["JOLTS"]["time"], rows["JOLTS"]["note"]) == ("23:00", "前值 762 萬個")
    later = {r["code"]: r for r in ed.fetch(dt.datetime(2027, 1, 20, 6, 0, tzinfo=TPE), 21, _get)}
    assert later["GDP"]["date"] == dt.date(2027, 1, 28) and later["PCE"]["time"] == "21:30"


def test_summer_time_and_releases_that_already_happened():
    rows = [r for r in ed.fetch(dt.datetime(2027, 6, 10, 6, 0, tzinfo=TPE), 21, _get) if r["code"] == "CPI"]
    assert [(r["date"], r["time"], r["note"]) for r in rows] == [(dt.date(2027, 6, 10), "20:30", "前值 月增 0.3%、年增 3.1%")]
    assert not [r for r in ed.fetch(dt.datetime(2027, 6, 10, 21, 0, tzinfo=TPE), 21, _get) if r["code"] == "CPI"]


def test_a_blank_latest_value_is_not_replaced_by_an_older_one():
    """12-26 實測:FRED 的年增率序列有空白格;最近一期空白時不可拿更早一期當前值。"""
    def blank(url, **kwargs):
        return _Reply("observation_date,X\n2026-10-01,3.1\n2026-11-01,\n") if url == ed.FRED else _get(url, **kwargs)
    rows = ed.fetch(NOW, 21, blank)
    assert {"CPI", "JOBS"} <= {r["code"] for r in rows} and not any("前值" in r["note"] for r in rows)


def test_the_second_release_of_the_same_figure_has_no_previous_value_yet():
    rows = [r for r in ed.fetch(dt.datetime(2027, 3, 9, 6, 0, tzinfo=TPE), 21, _get) if r["code"] == "JOLTS"]
    assert [bool(r["note"]) for r in rows] == [True, False]


def test_failures_keep_the_dates_and_print_only_the_error_type(capsys):
    def broken(url, **kwargs):
        raise OSError(f"{url}?detail=SECRET")
    rows = ed.fetch(NOW, 21, broken)
    assert {r["code"] for r in rows} == {"JOLTS", "ISM", "ISMS", "ADP", "JOBS", "CPI", "PPI", "RETAIL"} and not any(r["note"] for r in rows)
    printed = capsys.readouterr()
    assert "SECRET" not in printed.out + printed.err and "OSError" in printed.out
    for bad in ([], {"Gross Domestic Product": "x"}, {"Gross Domestic Product": {"release_dates": None}}):
        assert ed.fetch(NOW, 21, lambda url, bad=bad, **k: _Reply(bad))


def test_the_yearly_table_is_plausible_and_warns_before_it_runs_out(capsys):
    for code, days in ed.TABLE.items():
        assert len(days) == (8 if code == "ECB" else 12) and list(days) == sorted(set(days)) and all(d.weekday() < 5 for d in days), code
    assert all(d.weekday() == 4 for d in ed.TABLE["JOBS"])
    ed.fetch(NOW, 21, _get)
    assert "expiring" not in capsys.readouterr().out
    ed.fetch(dt.datetime(2027, 12, 1, 6, 0, tzinfo=TPE), 21, _get)
    assert "expiring" in capsys.readouterr().out


def test_this_weeks_calendar_wins_and_other_countries_do_not_hide_us_data():
    rows = ed.fetch(NOW, 21, _get)
    week = [{"date": dt.date(2027, 1, 8), "title": "[USD] Non-Farm Employment Change", "note": "預期 5K"},
            {"date": dt.date(2027, 1, 13), "title": "[CNY] CPI y/y", "note": ""}]
    assert {r["code"] for r in ed.missing(rows, week)} == {"JOLTS", "ISM", "ISMS", "ADP", "CPI", "PPI", "RETAIL", "TW_SIGNAL", "TW_PMI", "TW_CPI", "TW_TRADE"}
    page = mr._render_days_ahead({"EVENT_CALENDAR": week, "ECON_DATES": rows}, [], "2026-12-28")
    assert "美國消費者物價指數（CPI）" in page and "前值 月增 0.3%、年增 3.1%" in page and "美國非農就業與失業率" not in page
    assert "非農就業人數變動" in page


def test_too_many_rows_drop_the_far_minor_ones_first():
    day = dt.date(2027, 1, 4)
    events = [{"date": day + dt.timedelta(days=i), "title": f"小事{i}", "impact": "medium"} for i in range(ahead.MAX_ROWS + 2)]
    events.append({"date": day + dt.timedelta(days=21), "title": "大事", "impact": "high"})
    titles = [r["title"] for r in ahead.rows(day, events, [], {}, lambda d: False, [])]
    assert len(titles) == ahead.MAX_ROWS and "小事0" in titles and f"小事{ahead.MAX_ROWS + 1}" not in titles and "大事" in titles


def test_taiwan_releases_come_from_the_official_calendar():
    rows = [r for r in ed.fetch(NOW, 32, _get) if r["code"].startswith("TW_")]
    assert sorted((str(r["date"]), r["code"], r["time"], r["note"]) for r in rows) == [
        ("2026-12-28", "TW_SIGNAL", "16:00", "11 月數據"), ("2027-01-04", "TW_PMI", "16:00", "12 月數據"),
        ("2027-01-08", "TW_CPI", "16:00", "12 月數據"), ("2027-01-08", "TW_TRADE", "16:00", "12 月數據"),
        ("2027-01-20", "TW_ORDERS", "16:00", "12 月數據"), ("2027-01-28", "TW_SIGNAL", "16:00", "12 月數據"),
        ("2027-01-29", "TW_GDP", "16:00", "第四季數據")]                    # 年修正、已公布的、其他項目都不列
    late = [r for r in ed.fetch(dt.datetime(2027, 1, 29, 18, 0, tzinfo=TPE), 21, _get) if r["code"].startswith("TW_")]
    assert [(r["code"], str(r["date"]), r["note"]) for r in late] == [("TW_PMI", "2027-02-03", "1 月數據，最晚這天公布")]
    page = mr._render_days_ahead({"ECON_DATES": rows}, [], "2026-12-28")
    for words in ("台灣景氣燈號", "台灣採購經理人指數（PMI）", "台灣消費者物價指數（CPI）", "台灣進出口統計"):
        assert words in page, words
    assert "（（" not in page and "））" not in page


def test_a_changed_taiwan_page_keeps_the_us_rows_and_leaves_a_warning(capsys):
    def serve(page):
        return lambda url, **k: _Reply(page) if url == ed.TAIWAN else _get(url, **k)
    broken = ("<html>maintenance</html>", "var VueData = {oops", 'var VueData = {"list": [], "month": 1}', "var VueData = {\"list\": [{\"name\": \"消費者物價指數\", \"timedatas\": [[{\"date\": \"31\", \"time\": \"16:00\", \"notice\": \"(11512)\"}]]}], \"year\": 116, \"month\": 2}")
    for page in broken:
        codes = {r["code"] for r in ed.fetch(NOW, 21, serve(page))}
        assert codes == {"JOLTS", "ISM", "ISMS", "ADP", "JOBS", "CPI", "PPI", "RETAIL"}
        assert "econ_dates_taiwan_failed" in capsys.readouterr().out, page
    ed.fetch(NOW, 21, serve(_tw_page(("消費者物價指數",))))
    assert "econ_dates_taiwan_missing" in capsys.readouterr().out
