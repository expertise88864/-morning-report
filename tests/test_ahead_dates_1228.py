"""行事曆的公告到期日與指數季度調整(2026-12-28 第三輪研究)。"""
import datetime as dt

import ahead


def _rows(day):
    return {r["title"]: r for r in ahead.rows(day, [], [], {}, lambda d: "", [])}


def test_the_rare_earth_suspension_end_date_is_listed_until_it_passes():
    """12/25 的信寫暫緩管制到 7/10,公告其實只到 1/10。"""
    assert _rows(dt.date(2026, 12, 28))["中國暫停稀土管制到期"]["date"] == dt.date(2027, 1, 10)
    assert "中國暫停稀土管制到期" not in _rows(dt.date(2027, 1, 11))


def test_index_rebalance_is_the_third_friday_of_the_quarter_month():
    for today, day in ((dt.date(2027, 3, 1), dt.date(2027, 3, 19)), (dt.date(2026, 12, 1), dt.date(2026, 12, 18)), (dt.date(2027, 10, 1), None)):
        row = _rows(today).get("臺灣50 等指數季度調整")
        assert (row and row["date"]) == day
