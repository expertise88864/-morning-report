# -*- coding: utf-8 -*-
"""「立場」改成「開盤氣氛＋今天波動」(2026-12-27 使用者同意,只改顯示)。"""
import datetime as dt
import math

import pandas as pd
import pytest

import open_mood as mood


def _bars(n=700, swing=lambda i: 1.0 + 0.4 * math.sin(i / 9)):
    days = [d.date() for d in pd.bdate_range("2024-03-01", periods=n)]
    return [(d, 100.0, 100.0 + swing(i) / 2, 100.0 - swing(i) / 2) for i, d in enumerate(days)]


def _vix(bars, value=lambda i: 16 + 3 * math.sin(i / 9)):
    return [(d - dt.timedelta(days=1), value(i)) for i, (d, *_) in enumerate(bars)]


def test_the_estimate_follows_the_recent_size_of_moves():
    calm = mood.estimate(_bars(), _vix(_bars()))
    busy = _bars(swing=lambda i: (1.0 + 0.4 * math.sin(i / 9)) * (2.5 if i > 660 else 1))
    wild = mood.estimate(busy, _vix(busy))
    assert calm["low"] <= calm["mid"] <= calm["high"] and wild["mid"] > 1.6 * calm["mid"] and wild["level"] == "偏大"


def test_broken_or_short_data_gives_no_number():
    bars = _bars()
    assert mood.estimate(bars[:200], _vix(bars)) == {} == mood.estimate(bars, [])
    assert mood.estimate(bars, _vix(bars)[:-30]) == {}, "VIX 停在六週前"
    assert mood.estimate(bars, _vix(bars)[-5:]) == {} == mood.estimate(bars, _vix(bars)[-1:]), "VIX 只有最近幾天"
    holes = [(d, float("nan"), h, low) if i % 7 == 0 else (d, o, h, low) for i, (d, o, h, low) in enumerate(bars)]
    assert mood.estimate(holes, _vix(bars))["mid"] > 0

    def boom(code):
        raise OSError(code)
    assert mood.fetch(boom, dt.date(2026, 12, 28)) == {}


def test_todays_unfinished_bar_is_not_used():
    bars = _bars()
    frame = pd.DataFrame([{"Open": o, "High": h, "Low": low, "Close": o} for _, o, h, low in bars], index=pd.DatetimeIndex([b[0] for b in bars], tz="Asia/Taipei"))
    vix = pd.DataFrame({"Close": [v for _, v in _vix(bars)]}, index=pd.DatetimeIndex([d for d, _ in _vix(bars)]))
    got = mood.fetch(lambda code: frame if code == "0050.TW" else vix, bars[-1][0])
    assert got["through"] == str(bars[-2][0])


@pytest.mark.parametrize("pct, words", [(-0.7, "開盤偏弱"), (0.1, "開盤接近平盤"), (0.5, "開盤偏強"), (-1.8, "開盤明顯偏弱"), (None, "開盤方向資料不足"), (float("nan"), "開盤方向資料不足")])
def test_the_opening_comes_from_the_forecast(pct, words):
    quotes = {"TAIEX_PRED": {"weighted_pct": pct}, "STANCE_PY": {"total": 6, "label": "偏多"}}
    assert mood.sentence(quotes, "2026-12-28").startswith(words) and mood.short(quotes) == words


def test_the_sentence_names_the_next_session_on_a_day_off():
    quotes = {"TAIEX_PRED": {"weighted_pct": -0.71}, "TARGET_SESSION": "2026-12-28", "RANGE_0050": {"mid": 2.05, "low": 1.24, "high": 3.88, "level": "偏大"}}
    assert mood.sentence(quotes, "2026-12-26") == ("週一開盤偏弱（估加權 -0.7%），當天波動偏大：0050 一天的高低差估 2.0%，十次約八次在 1.2%～3.9%。"
                                                   "開盤之後往哪走，歷史資料看不出來。")
    assert mood.sentence(quotes, "2026-12-28").startswith("開盤偏弱（估加權 -0.7%），今天波動偏大") and mood.short(quotes) == "開盤偏弱・波動偏大"
