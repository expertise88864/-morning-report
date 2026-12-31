"""開盤預估與檢討:每天公布上一個交易日的誤差,並和「直接用昨收當預測」比較(2026-12-25 併進先看這裡)。

只讀歷史紀錄,不影響任何預測、權重或計分。比不過「用昨收」也照實寫。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import sys

import index_open
from brief_theme import SUB
from corporate_splits import match
from market_table import _cell, table

#: 顯示名 → (預測欄位, 實際開盤, 前一日收盤)
FIELDS = {"台積電": ("weighted_final_2330", "actual_open_2330", "prev_close_2330"),
          "加權指數": ("pred_taiex", index_open.FIELD, "actual_taiex_prev_close"),
          "0050": ("pred_0050", "actual_open_0050", "last_0050"),
          "00662": ("fair_00662", "actual_open_00662", "prev_close_00662")}
_BACKFILL = {"prev_close_2330": ("2330.TW", "actual_open_2330"), "prev_close_00662": ("00662.TW", "actual_open_00662")}
MIN_DAYS = 20


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


def _near(a: float, b: float) -> bool:
    return 0.8 < a / b < 1.25     # 分割前後的刻度不同,對不上就不比


def backfill_prev(history: list | None, closes) -> int:
    """補上「前一日收盤」。`closes(代號, 期間)` 回 {日期: 收盤};第一次補一年,之後只補近月。"""
    filled = 0
    for field, (symbol, opened) in _BACKFILL.items():
        missing = [r for r in history or [] if field not in r and _number(r.get(opened)) and r.get("target_session_date")]
        if not missing:
            continue
        try:
            series = closes(symbol, "1y" if len(missing) > 15 else "1mo")
        except Exception as exc:  # noqa: BLE001 - 少一欄比較不可讓晨報斷
            print(f"[forecast-review] {symbol} 前收補值失敗: {type(exc).__name__}", file=sys.stderr)
            continue
        days = sorted(series)
        for record in missing:
            prior = [d for d in days if d < record["target_session_date"]]
            if not prior or record["target_session_date"] not in series:
                continue
            close = match(symbol, record[opened], series[prior[-1]])     # 分割前的紀錄是舊刻度,序列已換成新刻度
            if _near(close, record[opened]):
                record[field] = round(close, 2)
                filled += 1
    return filled


def review(history: list | None, today: str) -> dict:
    """{顯示名: 統計}。同一個交易日有多筆時只取最後一筆;今天的預測還沒有結果,不算。"""
    out = {}
    for name, (pred_key, open_key, prev_key) in FIELDS.items():
        days: dict = {}
        for record in history or []:
            day = str((record or {}).get("target_session_date") or "")
            pred = _number(record.get(pred_key))
            actual = index_open.actual(record) if open_key == index_open.FIELD else _number(record.get(open_key))
            if day and day < today and pred and actual and _near(pred, actual):
                days[day] = (pred, actual, _number(record.get(prev_key)))
        if len(days) < MIN_DAYS:
            continue
        rows = [days[d] for d in sorted(days)]
        paired = [(p, a, c) for p, a, c in rows if c and _near(c, a)]
        moved = [(p - c) * (a - c) > 0 for p, a, c in paired if p != c and a != c]
        enough = len(paired) >= MIN_DAYS
        last = max(days)
        out[name] = {"n": len(paired if enough else rows), "last_day": last, "last_error": (days[last][0] / days[last][1] - 1) * 100,
                     # 兩個平均誤差要用同一批交易日,否則比較不成立
                     "mae": _mean(abs(p / a - 1) for p, a, _ in (paired if enough else rows)),
                     "naive": _mean(abs(c / a - 1) for _, a, c in paired) if enough else None,
                     "hit": round(sum(moved) / len(moved) * 100) if len(moved) >= MIN_DAYS else None}
    return out


#: 這天以前的夜盤漲跌有 27 天記錯(舊程式),不拿來比。
_NIGHT_FROM = "2026-06-24"


def against_night(history: list | None, today: str) -> dict:
    """加權預估與「直接看夜盤台指期漲跌」的平均誤差,同一批交易日。"""
    days: dict = {}
    for record in history or []:
        day = str((record or {}).get("target_session_date") or "")
        pred, actual = _number(record.get("pred_taiex")), index_open.actual(record)
        prev, night = _number(record.get("actual_taiex_prev_close")), record.get("night_txf_pct")
        if _NIGHT_FROM <= day < today and pred and actual and prev and isinstance(night, (int, float)) and _near(prev, actual):
            days[day] = (abs(pred / actual - 1), abs(prev * (1 + night / 100) / actual - 1))
    return {"n": len(days), "mae": _mean(d[0] for d in days.values()), "night": _mean(d[1] for d in days.values())} if len(days) >= MIN_DAYS else {}


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) * 100


def _span(values: list, unit: str, digits: int) -> str:
    low, high = f"{min(values):.{digits}f}", f"{max(values):.{digits}f}"
    return f"{low}{unit}" if low == high else f"{low}{unit} 到 {high}{unit}"


def _note(stats: dict, shown: list, night: dict | None = None) -> str:
    """誤差、命中率與上一次的結果合成一段;比不過「直接用昨收」也照實寫。"""
    if not stats:
        return ""
    text = f"近 {_span([s['n'] for s in stats.values()], '', 0)} 個交易日，平均誤差 {_span([s['mae'] for s in stats.values()], '%', 2)}"
    hits = [s["hit"] for s in stats.values() if s["hit"] is not None]
    text += (f"，方向命中 {_span(hits, '%', 0)}" if hits else "") + "。"
    last = [f"{n} {stats[n]['last_error']:+.1f}%".replace("+0.0%", "0.0%").replace("-0.0%", "0.0%") for n in shown if n in stats]
    text += f"上一個交易日的誤差：{'、'.join(last)}。" if last else ""
    text += "加權用 09:01 的指數對答案。" if "加權指數" in stats else ""   # 09:00 多數股票還沒成交
    compared = {n: s for n, s in stats.items() if s["naive"] is not None}
    worse = [n for n, s in compared.items() if s["mae"] > s["naive"]]
    if worse:
        text += f"{'、'.join(worse)}的平均誤差高於直接用昨收，點位只供參考。"
    elif compared:
        text += f"直接拿昨收當預測，平均誤差是 {_span([s['naive'] for s in compared.values()], '%', 2)}。"
    if night:       # 夜盤是更強的對手:輸給它也照實寫(2026-12-27)
        text += f"加權近 {night['n']} 個有夜盤的交易日，本報平均差 {night['mae']:.2f}%，直接看夜盤台指期差 {night['night']:.2f}%。"
    return text


def _small(text: str) -> str:
    return f'<div style="font-size:13px;font-weight:400;color:{SUB};">{text}</div>' if text else ""


def _price(value: float) -> str:
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}"


def _title(report_day: str) -> str:
    try:
        day = dt.date.fromisoformat(report_day)
    except ValueError:
        return "開盤預估"
    return f"{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）開盤預估"


def render(history: list | None, current: list, report_day: str, last_session: str = "", extra: str = "",
           ranges: dict | None = None, etf_note: str = "公允價") -> str:
    """先看這裡裡的預估表。`current`:[(顯示名, 昨收, 今日預估, 缺值原因)];`ranges`:{顯示名: (低, 高)}。"""
    stats = review(history, report_day)
    body, shown = [], []
    for name, prev, pred, reason in current:
        s = stats.get(name) or {}
        shown += [name] if s and (not last_session or s["last_day"] == last_session) else []
        span = (ranges or {}).get(name) or ()
        under = (htmllib.escape(etf_note) if name == "00662" else f"{'四種算法' if name == '台積電' else '區間'} {_price(span[0])}–{_price(span[1])}"
                 if len(span) == 2 and all(isinstance(v, (int, float)) for v in span) else "")
        ready = bool(prev and pred)
        if ready and name == "台積電" and under and not min(span) <= pred <= max(span):      # 12-30:2,135 不在 2,034–2,127 裡
            under += "（未修正）；預估另加近期誤差修正"
        body.append((f"<b>{htmllib.escape(name)}</b>" + _small(under if ready else htmllib.escape(reason)),
                     f"<b>{_price(pred)}</b>" if ready else "–",
                     _cell((pred / prev - 1) * 100, False) + _small(f"昨收 {_price(prev)}") if ready else _small(f"昨收 {_price(prev)}") if prev else "–"))
    return (table((_title(report_day), "預估", "較昨收"), body, "46%")
            + "".join(f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin-top:8px;">{t}</div>'
                      for t in (htmllib.escape(_note(stats, shown, against_night(history, report_day))), extra) if t))
