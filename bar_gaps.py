"""補上 Yahoo 日線漏掉的交易日(2026-12-24 實信:費半 +1.75% 寫成 -2.91%)。

那一班 Yahoo 幾乎所有代號都缺 12/22 的日線,「前一日收盤」變成 12/21,美股、亞股、VIX 的單日漲跌
全部算成兩天,方向相反,連帶影響開盤預測與分析文字。收盤本身是對的,所以既有的「最後一筆日期」
檢查攔不到。

同一次回應的中繼資料帶有 Yahoo 自己的單日漲跌幅,那是用正確的前一日收盤算的。最後兩筆日線之間
少了平日,而且中繼資料換算的前收也不同,就補回那一天。連假時兩者相同,不會多補。不做網路呼叫。
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from zoneinfo import ZoneInfo

import pandas as pd
from pandas.tseries import holiday as _hol

#: 成交價與日線收盤要是同一個數字,漲跌幅才能拿來換算那一根的前收。
SAME_CLOSE = 0.001
#: 前收差到這個比例才算漏了一天(捨入誤差遠小於此)。
MOVED = 0.001


#: 紐約證交所固定休市日(國喪等臨時休市無法事先得知)。元旦遇週六不補假。
_NYSE = _hol.AbstractHolidayCalendar("NYSE", [
    _hol.Holiday("元旦", month=1, day=1, observance=_hol.sunday_to_monday), _hol.USMartinLutherKingJr, _hol.USPresidentsDay,
    _hol.GoodFriday, _hol.USMemorialDay, _hol.Holiday("六月節", month=6, day=19, observance=_hol.nearest_workday),
    _hol.Holiday("國慶", month=7, day=4, observance=_hol.nearest_workday), _hol.USLaborDay, _hol.USThanksgivingDay,
    _hol.Holiday("耶誕", month=12, day=25, observance=_hol.nearest_workday)])


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def previous_close(meta: dict | None, close: float | None) -> float | None:
    """由中繼資料的單日漲跌幅換算前一日收盤;成交價對不上 `close` 就不算。"""
    price, pct = _number((meta or {}).get("regularMarketPrice")), _number((meta or {}).get("regularMarketChangePercent"))
    if not price or not close or pct is None or price <= 0 or abs(pct) > 50 or abs(price / close - 1) > SAME_CLOSE:
        return None
    return close / (1 + pct / 100)


def missing_weekday(earlier: dt.date, later: dt.date) -> dt.date | None:
    """兩個日期之間最後一個平日;沒有就回 None。"""
    day = later - dt.timedelta(days=1)
    while day > earlier:
        if day.weekday() < 5:
            return day
        day -= dt.timedelta(days=1)
    return None


def missing_session(earlier: dt.date, later: dt.date, exchange_tz: str, symbol: str = "") -> dt.date | None:
    """漏掉的是哪一個交易日;說不準就回 None(12/23 與 12/28 之間不可補成耶誕節)。

    美股扣掉固定休市日後取最後一天。其他市場與期貨沒有行事曆可查,只有唯一一個平日時才算數。
    """
    days = [d.date() for d in pd.bdate_range(earlier + dt.timedelta(days=1), later - dt.timedelta(days=1))]
    if exchange_tz == "America/New_York" and "=" not in symbol:
        closed = {d.date() for d in _NYSE.holidays(earlier, later)}
        days = [d for d in days if d not in closed]
        return days[-1] if days else None
    return days[0] if len(days) == 1 else None


def traded_on(meta: dict | None) -> dt.date | None:
    """中繼資料最新成交的當地日期。"""
    stamp = (meta or {}).get("regularMarketTime")
    try:
        when = stamp if isinstance(stamp, dt.datetime) else dt.datetime.fromtimestamp(int(stamp), dt.timezone.utc)
        return when.astimezone(ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")).date()
    except (TypeError, ValueError, KeyError, OverflowError, OSError):
        return None


def fill(bars: pd.DataFrame, meta: dict | None, symbol: str = "") -> pd.DataFrame:
    """最後兩筆之間漏掉的那一天補回來;沒有漏或無法確認就原樣回傳。"""
    if bars is None or len(bars) < 2:
        return bars
    last, before = bars.index[-1], bars.index[-2]
    day = missing_session(before.date(), last.date(), str((meta or {}).get("exchangeTimezoneName") or ""), symbol)
    prev = previous_close(meta, float(bars["Close"].iloc[-1])) if day else None
    # 中繼資料要屬於同一個交易日,否則漲跌幅是別天的
    if not prev or traded_on(meta) != last.date() or abs(prev / float(bars["Close"].iloc[-2]) - 1) <= MOVED:
        return bars
    row = bars.iloc[-1:].copy()
    row.index = pd.DatetimeIndex([pd.Timestamp(day, tz=bars.index.tz)], name=bars.index.name)
    for column in row.columns:      # 只知道收盤;開高低以收盤代入,量與配息未知就留空或 0
        row[column] = prev if column in ("Open", "High", "Low", "Close", "Adj Close") else 0 if column in (
            "Dividends", "Stock Splits", "Capital Gains") else float("nan")
    print(f"[bar-gap] {symbol} 日線缺 {day},依中繼資料補前收 {prev:.4f}(原本誤用 {before.date()} 的 "
          f"{float(bars['Close'].iloc[-2]):.4f})", file=sys.stderr)
    return pd.concat([bars.iloc[:-1], row, bars.iloc[-1:]])


def history(yf, symbol: str, **kwargs) -> pd.DataFrame:
    """`Ticker.history` + 去掉沒有收盤的列 + 補缺口。取數例外照常往外拋,由呼叫端處理。"""
    ticker = yf.Ticker(symbol)
    return clean(ticker, ticker.history(**kwargs), symbol)


def clean(ticker, bars: pd.DataFrame, symbol: str = "") -> pd.DataFrame:
    bars = bars.dropna(subset=["Close"])
    bars = bars[bars["Close"] > 0]
    try:
        return fill(bars, getattr(ticker, "history_metadata", None), symbol)
    except Exception as exc:  # noqa: BLE001 - 補不了就用原本的日線
        print(f"[bar-gap] {symbol} 核對失敗: {type(exc).__name__}", file=sys.stderr)
        return bars
