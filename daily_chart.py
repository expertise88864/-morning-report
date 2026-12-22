"""今日一圖(使用者 2026-11-10:「很多簡報每天附一張最值得看的圖」)。

從每日歷史紀錄裡挑**今天最不尋常**的一個指標(與自己近 60 個交易日相比,偏離最多的),
畫成近 20 個交易日的長條。信件是純 HTML(沒有圖片附件),所以用表格畫:每一天一格,
高度代表數值,最後一格(今天)深色。說明文字由程式寫,只講數字與它在區間裡的位置,不下結論。
純函式,不做網路呼叫;資料不夠就回空字串。
"""
from __future__ import annotations

import math

#: (歷史欄位, 名稱, 單位, 小數位)。順序只在偏離程度相同時有意義。
SERIES = (("taifex_foreign_oi", "外資台指期淨部位", " 口", 0), ("vix", "VIX 恐慌指數", "", 2),
          ("actual_taiex_prev_close", "加權指數收盤", " 點", 0), ("usdtwd", "美元兌新台幣", " 元", 2),
          ("txo_pc_oi_ratio", "台指選擇權賣權/買權未平倉比", "%", 2))
BARS, LOOKBACK, MIN_POINTS = 20, 60, 30
#: 夠極端才畫(2026-11-17 使用者:「不夠極端就不顯示」):今天是圖上 20 個交易日的新高或新低。
#: 不用標準差門檻 —— 11-16 外資淨空偏離 2.15 個標準差,圖上卻只是「高於 3 天」,讀者看不出極端在哪。


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _session(row: dict) -> str:
    """一筆紀錄屬於哪個交易日:週六與週一的晨報都指向週一,算同一筆(外審 PR #51)。"""
    return str(row.get("target_session_date") or row.get("date") or "")[:10]


def _value(row: dict, key: str) -> float | None:
    if key == "usdtwd" and row.get("usdtwd_stale"):   # 抓不到匯率時補的舊值不是當天的觀測
        return None
    return _number(row.get(key))


def _points(history: list, key: str, today: dict) -> list[tuple[str, float]]:
    rows = {_session(r): _value(r, key) for r in history or [] if isinstance(r, dict)}
    if _session(today) and key in today:   # 本班給了這個欄位(即使是空的)就以本班為準,不沿用同一交易日的舊紀錄
        rows[_session(today)] = _value(today, key)
    return [(day, value) for day, value in sorted(rows.items()) if day and value is not None][-LOOKBACK:]


def pick(history: list, today: dict | None = None) -> dict:
    """夠極端的指標裡偏離最多的那個;都不夠極端就回空(當天不畫)。今天沒有值的指標不選。"""
    today, best = today or {}, {}
    for key, label, unit, digits in SERIES:
        points = _points(history, key, today)
        if len(points) < MIN_POINTS or (_session(today) and points[-1][0] != _session(today)):
            continue
        earlier = [v for _, v in points[:-1]]
        mean = sum(earlier) / len(earlier)
        spread = math.sqrt(sum((v - mean) ** 2 for v in earlier) / len(earlier))
        score = abs(points[-1][1] - mean) / spread if spread > 0 else 0.0
        window = [v for _, v in points[-BARS:]]
        if points[-1][1] not in (max(window), min(window)):
            continue
        if score > best.get("score", -1.0):
            best = {"key": key, "label": label, "unit": unit, "digits": digits, "score": score, "points": points[-BARS:]}
    return best


def _caption(chart: dict) -> str:
    values = [v for _, v in chart["points"]]
    fmt = f"{{:,.{chart['digits']}f}}"
    latest, low, high, days = values[-1], min(values), max(values), len(values)
    if latest >= high:
        where = f"近 {days} 個交易日最高"
    elif latest <= low:
        where = f"近 {days} 個交易日最低"
    else:
        where = f"高於近 {days} 個交易日中的 {sum(v < latest for v in values[:-1])} 天"
    return (f"{chart['label']} {fmt.format(latest)}{chart['unit']}，{where}"
            f"（區間 {fmt.format(low)}～{fmt.format(high)}）。")


def render(chart: dict, esc) -> str:
    """表格長條圖;`chart` 是 `pick()` 的結果,空的就回空字串。"""
    points = (chart or {}).get("points") or []
    if len(points) < 2:
        return ""
    values = [v for _, v in points]
    low, span = min(values), (max(values) - min(values)) or 1.0
    bars = "".join(   # 樣式越少越好:信件大小離 Gmail 剪信上限不遠
        f"<td style='padding:0 1px;'><div data-chart style='height:{8 + round((v - low) / span * 48)}px;"
        f"background:{'#12305a' if i == len(values) - 1 else '#b9c6d8'};'></div></td>" for i, v in enumerate(values))
    return ("<div style='margin:18px 0 6px;padding:12px 14px;border:1px solid #e2e8f0;border-radius:10px;'>"
            "<div style='font-size:14px;font-weight:700;color:#0f172a;'>今日一圖</div>"
            f"<div style='font-size:13px;color:#334155;line-height:1.7;margin:2px 0 8px;'>{esc(_caption(chart))}</div>"
            "<table role='presentation' style='width:100%;border-collapse:collapse;table-layout:fixed;height:60px;'>"
            f"<tr style='vertical-align:bottom;'>{bars}</tr></table>"
            "<div style='font-size:11px;color:#94a3b8;margin-top:4px;'>"
            f"{esc(points[0][0][5:].replace('-', '/'))} → 最新"
            "（每格一個交易日，深色是最新；高度是區間內的相對位置，不從零起算）</div></div>")
