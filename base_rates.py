"""大漲或大跌之後隔天怎麼走:用本報存檔的加權收盤計算(2026-12-25 使用者同意)。

只是歷史對照,不進預測、權重或計分。樣本不夠就不寫。數字由程式算,不讓模型自己寫。
"""
from __future__ import annotations

import datetime as dt
import statistics

LEVELS = (3.0, 2.0, 1.5, 1.0)
MIN_SAMPLES = 15


def _moves(history: list | None) -> list[tuple[str, float]]:
    """[(這段漲跌之後的開盤日, 漲跌%)],只取相鄰的兩個平日,漏掉交易日的那一段不算。"""
    closes = {}
    for row in history or []:
        day, close = str((row or {}).get("target_session_date") or ""), (row or {}).get("actual_taiex_prev_close")
        if day and isinstance(close, (int, float)) and close > 0:
            closes[day] = float(close)
    days, out = sorted(closes), []
    for a, b in zip(days, days[1:]):
        if _next(a, b):
            out.append((b, (closes[b] / closes[a] - 1) * 100))
    return out


def measure(history: list | None, pct: float | None) -> dict:
    """上一個交易日漲跌 `pct`% 時,過去同方向、同級距以上的日子隔天的表現。"""
    if not isinstance(pct, (int, float)):
        return {}
    moves = _moves(history)
    after = dict(zip((d for d, _ in moves), moves[1:]))
    for level in (x for x in LEVELS if abs(pct) >= x):
        picked = []
        for (day, move), following in zip(moves, moves[1:]):
            if move * pct > 0 and abs(move) >= level and _next(day, following[0]):
                picked.append((day, after[day][1]))
        if len(picked) >= MIN_SAMPLES:
            result = [m for _, m in picked]
            return {"level": level, "up": pct > 0, "n": len(result), "since": picked[0][0],
                    "rises": sum(m > 0 for m in result), "moves": result, "median": statistics.median(result), "worst": min(result),
                    "usual": round(sum(m > 0 for _, m in moves) / len(moves) * 100)}
    return {}


def _next(a: str, b: str) -> bool:
    """b 是不是 a 的下一個平日。週五隔三天、其他日子隔一天;紀錄缺一天就不能當成單日漲跌(外審 PR #115)。"""
    try:
        first, second = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    except ValueError:
        return False
    return first.weekday() < 5 and (second - first).days == (3 if first.weekday() == 4 else 1)


def sentence(history: list | None, pct: float | None) -> str:
    """一句話的歷史對照;沒有足夠樣本回空字串。"""
    try:
        data = measure(history, pct)
    except (TypeError, ValueError, KeyError) as exc:   # 少一句話不可讓晨報斷
        print(f"::warning::base_rates_failed:{type(exc).__name__}", flush=True)
        return ""
    if not data:
        return ""
    year, month = data["since"][:4], int(data["since"][5:7])
    return (f"{year} 年 {month} 月以來，加權單日{'漲' if data['up'] else '跌'} {data['level']:g}% 以上共 {data['n']} 次，"
            f"隔天上漲 {data['rises']} 次（{data['rises'] / data['n'] * 100:.0f}%，平常 {data['usual']}%），"
            f"漲跌中位數 {data['median']:+.1f}%，最差 {data['worst']:+.1f}%。" + ("樣本不多，只供參考。" if data["n"] < 40 else ""))


def prompt_note(quotes: dict) -> str:
    text = sentence(quotes.get("HISTORY"), quotes.get("TAIEX_SESSION_PCT"))
    return f"\n【歷史對照（程式計算,會自動印在第一個判斷下面;判斷要和它一致,但不要在正文重寫這些數字）】\n{text}\n" if text else ""
