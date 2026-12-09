"""12-09 實信:Yahoo ^TWII 少了 12/08 的 K 棒,昨收沿用 12/07 的 38,886.28;
證交所 38,976.81 只差 0.23%,沒過 0.3% 門檻就沒有覆寫。"""
import datetime as dt
import inspect

import pandas as pd

import morning_report as mr
import taiex_close as tc
import tw_holidays

WED = dt.date(2026, 12, 9)


def _bar(y, m, d):
    return pd.Timestamp(dt.datetime(y, m, d), tz="Asia/Taipei")


def test_a_missing_day_is_overwritten_even_when_the_move_is_small(monkeypatch):
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset())
    assert tc.yahoo_bar_is_stale(_bar(2026, 12, 7), WED)
    assert tc.use_twse(38886.28, 38976.81, _bar(2026, 12, 7), WED)


def test_a_current_bar_with_a_tiny_difference_is_left_alone(monkeypatch):
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset())
    assert not tc.yahoo_bar_is_stale(_bar(2026, 12, 8), WED)
    assert not tc.use_twse(38975.0, 38976.81, _bar(2026, 12, 8), WED)


def test_a_large_gap_still_overrides_on_a_current_bar(monkeypatch):
    """既有行為:Yahoo 偶發錯值(差 >0.3%)照舊以證交所為準。"""
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset())
    assert tc.use_twse(40020.0, 41368.0, _bar(2026, 12, 8), WED)


def test_weekends_and_holidays_are_not_mistaken_for_a_missing_day(monkeypatch):
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset())
    mon = dt.date(2026, 12, 7)
    assert not tc.yahoo_bar_is_stale(_bar(2026, 12, 4), mon)      # 週五的 K 棒在週一早上是最新的
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset({"2026-12-08"}))
    assert not tc.yahoo_bar_is_stale(_bar(2026, 12, 7), WED)      # 12/08 休市就不算少一天


def test_missing_inputs_never_override():
    assert not tc.use_twse(None, 38976.81, _bar(2026, 12, 7), WED)
    assert not tc.use_twse(38886.28, None, _bar(2026, 12, 7), WED)
    assert not tc.yahoo_bar_is_stale(None, WED)
    assert not tc.yahoo_bar_is_stale(_bar(2026, 12, 7), None)        # 沒有目標交易日 → 退回只比差距
    assert not tc.use_twse(38886.28, 38976.81, _bar(2026, 12, 7), None)


def test_dongqiudi_draw_and_result_listing_pages_are_not_tennis_news():
    """12-05~12-08 實信:懂球帝的賽程賽果/籤表頁(含 2025 年、9 月的賽事)天天混進網球消息。"""
    from sports_quality import news_allowed
    for title in ("2025年WTA大阪站賽程賽果_籤表_費南迪斯奪冠 - 懂球帝",
                  "2026年ATP成都站賽程賽果_籤表_弗基納奪冠 - 懂球帝",
                  "辛格vs布齊格賽果比分_ATP挑戰賽暖武里站3 男單全場賽況與籤表 - 懂球帝"):
        assert not news_allowed({"title": title}), title
    assert news_allowed({"title": "2026年ATP新生代總決賽回歸意大利，八強名單出爐_網球新聞 - 懂球帝"})
    assert news_allowed({"title": "網球／詹家姊妹直落二取勝 闖進WTA台灣賽4強 - 三立新聞"})


def test_the_prediction_phase_uses_the_date_aware_rule():
    src = inspect.getsource(mr._phase_taifex_and_chips)
    assert "_taiex_close.use_twse(" in src and "> 0.003" not in src
