"""2026-12-28 實信:「12 月 28 日夜盤」其實 12/25 清晨就收了,卻寫成反映了 12/27 的消息。"""
import datetime as dt

import pytest

import call_ledger
import extra_news
import night_clock
import reaction_table
import session_wording
import tw_holidays


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset({"2026-12-25", "2027-01-01"}))


def _quotes(night="2026/12/28", last="2026-12-24", today="2026-12-28", us="2026-12-24", target="2026-12-28"):
    return {"NIGHT_TXF": {"date": night, "night_close": 37988.0, "night_pct": -0.78}, "LAST_TRADING_SESSION": last,
            "REPORT_DAY": today, "TARGET_SESSION": target, "QQQ": {"date": us}}


@pytest.mark.parametrize("night", ["2026/12/28", "2026/12/25"])       # 期交所記下一個交易日,鉅亨記清晨收盤那天
def test_span_after_a_holiday(night):
    span = night_clock.span(_quotes(night))
    assert (span["start"], span["end"], span["old"]) == (dt.date(2026, 12, 24), dt.date(2026, 12, 25), True)
    assert night_clock.label(_quotes(night)) == "，12/25 清晨收盤"


def test_ordinary_morning_has_no_label_and_no_warning():
    quotes = _quotes("2026/12/24", "2026-12-23", "2026-12-24", "2026-12-23", "2026-12-24")
    assert night_clock.label(quotes) == ""
    assert night_clock.prompt_note(quotes) == "  交易時間: 12/23 15:00～12/24 05:00(台北)\n"
    assert night_clock.rewrite("12/24 夜盤跌 0.8%，昨晚夜盤", quotes) == "12/24 夜盤跌 0.8%，昨晚夜盤"


def test_every_monday_says_the_night_ended_on_saturday():
    quotes = _quotes("2026/12/21", "2026-12-18", "2026-12-21", "2026-12-18", "2026-12-21")
    assert night_clock.label(quotes) == "，12/19 清晨收盤"
    note = night_clock.prompt_note(quotes)
    assert "不可寫「12/21 夜盤」" in note and "12/19 清晨以後才出現的消息" in note


def test_wrong_date_is_never_guessed():
    for quotes in (_quotes("2026/12/24"), _quotes(None), _quotes(last=None), {}, None):
        assert night_clock.span(quotes, "2026-12-28") == {}
        assert night_clock.prompt_note(quotes, "2026-12-28") == "" == night_clock.label(quotes, "2026-12-28")


def test_an_unknown_us_close_is_not_called_closed():
    """外審 PR #136:美股收盤日讀不到時,不可以說美股還沒交易過。"""
    for qqq in (None, {"date": "2026-12-24", "stale": True}, {"date": "2026-12-24", "error": "x"}):
        note = night_clock.prompt_note(_quotes("2026/12/28") | {"QQQ": qqq}, "2026-12-28")
        assert "台股還沒有交易過" in note and "台股與美股都" not in note and "不可寫美股有沒有反映" in note


def test_us_trading_during_a_taiwan_holiday_moves_the_last_price():
    quotes = _quotes("2027/01/04", "2026-12-31", "2027-01-04", "2027-01-05", "2027-01-04")
    assert "1/6 清晨以後" in night_clock.prompt_note(quotes)


@pytest.mark.parametrize("wrote, fixed", [
    ("已反映在 12 月 28 日夜盤台指期收跌 0.78%。", "已反映在 12/25 清晨收盤的夜盤台指期收跌 0.78%。"),
    ("台股端，12/28（一）夜盤收 37,988 點", "台股端，12/25 清晨收盤的夜盤收 37,988 點"),
    ("昨晚夜盤先跌", "12/25 清晨收盤的夜盤先跌"),
    ("12/2 夜盤與 2/12/28 夜盤", "12/2 夜盤與 2/12/28 夜盤"),
    ("美股上週五休市，跨市場訊號新鮮度未通過，今日只信台股本地訊號。", "美股上週五休市。"),
    ("美股 12 月 25 日休市，跨市場訊號新鮮度不足，判斷以台股本地訊號為主。", "美股 12 月 25 日休市，判斷以台股本地訊號為主。"),
    ("這是校正後的數字，且美股訊號新鮮度未通過，參考時要打折。", "這是校正後的數字，參考時要打折。"),
    ("超商主打新鮮度，營收成長。", "超商主打新鮮度，營收成長。"),
])
def test_rewrite_runs_in_the_shared_wording_pass(wrote, fixed):
    assert session_wording.rewrite(wrote, _quotes(), "2026-12-28") == fixed


def test_reaction_table_gives_five_day_sector_moves():
    snapshot = [{"industry": name, "pct_5d": value} for name, values in
                {"電子零組件業": (-12, -10.5, 1), "半導體業": (-5, -4.9, 2), "航運業": (1, 2, 3)}.items() for value in values]
    note = reaction_table.prompt_note({"TW_UNIVERSE_SNAPSHOT": snapshot})
    assert "電子零組件業 -10.5%(1/3 檔漲)" in note and "單日與五日都要同方向" in note
    assert reaction_table.prompt_note({}) == ""


def test_reaction_table_reads_what_the_price_table_really_returns():
    """上線前發現:反應表只認字典,正式的歷史行情是 [(日期, 收盤)],整張表會是空的。"""
    import pandas as pd

    import market_table

    class Yahoo:
        @staticmethod
        def download(symbols, **_):
            days = pd.bdate_range("2026-01-05", periods=120)
            return pd.concat({s: pd.DataFrame({"Close": [100 + i % 5 for i in range(120)]}, index=days) for s in symbols}, axis=1)
    note = reaction_table.prompt_note({"MARKET_HISTORY": market_table.fetch(Yahoo)})
    assert all(f"- {name}:" in note for name in reaction_table.NAMES.values())


def test_photo_credit_is_not_a_media_name():
    now = dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc)
    entry = {"title": "芬蘭確認擊落", "link": "https://www.rfi.fr/tw/x", "source": {"title": "REUTERS - Someone"}}
    assert extra_news._item("法廣中文", entry, now)["source_name"] == ""
    entry |= {"link": "https://news.google.com/rss/articles/x", "source": {"title": "中央社"}}
    assert extra_news._item("國際", entry, now)["source_name"] == "中央社"


def _with_closes(pred):
    import pandas as pd
    days = pd.bdate_range("2025-11-03", "2026-12-24")
    closes = [38040 * (1 + 0.02 * ((i * 7) % 11 - 5) / 5) for i in range(len(days))]
    closes[-1] = 38040.0
    return {**_quotes(), "MARKET_HISTORY": {"TAIEX": [(d.strftime("%Y-%m-%d"), v) for d, v in zip(days, closes)]},
            "TAIEX_PRED": {"pred_open": pred}}


def test_condition_already_crossed_by_our_own_opening_estimate_is_replaced():
    call = [("開盤先測 37,450 點，守穩才有反彈", "", "", "加權指數收盤跌破 37,450 點（1/4 收盤前）")]
    _, kept = call_ledger.settle(call, _with_closes(37440.0), "2026-12-28")
    assert kept[0]["lv"] < 37440
    _, kept = call_ledger.settle(call, _with_closes(38100.0), "2026-12-28")
    assert kept[0]["lv"] == 37450
