"""開盤氣氛與今天波動:取代信上的「立場:偏多／中性／偏空」(2026-12-27 使用者同意,只改顯示)。

回測 108 天:立場說不出開盤以後往哪走(有表態時的命中率 47–51%),只和開盤跳空有關,而那已經有開盤預估。
高低差則可以估:每天用近 500 個交易日重估,813 天樣本外解釋力 29%,八成範圍實際涵蓋 80%。
11 維分數照算照存;這裡不進計分與預測。
"""
from __future__ import annotations

import bisect
import datetime as dt
import math
import sys

import session_wording

WINDOW, RECENT, FLAT, STRONG = 500, 250, 0.3, 1.0


def _features(logs: list, i: int, vix: float) -> list:
    return [1.0, logs[i - 1], sum(logs[i - 5:i]) / 5, sum(logs[i - 22:i]) / 22, math.log(vix)]


def estimate(bars: list, vix: list) -> dict:
    """`bars`:0050 的 `[(日期, 開, 高, 低)]`;`vix`:`[(日期, 收盤)]`,都由舊到新。估下一個交易日的高低差(%)。"""
    import numpy as np
    bars = [(d, o, h, low) for d, o, h, low in bars if all(math.isfinite(v) and v > 0 for v in (o, h, low)) and h >= low]
    vix = [(d, v) for d, v in vix if math.isfinite(v) and v > 0]
    days = [d for d, _ in vix]
    if len(bars) < 300 or not vix or abs((bars[-1][0] - days[-1]).days) > 10:
        return {}
    ranges = [(h - low) / o * 100 for _, o, h, low in bars]
    logs = [math.log(max(r, 0.05)) for r in ranges]
    rows = [(i, bisect.bisect_left(days, bars[i][0]) - 1) for i in range(max(22, len(bars) - WINDOW), len(bars))]
    rows = [(i, k) for i, k in rows if k >= 0]
    if len(rows) < RECENT:      # VIX 只抓到最近幾天時,迴歸會剛好穿過每一點,範圍變成零寬
        return {}
    x, y = np.array([_features(logs, i, vix[k][1]) for i, k in rows]), np.array([logs[i] for i, _ in rows])
    weights = np.linalg.lstsq(x, y, rcond=None)[0]
    middle = float(np.dot(_features(logs, len(logs), vix[-1][1]), weights))
    low, high = np.quantile((y - x @ weights)[-RECENT:], [0.1, 0.9])
    calm, wild = np.quantile(ranges[-RECENT:], [1 / 3, 2 / 3])
    value = math.exp(middle)
    if not 0.1 < value < 15:
        return {}
    return {"mid": round(value, 2), "low": round(math.exp(middle + float(low)), 2), "high": round(math.exp(middle + float(high)), 2),
            "level": "偏小" if value < calm else "偏大" if value >= wild else "普通", "through": str(bars[-1][0])}


def fetch(history, today: dt.date) -> dict:
    """`history(代號)` 回三年日線;任何失敗只少波動那一句。"""
    try:
        etf, vix = history("0050.TW"), history("^VIX")
        bars = [(day.date(), float(r["Open"]), float(r["High"]), float(r["Low"])) for day, r in etf.iterrows() if day.date() < today]
        return estimate(bars, [(day.date(), float(v)) for day, v in vix["Close"].items()])
    except Exception as exc:  # noqa: BLE001 - 少一句不可讓晨報斷
        print(f"[open-mood] 波動估計失敗: {type(exc).__name__}", file=sys.stderr)
        return {}


def _opening(quotes: dict) -> tuple[str, float | None]:
    pct = (quotes.get("TAIEX_PRED") or {}).get("weighted_pct")
    if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct):
        return "開盤方向資料不足", None
    if abs(pct) < FLAT:
        return "開盤接近平盤", pct
    return f"開盤{'明顯' if abs(pct) >= STRONG else ''}偏{'強' if pct > 0 else '弱'}", pct


def short(quotes: dict) -> str:
    """收件匣預覽用。"""
    level = (quotes.get("RANGE_0050") or {}).get("level")
    return _opening(quotes)[0] + (f"・波動{level}" if level else "")


def sentence(quotes: dict, today: str | None = None) -> str:
    """標題下面那一行。"""
    opening, pct = _opening(quotes)
    when = session_wording.session_label(quotes, today)
    text = (f"{when}" if when else "") + opening + (f"（估加權 {pct:+.1f}%）" if pct is not None else "")
    swing = quotes.get("RANGE_0050") or {}
    if swing:
        text += f"，{'當天' if when else '今天'}波動{swing['level']}：0050 一天的高低差估 {swing['mid']:.1f}%，十次約八次在 {swing['low']:.1f}%～{swing['high']:.1f}%"
    return text + "。開盤之後往哪走，歷史資料看不出來。"
