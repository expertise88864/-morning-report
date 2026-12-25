"""下週以後的經濟數據日程與前值(2026-12-25 使用者同意新增)。"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import ahead
import econ_dates as ed
import morning_report as mr

TPE = ZoneInfo("Asia/Taipei")
NOW = dt.datetime(2026, 12, 28, 6, 0, tzinfo=TPE)
BEA = {"Gross Domestic Product": {"release_dates": ["2026-12-23T13:30:00+00:00", "2027-01-28T13:30:00+00:00"]},
       "Personal Income and Outlays": {"release_dates": ["2027-01-28T13:30:00+00:00"]}, "file_last_updated": "x"}


class _Reply:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def _get(url, **kwargs):
    if url == ed.BEA:
        return _Reply(BEA)
    want = (kwargs["params"]["series_id"], kwargs["params"]["units"])
    return _Reply({"observations": [{"value": {("CPIAUCSL", "pch"): "0.3", ("CPIAUCSL", "pc1"): "3.1", ("PAYEMS", "chg"): "-50",
                                               ("UNRATE", "lin"): "4.6", ("JTSJOL", "lin"): "7620"}.get(want, "-0.2")}]})


def test_three_weeks_of_releases_in_taipei_time_with_previous_values():
    rows = {r["code"]: r for r in ed.fetch(NOW, 21, _get, "k")}
    assert set(rows) == {"JOLTS", "JOBS", "CPI", "PPI", "RETAIL"}          # GDP、PCE 在三週以外
    assert (rows["CPI"]["date"], rows["CPI"]["time"], rows["CPI"]["note"]) == (dt.date(2027, 1, 13), "21:30", "前值 月增 0.3%、年增 3.1%")
    assert rows["JOBS"]["note"] == "前值 減少 5.0 萬人、失業率 4.6%" and rows["PPI"]["note"] == "前值 月減 0.2%"
    assert (rows["JOLTS"]["time"], rows["JOLTS"]["note"]) == ("23:00", "前值 762 萬個")
    later = {r["code"]: r for r in ed.fetch(dt.datetime(2027, 1, 20, 6, 0, tzinfo=TPE), 21, _get, "k")}
    assert later["GDP"]["date"] == dt.date(2027, 1, 28) and later["PCE"]["time"] == "21:30"


def test_summer_time_and_releases_that_already_happened():
    rows = [r for r in ed.fetch(dt.datetime(2027, 6, 10, 6, 0, tzinfo=TPE), 21, _get, "") if r["code"] == "CPI"]
    assert [(r["date"], r["time"], r["note"]) for r in rows] == [(dt.date(2027, 6, 10), "20:30", "")]
    assert not [r for r in ed.fetch(dt.datetime(2027, 6, 10, 21, 0, tzinfo=TPE), 21, _get, "") if r["code"] == "CPI"]


def test_the_second_release_of_the_same_figure_has_no_previous_value_yet():
    rows = [r for r in ed.fetch(dt.datetime(2027, 3, 9, 6, 0, tzinfo=TPE), 21, _get, "k") if r["code"] == "JOLTS"]
    assert [bool(r["note"]) for r in rows] == [True, False]


def test_failures_keep_the_dates_and_never_print_the_key(capsys):
    def broken(url, **kwargs):
        raise OSError(f"{url}?api_key=SECRET")
    rows = ed.fetch(NOW, 21, broken, "SECRET")
    assert {r["code"] for r in rows} == {"JOLTS", "JOBS", "CPI", "PPI", "RETAIL"} and not any(r["note"] for r in rows)
    printed = capsys.readouterr()
    assert "SECRET" not in printed.out + printed.err and "OSError" in printed.out
    for bad in ([], {"Gross Domestic Product": "x"}, {"Gross Domestic Product": {"release_dates": None}}):
        assert ed.fetch(NOW, 21, lambda url, bad=bad, **k: _Reply(bad), "")


def test_the_yearly_table_is_plausible_and_warns_before_it_runs_out(capsys):
    for code, days in ed.TABLE.items():
        assert len(days) == 12 and list(days) == sorted(set(days)) and all(d.weekday() < 5 for d in days), code
    assert all(d.weekday() == 4 for d in ed.TABLE["JOBS"])
    ed.fetch(NOW, 21, _get, "")
    assert "expiring" not in capsys.readouterr().out
    ed.fetch(dt.datetime(2027, 12, 1, 6, 0, tzinfo=TPE), 21, _get, "")
    assert "expiring" in capsys.readouterr().out


def test_this_weeks_calendar_wins_and_other_countries_do_not_hide_us_data():
    rows = ed.fetch(NOW, 21, _get, "k")
    week = [{"date": dt.date(2027, 1, 8), "title": "[USD] Non-Farm Employment Change", "note": "預期 5K"},
            {"date": dt.date(2027, 1, 13), "title": "[CNY] CPI y/y", "note": ""}]
    assert {r["code"] for r in ed.missing(rows, week)} == {"JOLTS", "CPI", "PPI", "RETAIL"}
    page = mr._render_days_ahead({"EVENT_CALENDAR": week, "ECON_DATES": rows}, [], "2026-12-28")
    assert "美國消費者物價指數（CPI）" in page and "前值 月增 0.3%、年增 3.1%" in page and "美國非農就業與失業率" not in page
    assert "非農就業人數變動" in page


def test_too_many_rows_drop_the_far_minor_ones_first():
    day = dt.date(2027, 1, 4)
    events = [{"date": day + dt.timedelta(days=i), "title": f"小事{i}", "impact": "medium"} for i in range(16)]
    events.append({"date": day + dt.timedelta(days=16), "title": "大事", "impact": "high"})
    titles = [r["title"] for r in ahead.rows(day, events, [], {}, lambda d: False, [])]
    assert len(titles) == ahead.MAX_ROWS and "小事0" in titles and "小事15" not in titles and "大事" in titles
