# -*- coding: utf-8 -*-
"""00662 加入昨收溢價、並行測試補連假並加入加權、五檔照實寫會輸(2026-12-27 使用者核可)。"""
import datetime as dt

import pandas as pd
import pytest

import fair_00662 as f6
import forecast_review as fr
import forecast_shadow as fs
import morning_report as mr
import top5_readout as t5

D = dt.date


def test_a_rich_close_lowers_the_estimate_and_a_cheap_one_raises_it():
    """12/18 昨收偏貴 0.6%:寄出 +4.45%,新算法約 +3.5%,實際開 +2.71%。"""
    rich, text = f6.implied(0.045, 0.0, 0.6, D(2026, 12, 17), D(2026, 12, 18))
    cheap, _ = f6.implied(0.016, 0.0, -1.2, D(2026, 12, 18), D(2026, 12, 21))
    assert round(rich * 100, 2) == 3.51 and "昨收溢價" in text and round(cheap * 100, 2) == 2.41


def test_a_us_holiday_adds_no_news():
    """2026-11-27(美股感恩節):舊算法把 11/25 的漲跌再算一次。"""
    assert f6.us_sessions(D(2026, 11, 26), D(2026, 11, 27)) == []
    assert f6.implied(-0.0065, 0.001, 0.8, D(2026, 11, 26), D(2026, 11, 27))[0] == 0.001


@pytest.mark.parametrize("premium", [None, 6.5, -20.0, float("nan")])
def test_a_missing_or_absurd_premium_falls_back_to_the_old_formula(premium):
    assert f6.implied(0.01, 0.0, premium, D(2026, 12, 23), D(2026, 12, 24)) is None


class _Hist:
    def __init__(self, frame):
        self.frame = frame

    def history(self, **_):
        return self.frame


def _yahoo(monkeypatch, last_ratio=1.0):
    days = pd.bdate_range("2026-08-03", "2026-12-23")
    qqq = [600.0 + (i % 7) * 6 for i in range(len(days))]
    etf = [q / 25.0 for q in [qqq[0], *qqq[:-1]]]
    etf[-1] = round(etf[-1] * last_ratio, 4)      # 歷史最後一筆就是官方昨收
    frames = {"QQQ": qqq, "00662.TW": etf, "TWD=X": [32.0] * len(days)}
    monkeypatch.setattr(mr.yf, "Ticker", lambda s: _Hist(pd.DataFrame({"Close": frames[s]}, index=days)))
    return qqq[-1], qqq[-2], round(qqq[-2] / 25.0 * last_ratio, 4)


@pytest.mark.parametrize("ratio, word", [(1.02, "貴"), (0.98, "便宜"), (1.0, "公允價")])
def test_the_mail_uses_the_new_formula_and_keeps_the_old_one_for_comparison(monkeypatch, ratio, word):
    close, prev, last = _yahoo(monkeypatch, ratio)
    out = mr.calc_00662_fair_value(close, prev, 32.0, last, usdtwd_prev=32.0, since_trade=D(2026, 12, 23), target_day=D(2026, 12, 24))
    want = last * (1 + 0.89 * (close / prev - 1) - 0.82 * out["premium_pct"] / 100)
    assert out["model_version"] == 3 and out["fair_price"] == pytest.approx(want, abs=0.011) and out["fair_price_v2"]
    assert word in f6.reason(out)
    assert word in fr.render([], [("00662", last, out["fair_price"], "")], "2026-12-24", etf_note=f6.reason(out))


def test_a_us_holiday_mail_does_not_claim_a_premium_adjustment(monkeypatch):
    """外審 PR #128:休市日只算匯率,小字卻寫「昨收比合理價貴,所以少算一點」。"""
    close, prev, last = _yahoo(monkeypatch, 1.02)
    out = mr.calc_00662_fair_value(close, prev, 32.0, last, usdtwd_prev=32.0, since_trade=D(2026, 11, 26), target_day=D(2026, 11, 27))
    assert out["model_version"] == 3 and out["fair_price"] == round(last, 2) and out["premium_pct"] is None
    assert f6.reason(out) == "美股休市，只算匯率"


