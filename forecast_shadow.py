"""2330、0050 與加權預估公式的並行測試:納入夜盤台指期與連假期間的 ADR(2026-12-27 使用者同意)。

現行 2330 只看 ADR,0050 由加權與 2330 推算,都沒有用足夜盤。逐日往前重播(2022-08~2026-12):
2330 平均誤差 0.82% → 0.65%、0050 0.49% → 0.37%;加權(對 09:01,390 天)0.61% → 0.51%,借用 0050 的係數。
連假時夜盤只交易到連假前一晚,之後幾天的 ADR 要另外算;漏掉它,2330 在連假後反而比現行差。
係數用 2026-05-14 以前的資料估出。這裡只另外算一份存進歷史、開盤後比較誤差;信裡的預估、權重與計分都不受影響。
要不要切換以多年重播為主(20 天太短,主要用來抓資料錯誤),另外改程式。
"""
from __future__ import annotations

import datetime as dt

import trading_halts
from fair_00662 import us_sessions

VERSION, DAYS = 2, 20
_SHOW_FROM = 5
#: 標的 → (夜盤, 和夜盤同一晚的 ADR, 連假期間後來的 ADR)
WEIGHTS = {"2330": (1.01, 0.21, 0.72), "0050": (0.91, 0.05, 0.50), "TAIEX": (0.91, 0.05, 0.50)}
#: 標的 → (現行預測, 實際開盤, 前一日收盤)欄位
_FIELDS = {"2330": ("weighted_final_2330", "actual_open_2330", "prev_close_2330"),
           "0050": ("pred_0050", "actual_open_0050", "last_0050"),
           "TAIEX": ("pred_taiex", "actual_0901_taiex", "actual_taiex_prev_close")}
_NAMES = {"2330": "台積電", "0050": "0050", "TAIEX": "加權"}


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else None


def adr_legs(quote: dict | None, rows: list | None, last: dt.date | None, target: dt.date | None) -> tuple | None:
    """台積電 ADR 自台股上次收盤起的漲跌(%),拆成 (和夜盤同一晚, 之後累計);資料對不上回 None。"""
    days = us_sessions(last, target)
    if days is None:
        return None
    if not days:
        return 0.0, 0.0
    quote, close = quote or {}, _number((quote or {}).get("close"))
    if not close or quote.get("stale") or quote.get("error") or str(quote.get("date") or "")[:10] != days[-1].isoformat():
        return None
    known = {str(day)[:10]: value for day, value in rows or []}
    if len(days) == 1:
        base = _number(quote.get("prev_close"))
    else:
        before = days[0] - dt.timedelta(days=1)
        while us_sessions(before, before + dt.timedelta(days=1)) == []:
            before -= dt.timedelta(days=1)
        base = known.get(before.isoformat())
    if days[0] != last:       # 台股上次收盤那天美股休市:夜盤那一晚沒有 ADR
        return (0.0, (close / base - 1) * 100) if base else None
    same = close if len(days) == 1 else known.get(last.isoformat())
    return ((same / base - 1) * 100, (close / same - 1) * 100) if base and same else None


def predict(closes: dict, night_pct, legs: tuple | None, ex_dividend=None) -> dict:
    """要存進歷史的欄位;夜盤或 ADR 缺一個就不算,除息日的那一檔也不算(昨收和開盤不能直接比)。"""
    night, out = _number(night_pct), {}
    if night is None or not legs:
        return {}
    for name, weights in WEIGHTS.items():
        last = _number(closes.get(name))
        if last and not (ex_dividend or {}).get(name):
            move = sum(w * v for w, v in zip(weights, (night, *legs)))
            out[f"shadow_{name}"] = round(last * (1 + max(-10.0, min(10.0, move)) / 100), 2)
    return {**out, "shadow_version": VERSION, "shadow_adr": [round(v, 3) for v in legs]} if out else {}


def record(quotes: dict, closes: dict, night: dict | None, target: str, ex_dividend=None) -> dict:
    """寄信後存進歷史的欄位;任何資料不齊都只是少記一天。"""
    try:
        day = dt.date.fromisoformat(str(target)[:10])
    except ValueError:
        return {}
    legs = adr_legs(quotes.get("TSM"), (quotes.get("MARKET_HISTORY") or {}).get("TSM"), trading_halts.last_trade("TAIEX", day), day)
    return predict(closes, (night or {}).get("night_pct"), legs, ex_dividend)


def progress(history: list | None, today: str) -> dict:
    """{標的: {"n", "new", "now"}}:同一批交易日的平均誤差(%),分母都用前一日收盤。"""
    out = {}
    for name, (now_key, open_key, prev_key) in _FIELDS.items():
        days = {}
        for record in history or []:
            day = str((record or {}).get("target_session_date") or "")
            new, now, actual, prev = (_number(record.get(k)) for k in (f"shadow_{name}", now_key, open_key, prev_key))
            if day and day < today and record.get("shadow_version") == VERSION and new and now and actual and prev and 0.8 < actual / prev < 1.25:
                days[day] = (abs(new - actual) / prev * 100, abs(now - actual) / prev * 100)
        if days:
            out[name] = {"n": len(days), "new": sum(d[0] for d in days.values()) / len(days),
                         "now": sum(d[1] for d in days.values()) / len(days)}
    return out


def sentence(history: list | None, today: str) -> str:
    """預估表下面的一句進度;不到 5 天先不寫。"""
    stats = {k: s for k, s in progress(history, today).items() if s["n"] >= _SHOW_FROM}
    if not stats:
        return ""
    n = min(s["n"] for s in stats.values())
    text = f"新公式（納入夜盤台指期）並行測試第 {n} 個交易日：" + "；".join(
        f"{_NAMES[k]}平均誤差 {s['new']:.2f}%，現行 {s['now']:.2f}%" for k, s in stats.items()) + "。"
    if n < DAYS:
        return text + f"滿 {DAYS} 天再決定是否切換。"
    better = [_NAMES[k] for k, s in stats.items() if s["new"] < s["now"]]
    return text + f"已滿 {DAYS} 天，" + (f"新公式較準的有{'、'.join(better)}。" if better else "新公式沒有比較準，維持現行公式。")
