"""12-24 實信:Yahoo 幾乎所有代號都缺 12/22 日線,費半 +1.75% 寫成 -2.91%、ADR +0.80% 寫成 -2.29%。"""
import datetime as dt

import pandas as pd
import pytest

import bar_gaps
import market_fresh
import market_table as mt
import second_source as ss

NY = "America/New_York"


def _bars(rows, tz=NY):
    index = pd.DatetimeIndex([pd.Timestamp(day, tz=tz) for day, _ in rows])
    closes = [close for _, close in rows]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [100] * len(rows),
                         "Dividends": 0.0, "Stock Splits": 0.0}, index=index)


def _meta(price, pct, day, tz=NY):
    return {"regularMarketPrice": price, "regularMarketChangePercent": pct, "exchangeTimezoneName": tz,
            "regularMarketTime": int(pd.Timestamp(f"{day} 16:00", tz=tz).timestamp())}


SOX = [("2026-12-18", 10194.41), ("2026-12-21", 10125.62), ("2026-12-23", 9831.265)]


class _Ticker:
    def __init__(self, bars, meta):
        self._bars, self.history_metadata = bars, meta

    def history(self, **_):
        return self._bars


class _Yf:
    def __init__(self, bars, meta):
        self._ticker = _Ticker(bars, meta)

    def Ticker(self, _):
        return self._ticker


def test_the_missing_session_is_restored_and_the_direction_is_right():
    out = bar_gaps.fill(_bars(SOX), _meta(9831.265, 1.745, "2026-12-23"), "^SOX")
    assert [d.date().isoformat() for d in out.index] == ["2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"]
    close, prev = out["Close"].iloc[-1], out["Close"].iloc[-2]
    assert round((close / prev - 1) * 100, 2) == 1.74 and abs(prev - 9662.64) < 0.1
    assert pd.isna(out["Volume"].iloc[-2]) and out["Dividends"].iloc[-2] == 0


@pytest.mark.parametrize("rows, meta", [
    (SOX[:1] + [("2026-12-21", 10125.62)], _meta(10125.62, -0.67, "2026-12-21")),                 # 週末,不是缺漏
    ([("2026-12-24", 100.0), ("2026-12-28", 102.0)], _meta(102.0, 2.0, "2026-12-28")),            # 耶誕休市:前收相同
    (SOX, _meta(9831.265, 1.745, "2026-12-24")),                                                 # 漲跌幅屬於別天
    (SOX, _meta(9900.0, 1.745, "2026-12-23")),                                                   # 成交價不是這個收盤
    (SOX, {}), (SOX, None), (SOX, {"regularMarketPrice": 9831.265, "regularMarketChangePercent": "x"}),
])
def test_nothing_is_invented_without_proof(rows, meta):
    bars = _bars(rows)
    assert bar_gaps.fill(bars, meta).equals(bars)


def test_history_drops_empty_closes_and_survives_broken_metadata():
    bars = _bars(SOX)
    bars.iloc[0, bars.columns.get_loc("Close")] = float("nan")
    assert len(bar_gaps.history(_Yf(bars, object()), "^SOX", period="5d")) == 2


def test_fetch_quote_and_macro_use_the_restored_session(monkeypatch):
    import morning_report as mr
    monkeypatch.setattr(mr, "yf", _Yf(_bars(SOX), _meta(9831.265, 1.745, "2026-12-23")))
    quote = mr.fetch_quote("TSM")
    assert quote["date"] == "2026-12-23" and quote["change_pct"] == 1.74


def test_asian_close_newer_than_the_bars_uses_the_real_previous_close():
    bars = _bars([("2026-12-18", 60482.35), ("2026-12-21", 61438.76)], "Asia/Tokyo")
    ticker = _Ticker(bars, _meta(60196.63, -1.339, "2026-12-23", "Asia/Tokyo"))
    close, prev = market_fresh.latest_close("N225", ticker, bars, 61438.76, 60482.35)
    assert close == 60196.63 and round((close / prev - 1) * 100, 2) == -1.34


# ── 第二來源 ──────────────────────────────────────────
class _R:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _cnbc(sox="9,831.265", day="2026-12-23"):
    def row(symbol, last, prev):
        return {"symbol": symbol, "last": last, "previous_day_closing": prev, "last_time": f"{day}T16:10:00.000-0500",
                "ExtendedMktQuote": {"last": "1.00"}}
    return {"FormattedQuoteResult": {"FormattedQuote": [
        row(".SOX", sox, "9,662.635"), row("TSM", "349.85", "347.09"), row("QQQ", "677.26", "669.19"),
        row("SPY", "734.44", "728.70"), row(".VIX", "15.68", "17.35"), {"symbol": "BAD"}]}}


_MONTHS = {"20261201": [["115/12/21", "38,879.71", "1", "1", "39,520.69"], ["115/12/22", "39,224.14", "1", "1", "38,667.49"],
                        ["115/12/23", "38,658.49", "1", "1", "37,271.13"], ["115/12/24", "37,300.00", "1", "1", "37,400.00"]],
           "20261101": [["115/11/30", "39,904.07", "1", "1", "41,119.55"]], "20261001": []}


def _get(cnbc=None, fail=()):
    def get(url, params=None, **_):
        host = "cnbc" if "cnbc" in url else "twse"
        if host in fail:
            raise ConnectionError(host)
        return _R((cnbc or _cnbc()) if host == "cnbc" else {"data": _MONTHS[params["date"]]})
    return get


