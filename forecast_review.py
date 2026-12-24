"""預測與檢討:每天公布上一個交易日的誤差,並和「直接用昨收當預測」比較(2026-12-22 新版版面)。

只讀歷史紀錄,不影響任何預測、權重或計分。比不過「用昨收」也照實寫。
"""
from __future__ import annotations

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


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) * 100


def _note(stats: dict, shown: list) -> str:
    if not stats:
        return ""
    counts = sorted({s["n"] for s in stats.values()})
    text = f"近 {counts[0]} 個交易日。" if len(counts) == 1 else f"近 {counts[0]} 到 {counts[-1]} 個交易日。"
    errors = [stats[n]["last_error"] for n in shown if n in stats]
    if len(errors) >= 3 and (all(e < -0.05 for e in errors) or all(e > 0.05 for e in errors)):
        text += f"上一個交易日全部{'低估' if errors[0] < 0 else '高估'}了開盤。"
    worse = [n for n, s in stats.items() if s["naive"] is not None and s["mae"] > s["naive"]]
    if worse:
        text += f"{'、'.join(worse)}的平均誤差高於直接用昨收，點位只供參考。"
    return text


def _small(text: str) -> str:
    return f'<div style="font-size:13px;font-weight:400;color:{SUB};">{text}</div>' if text else ""


def _price(value: float) -> str:
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}"


def render(history: list | None, current: list, report_day: str, last_session: str = "", extra: str = "") -> str:
    """`current`:[(顯示名, 昨收, 今日預估, 缺值原因)]。`report_day` 是預測的開盤日。"""
    stats = review(history, report_day)
    body, shown = [], []
    for name, prev, pred, reason in current:
        s = stats.get(name) or {}
        fresh = s and (not last_session or s["last_day"] == last_session)
        shown += [name] if fresh else []
        estimate = (f"<b>{_price(pred)}</b><br>{_cell((pred / prev - 1) * 100, False)}" if prev and pred
                    else _small(htmllib.escape(reason)))
        body.append((f"<b>{htmllib.escape(name)}</b>" + _small(f"昨收 {_price(prev)}" if prev else ""), estimate,
                     (f"{s['mae']:.2f}%" if s else "–")
                     + _small(f"用昨收 {s['naive']:.2f}%" if s and s["naive"] is not None else ""),
                     (f"{s['hit']}%" if s and s["hit"] is not None else "–")
                     + _small(f"上次 {s['last_error']:+.1f}%" if fresh else "")))
    note = _note(stats, shown)
    return ("<h2>預測與檢討</h2>"
            f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin:-8px 0 6px;">{htmllib.escape(report_day)} 開盤預估；00662 是公允價，加權用 09:01 的指數對答案（09:00 多數股票還沒成交）。「用昨收」＝直接拿前一日收盤當預測的平均誤差，「上次」＝上一個交易日的預測誤差</div>'
            + table(("標的", "今日預估", "平均誤差", "方向命中"), body, "31%")
            + "".join(f'<div style="font-size:15px;line-height:1.6;color:{SUB};margin-top:10px;">{t}</div>'
                      for t in (htmllib.escape(note), extra) if t))