def _closes(values, start="2026-09-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)))


def test_broken_price_history_is_not_used_for_the_premium():
    """外審 PR #128:卡價或對不上官方收盤的歷史,溢價不能拿來估。"""
    good = _closes([20 + (i % 5) * 0.1 for i in range(60)])
    last = good.index[-1].date()
    assert f6.healthy(good, float(good.iloc[-1]), last) and f6.healthy(good, 99.0, None)
    assert not f6.healthy(good, float(good.iloc[-1]) * 1.03, last), "同一天的收盤和官方差 3%"
    assert not f6.healthy(_closes([20.0 if i > 45 else 20 + (i % 5) * 0.1 for i in range(60)]), 20.0, None), "最後 14 天卡在同一價"
    assert not f6.healthy(_closes([20.0, 20.1, 20.2]), 20.2, None)


def test_a_frozen_history_falls_back_to_the_old_formula(monkeypatch):
    close, prev, last = _yahoo(monkeypatch, 1.02)
    real = mr._splits.history
    monkeypatch.setattr(mr._splits, "history", lambda *a, **k: real(*a, **k).assign(Close=last))
    out = mr.calc_00662_fair_value(close, prev, 32.0, last, usdtwd_prev=32.0, since_trade=D(2026, 12, 23), target_day=D(2026, 12, 24))
    assert out["model_version"] == 2 and out["premium_pct"] is None and out["fair_price"] == out["fair_price_v2"]


def test_the_old_formula_is_labelled_as_such(monkeypatch):
    close, prev, last = _yahoo(monkeypatch, 1.5)
    out = mr.calc_00662_fair_value(close, prev, 32.0, last, usdtwd_prev=32.0, since_trade=D(2026, 12, 23), target_day=D(2026, 12, 24))
    assert out["model_version"] == 2 and out["fair_price"] == out["fair_price_v2"] and f6.reason(out) == "公允價"


# ---- 並行測試 ----
def _quote(close, prev, day):
    return {"close": close, "prev_close": prev, "date": day}


def test_adr_is_split_into_the_same_night_and_the_days_after():
    assert fs.adr_legs(_quote(102.0, 100.0, "2026-12-23"), [], D(2026, 12, 23), D(2026, 12, 24)) == (pytest.approx(2.0), 0.0)
    # 2027 春節:台股 2/1 封關、2/11 開盤;夜盤只跟 2/1 那一晚同步
    rows = [("2027-01-29", 100.0), ("2027-02-01", 101.0), ("2027-02-10", 111.1)]
    same, after = fs.adr_legs(_quote(111.1, 110.0, "2027-02-10"), rows, D(2027, 2, 1), D(2027, 2, 11))
    assert (round(same, 6), round(after, 6)) == (1.0, 10.0)
    # 台股上次收盤那天美股休市:夜盤那一晚沒有 ADR,全部算在後面
    same, after = fs.adr_legs(_quote(103.0, 102.0, "2026-11-30"), [("2026-11-25", 100.0), ("2026-11-27", 102.0)], D(2026, 11, 26), D(2026, 12, 1))
    assert (same, round(after, 6)) == (0.0, 3.0)
    assert fs.adr_legs(None, None, D(2026, 11, 26), D(2026, 11, 27)) == (0.0, 0.0), "美股休市:沒有新消息"


@pytest.mark.parametrize("quote, rows", [
    (_quote(111.1, 110.0, "2027-02-09"), [("2027-01-29", 100.0), ("2027-02-01", 101.0)]),              # 行情慢一天
    (_quote(111.1, 110.0, "2027-02-10"), [("2027-02-01", 101.0)]),                                     # 缺基準日
    (_quote(111.1, 110.0, "2027-02-10"), [("2027-01-29", 100.0)]),                                     # 缺同一晚
    ({**_quote(111.1, 110.0, "2027-02-10"), "stale": True}, [("2027-01-29", 100.0), ("2027-02-01", 101.0)]), (None, None),
])
def test_a_gap_in_the_data_skips_the_day_instead_of_guessing(quote, rows):
    assert fs.adr_legs(quote, rows, D(2027, 2, 1), D(2027, 2, 11)) is None


def test_the_record_never_stops_the_mail():
    quotes = {"TSM": _quote(102.0, 100.0, "2026-12-23")}
    out = fs.record(quotes, {"2330": 2000.0, "0050": 90.0, "TAIEX": 38000.0}, {"night_pct": 1.0}, "2026-12-24")
    assert out["shadow_TAIEX"] == 38383.8 and out["shadow_version"] == 2 and out["shadow_adr"] == [2.0, 0.0]
    assert fs.record(quotes, {"2330": 2000.0}, {"night_pct": 1.0}, "壞日期") == {} == fs.record({}, {}, None, "2026-12-24")


def test_a_move_beyond_the_daily_limit_is_capped():
    assert fs.predict({"2330": 1000.0}, -15.0, (0.0, 0.0))["shadow_2330"] == 900.0


# ---- 五檔 ----
def test_the_watch_list_says_plainly_that_it_loses():
    text = t5.track({"day": {"mean": -0.44, "win": 36.8, "n": 106, "since": "2026-07-20", "until": "2027-01-05"}, "night": {"mean": 0.3},
                     "20": {"mean_all_pct": -1.1, "win_rate_all": 40, "n_all": 85, "mean_excess_pct": 9.9, "n": 12, "win_rate": 99},
                     "5": {"mean_all_pct": 0.2, "win_rate_all": 51, "n_all": 77}})
    assert "2026 年 7 月 20 日到 2027 年 1 月 5 日共 106 個交易日" in text and "平均輸大盤 0.44%，只有 37% 的日子贏" in text and "不是買進名單" in text
    assert text.index("持有 5 日平均贏大盤 0.20%（77 期") < text.index("持有 20 日平均輸大盤 1.10%（85 期")
    assert "9.9" not in text and "近 12 期" not in text and "不是買進名單" in t5.track({"5": {}})


def test_old_forecasts_are_not_deleted_after_a_few_months():
    assert mr._FORECAST_LEDGER_KEEP >= 5000
