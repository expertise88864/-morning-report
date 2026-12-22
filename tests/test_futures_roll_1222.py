"""2026-12-22 實信:那指期寫 +3.13%,同一天 QQQ 只有 +0.01% —— 換月價差被算成漲跌。"""
import datetime as dtm

import pandas as pd
import pytest

import futures_roll as fr
import market_fresh as mf
import morning_report as mr

NY = "America/New_York"
NOW = dtm.datetime(2026, 12, 21, 22, 5, tzinfo=dtm.timezone.utc)
FRI, MON = "2026-12-18", "2026-12-21"


def _bars(rows):
    return pd.DataFrame({"Close": [c for _, c in rows]},
                        index=pd.DatetimeIndex([pd.Timestamp(t, tz=NY) for t, _ in rows]))


# 期貨 15 分線取自 Yahoo 實際資料(12/18、12/21);ETF 以同日 +0.03% 表示。
FUT = _bars([(f"{FRI} 15:45", 28130.0), (f"{FRI} 16:45", 28118.25), ("2026-12-20 18:00", 28172.75),
             (f"{MON} 15:45", 28184.75), (f"{MON} 16:45", 28171.0)])
ETF = _bars([(f"{FRI} 15:45", 600.0), (f"{MON} 15:45", 600.18)])


def _ticker(future, etf, calls=None):
    class _T:
        def __init__(self, symbol):
            self.symbol = symbol

        def history(self, **kw):
            if calls is not None:
                calls.append((self.symbol, kw))
            frame = etf if self.symbol in ("QQQ", "SPY") else future
            if isinstance(frame, Exception):
                raise frame
            return frame
    return _T


def _row(pct, close=28165.0):
    return {"close": close, "prev_close": 27370.7, "change_pct": pct, "pct_rank_252d": 95.0}


def test_the_roll_day_number_is_replaced_by_the_same_contract_change():
    out = fr.check({"NQ": _row(2.90)}, _ticker(FUT, ETF), NOW)["NQ"]
    assert out["change_pct"] == pytest.approx(0.19, abs=0.01)
    assert out["close"] == 28171.0
    assert out["prev_close"] == pytest.approx(28118.25, abs=0.01)
    assert out["pct_rank_252d"] == 95.0


def test_a_normal_day_is_left_exactly_as_it_was():
    row = _row(0.21)
    assert fr.check({"NQ": dict(row)}, _ticker(FUT, ETF), NOW)["NQ"] == row


def test_both_series_wrong_means_no_number():
    """12/14 是 15 分線換合約:現貨時段也對不上 ETF,就不能拿它來更正。"""
    jumped = _bars([(f"{FRI} 15:45", 27800.0), (f"{FRI} 16:45", 27790.0),
                    (f"{MON} 15:45", 28184.75), (f"{MON} 16:45", 28171.0)])
    assert "error" in fr.check({"NQ": _row(2.90)}, _ticker(jumped, ETF), NOW)["NQ"]


def test_a_real_move_after_the_close_is_kept():
    """收盤後一小時真的跌 2%:日線與 ETF 差很多,但那是真的,不可以抹掉。"""
    fell = _bars([(f"{FRI} 15:45", 28130.0), (f"{FRI} 16:45", 28118.25),
                  (f"{MON} 15:45", 28184.75), (f"{MON} 16:45", 27600.0)])
    out = fr.check({"NQ": _row(-1.84, 27600.0)}, _ticker(fell, ETF), NOW)["NQ"]
    assert out["change_pct"] == pytest.approx(-1.84, abs=0.01)


def test_no_intraday_data_drops_only_inside_the_roll_window():
    broken = _ticker(RuntimeError("x"), ETF)
    assert "error" in fr.check({"NQ": _row(2.90)}, broken, NOW)["NQ"]
    november = dtm.datetime(2026, 11, 10, 22, 5, tzinfo=dtm.timezone.utc)
    assert fr.check({"NQ": _row(1.2)}, broken, november)["NQ"]["change_pct"] == 1.2


def test_us_holiday_short_session_is_not_compared_with_an_older_etf_day():
    holiday = _bars([("2026-11-25 15:45", 100.0), ("2026-11-26 12:45", 101.0)])
    etf = _bars([("2026-11-24 15:45", 50.0), ("2026-11-25 15:45", 50.0)])
    assert fr.intraday(holiday, etf) is None


def test_half_day_uses_the_last_bar_both_sides_have():
    fut = _bars([("2026-11-25 15:45", 100.0), ("2026-11-27 12:45", 102.0), ("2026-11-27 13:00", 103.0)])
    etf = _bars([("2026-11-25 15:45", 50.0), ("2026-11-27 12:45", 51.0)])
    etf_pct, cash, full, last = fr.intraday(fut, etf)
    assert (round(etf_pct, 2), round(cash, 2), round(full, 2), last) == (2.0, 2.0, 3.0, 103.0)


def test_error_rows_and_missing_rows_make_no_calls():
    calls = []
    macro = {"NQ": {"error": "資料不足"}}
    assert fr.check(macro, _ticker(FUT, ETF, calls), NOW) == {"NQ": {"error": "資料不足"}}
    assert calls == []


def test_a_broken_check_never_stops_the_report(monkeypatch):
    monkeypatch.setattr(fr, "check", lambda *_: 1 / 0)
    macro = {"NQ": _row(1.0)}
    assert mf.check_futures(macro, None) is macro


def test_a_dropped_future_is_missing_not_zero_in_the_stance():
    macro = {"NQ": {"error": "換月期間漲跌幅無法核對"}}
    out = mr._compute_stance_score({"MACRO": macro})
    assert out["components"]["nq"] == 0 and "nq" in out["missing"]


def test_the_prompt_no_longer_calls_it_an_after_hours_signal():
    import inspect

    import writing_rules
    text = inspect.getsource(mr._build_prompt) + inspect.getsource(writing_rules)
    assert "夜盤美股" not in text and "補美股盤後" not in text
