"""美股期貨換月日的漲跌幅核對(2026-12-22 實信)。

12/22 的信寫那指期 +3.13%,同一天 QQQ 只有 +0.01%。Yahoo 的 `NQ=F` 是連續合約:換月那幾天
日線的前一筆與最後一筆可能是不同到期月,價差被算成漲跌(12/18、12/21 日線錯;12/14 換 15 分線錯)。
兩種資料都不能單獨相信,所以用同一天的 ETF(QQQ／SPY)核對:日線對得上就用日線;對不上而
15 分線在現貨時段對得上,就用 15 分線算同一段期間;都對不上就不給數字。
250 個交易日只有換月前後的幾天會走到更正,平日的值不變。任何失敗都不可讓晨報斷。
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

PAIRS = {"NQ": ("NQ=F", "QQQ"), "ES": ("ES=F", "SPY")}
#: 期貨與 ETF 同一天漲跌的可容許差距(百分點)。平日差距都在 0.5 以內。
TOLERANCE = 0.5
_NY = ZoneInfo("America/New_York")
_CASH_CLOSE, _BREAK = dt.time(16, 0), dt.time(17, 0)   # 現貨收盤;期貨每日休息


def in_roll_window(day: dt.date) -> bool:
    """季月第三個星期五前後:這段期間核對不了就不給數字。"""
    return day.month in (3, 6, 9, 12) and 8 <= day.day <= 25


def _last_by_day(bars, before: dt.time) -> dict:
    """每個紐約日期在 `before` 之前最後一根 15 分線:{日期: (時間, 收盤)}。"""
    out: dict = {}
    for stamp, close in bars["Close"].dropna().items():
        local = stamp.tz_convert(_NY)
        if local.time() < before and float(close) > 0:
            out[local.date()] = (stamp, float(close))
    return out


def _pct(new: float, old: float) -> float:
    return (new / old - 1) * 100


def intraday(future_bars, etf_bars):
    """`(ETF 漲跌, 期貨現貨時段漲跌, 期貨全日漲跌, 期貨最後價)`;兩邊最後交易日不同就回 None。"""
    etf, fut = _last_by_day(etf_bars, _CASH_CLOSE), _last_by_day(future_bars, _BREAK)
    days = sorted(etf)[-2:]
    if len(days) < 2 or not fut or max(fut) != days[1] or days[0] not in fut:
        return None   # 美股休市日期貨仍有短盤,兩邊不是同一天,不比
    closes = {stamp: float(c) for stamp, c in future_bars["Close"].dropna().items()}
    cash = [closes.get(etf[d][0]) for d in days]
    if not (cash[0] and cash[1]):
        return None
    return (_pct(etf[days[1]][1], etf[days[0]][1]), _pct(cash[1], cash[0]),
            _pct(fut[days[1]][1], fut[days[0]][1]), fut[days[1]][1])


def decide(daily: float, seen, roll: bool) -> tuple[str, float | None]:
    """`("keep"|"intraday"|"drop", 漲跌幅)`。`seen` 是 `intraday()` 的結果。"""
    if seen is None:
        return ("drop", None) if roll else ("keep", daily)
    etf, cash, full, _ = seen
    if abs(daily - etf) <= TOLERANCE:
        return "keep", daily
    if abs(cash - etf) <= TOLERANCE:   # 15 分線沒有換合約;收盤後的真實變動仍保留在 full 裡
        return "intraday", full
    return "drop", None


def check(macro: dict, ticker, now: dt.datetime | None = None) -> dict:
    """核對總經表的那指期與標普期,就地更正;`ticker` 是 `yf.Ticker`。"""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(_NY)
    for name, symbols in PAIRS.items():
        row = macro.get(name)
        if not isinstance(row, dict) or row.get("error") or row.get("change_pct") is None:
            continue
        seen = None
        try:
            start = (now - dt.timedelta(days=8)).date().isoformat()
            seen = intraday(*(ticker(s).history(start=start, interval="15m", auto_adjust=False)
                              for s in symbols))
        except Exception as exc:  # noqa: BLE001 - 核對不了就走 decide 的規則
            print(f"[futures-roll] {name} 15 分線不可用: {type(exc).__name__}", flush=True)
        verdict, pct = decide(float(row["change_pct"]), seen, in_roll_window(now.date()))
        if verdict == "keep":
            continue
        print(f"[futures-roll] {name} 日線 {row['change_pct']}% 與 ETF 不符 {seen} → {verdict} {pct}", flush=True)
        if pct is None or seen is None:
            macro[name] = {"error": "換月期間漲跌幅無法核對"}
        else:
            row.update(close=round(seen[3], 3), prev_close=round(seen[3] / (1 + pct / 100), 3),
                       change_pct=round(pct, 2), basis="intraday_same_contract")
    return macro