def _quotes():
    return {"QQQ": {"date": "2026-12-23", "close": 677.26, "prev_close": 677.99, "change_pct": -0.11},
            "SPY": {"date": "2026-12-23", "close": 734.44, "prev_close": 728.70, "change_pct": 0.79},
            "TSM": {"date": "2026-12-23", "close": 349.85, "prev_close": 358.04, "change_pct": -2.29},
            "MACRO": {"SOX": {"session": "2026-12-23", "close": 9831.265, "prev_close": 10125.62, "change_pct": -2.91},
                      "VIX": {"session": "2026-12-23", "close": 15.68, "prev_close": 17.0, "change_pct": -7.76}},
            "MARKET_HISTORY": {"TAIEX": [("2026-11-27", 39308.08), ("2026-12-21", 39520.69)]}}


def test_the_figures_in_the_1224_mail_are_corrected_before_forecasting():
    quotes = _quotes()
    ss.check(quotes, _get(), "2026-12-24")
    assert quotes["TSM"]["change_pct"] == 0.8 and quotes["MACRO"]["SOX"]["change_pct"] == 1.75
    assert quotes["MACRO"]["VIX"]["change_pct"] == -9.63 and quotes["QQQ"]["prev_close"] == 669.19
    assert quotes["SECOND_SOURCE"]["fixed"] == ["QQQ", "TSM", "SOX", "VIX"] and "SPY" in quotes["SECOND_SOURCE"]["agreed"]
    # 加權歷史換成證交所:12/22 補回,今天的不算
    assert quotes["MARKET_HISTORY"]["TAIEX"] == [
        ("2026-11-27", 39308.08), ("2026-11-30", 41119.55), ("2026-12-21", 39520.69), ("2026-12-22", 38667.49),
        ("2026-12-23", 37271.13)]


def test_a_different_close_is_reported_not_guessed():
    quotes = _quotes()
    ss.check(quotes, _get(_cnbc(sox="9,700.00")), "2026-12-24")
    assert quotes["MACRO"]["SOX"]["change_pct"] == -2.91 and quotes["SECOND_SOURCE"]["disagree"] == ["SOX"]
    assert "費半在兩個資料來源的收盤價不同" in mt.render(quotes)


@pytest.mark.parametrize("get", [_get(fail=("cnbc", "twse")), _get(_cnbc(day="2026-12-22")), _get({"FormattedQuoteResult": {}})])
def test_an_unusable_second_source_changes_nothing(get):
    quotes, before = _quotes(), _quotes()
    ss.check(quotes, get, "2026-12-24")
    assert {k: quotes[k] for k in ("QQQ", "TSM", "MACRO")} == {k: before[k] for k in ("QQQ", "TSM", "MACRO")}
    assert quotes["SECOND_SOURCE"]["fixed"] == [] and ss.note(quotes) == ""


def test_stale_or_missing_rows_are_left_to_the_existing_stale_handling():
    quotes = _quotes()
    quotes["TSM"]["stale"] = True
    del quotes["MACRO"]
    ss.check(quotes, _get(), "2026-12-24")
    assert quotes["TSM"]["change_pct"] == -2.29 and {"TSM", "SOX", "VIX"} <= set(quotes["SECOND_SOURCE"]["unchecked"])


def test_the_wrong_previous_close_already_saved_is_repaired():
    history = [{"target_session_date": "2026-12-23", "actual_taiex_prev_close": 39520.69, "actual_open_taiex": 38658.49},
               {"target_session_date": "2026-05-15", "actual_taiex_prev_close": 1.0}, {}]
    opens, closes = {"2026-12-22": 1.0, "2026-12-01": 5.0}, {"2026-12-01": 5.0}
    assert ss.official_taiex(history, opens, closes, _get(), "2026-12-24") == 1
    assert history[0]["actual_taiex_prev_close"] == 38667.49 and history[1]["actual_taiex_prev_close"] == 1.0
    assert opens["2026-12-22"] == 39224.14 and "2026-12-01" not in opens and "2026-12-01" not in closes
    assert ss.official_taiex(history, {}, {}, _get(fail=("twse",)), "2026-12-24") == 0


def test_backfill_uses_the_exchange_history(monkeypatch):
    import morning_report as mr
    rows = [("2026-12-21", 39520.69), ("2026-12-23", 37271.13)]
    monkeypatch.setattr(mr, "yf", _Yf(_bars(rows, "Asia/Taipei"), {}))
    monkeypatch.setattr(mr, "_http_get", _get())
    monkeypatch.setattr(ss, "taiex_sessions", lambda get, today, _real=ss.taiex_sessions: _real(get, "2026-12-24"))
    history = [{"target_session_date": "2026-12-23"}]
    assert mr.backfill_actual_opens(history) >= 2
    assert history[0]["actual_taiex_prev_close"] == 38667.49 and history[0]["actual_open_taiex"] == 38658.49


def test_the_table_recovers_a_gap_in_the_bulk_download():
    days = pd.bdate_range("2026-10-01", "2026-12-23", tz=NY)
    days = days[days != pd.Timestamp("2026-12-22", tz=NY)]
    closes = pd.Series([100.0] * (len(days) - 1) + [102.0], index=days)
    recent = _bars([("2026-12-21", 100.0), ("2026-12-23", 102.0)])
    out = mt._filled(_Yf(recent, _meta(102.0, 1.0, "2026-12-23")), "^NDX", closes)
    assert len(out) == len(closes) + 1 and out.index[-2].date() == dt.date(2026, 12, 22)
    assert round((out.iloc[-1] / out.iloc[-2] - 1) * 100, 2) == 1.0
