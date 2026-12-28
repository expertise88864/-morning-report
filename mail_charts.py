"""信裡的兩張小圖(2026-12-28 使用者同意,先看一週):一年裡的位置、漲跌家數。

只用表格與底色畫,不用圖檔、`<style>`、定位:Gmail 會擋圖片,也不支援 SVG。標題由程式從數字寫出結論;純函式,不做網路呼叫。
"""
from __future__ import annotations

import html as htmllib

from brief_theme import DOWN, INK, LINE, NAVY, SUB, UP

BLUE, RED, GREEN, GREY, TRACK = "#2f6fb5", "#c93a42", "#26864f", "#7a8797", "#dfe6ee"
#: 看一年位置的項目;順序由位置高低決定
_SHOWN = {"TAIEX": "加權指數", "SOX": "費半", "TSM": "台積電 ADR", "10Y": "美債 10 年", "DXY": "美元指數", "GOLD": "黃金", "VIX": "VIX"}
_DAYS = 252
_NEAR = 0.1


def _title(text: str, note: str) -> str:
    return (f'<div style="margin:24px 0 4px;font-size:17px;line-height:1.5;font-weight:700;color:{NAVY}">{text}</div>'
            + (f'<div style="margin:0 0 6px;font-size:13px;line-height:1.6;color:{SUB}">{note}</div>' if note else ""))


def _bar(css: str, inner: str = "") -> str:
    return f'<div style="{css}">{inner}</div>'


def places(groups: list, history: dict) -> list:
    """[(名稱, 0～1 的位置, 離一年高點)],由高到低。`groups` 是 `market_table.rows` 的結果;歷史不滿一年的不列。"""
    out = []
    for row in (r for _, lines in groups or [] for r in lines):
        series = [v for _, v in (history or {}).get(row["key"]) or []]
        window = [*series[-_DAYS:], row["close"]]
        low, high = min(window), max(window)
        if row["key"] not in _SHOWN or len(series) < _DAYS or high <= low:
            continue
        gap = f"{(row['close'] - high) * 100:+.0f}bp" if row["rate"] else f"{(row['close'] / high - 1) * 100:+.1f}%"
        out.append((_SHOWN[row["key"]], (row["close"] - low) / (high - low), "一年最高" if row["close"] >= high else gap))
    return sorted(out, key=lambda r: -r[1])


def position(groups: list, history: dict) -> str:
    """一年裡的位置:灰底是一年最低到最高,藍塊是現在。"""
    rows = places(groups, history)
    if len(rows) < 3:
        return ""
    high, low = [n for n, p, _ in rows if p >= 1 - _NEAR], [n for n, p, _ in rows if p <= _NEAR]
    said = "，".join(f"{'、'.join(names)}接近一年{word}" for names, word in ((high, "高點"), (low, "低點")) if names)
    body = "".join(f'<tr style="border-bottom:1px solid {LINE}"><td>{htmllib.escape(n)}</td><td>'
                   + _bar(f"background:{TRACK}", _bar(f"margin-left:{min(p, .95) * 100:.0f}%;width:5%;height:14px;background:{BLUE};font-size:0"))
                   + f"</td><td align=right>{gap}</td></tr>" for n, p, gap in rows)
    head = f'<tr style="font-size:13px;color:{SUB};border-bottom:1px solid {INK}"><th align=left width=30%></th><th align=center>一年最低 → 最高</th><th align=right width=26%>離一年高點</th></tr>'
    return ('<div data-chart="1">' + _title(said or "多數指標在一年區間的中段", "藍塊是現在的位置，近 252 個交易日")
            + f'<table data-mobile-layout=table cellpadding=5 style="width:100%;table-layout:fixed;border-collapse:collapse;font-size:15px;line-height:1.5;font-variant-numeric:tabular-nums">{head}{body}</table></div>')


def breadth(up: int, flat: int, down: int, day: str, lines: str = "") -> str:
    """漲跌家數條;`lines` 是成交金額、融資等其他數字(已跳脫的 HTML)。"""
    total = up + flat + down
    if not total:
        return ""
    more, less, word = (up, down, "漲的家數是跌的") if up >= down else (down, up, "跌的家數是漲的")
    said = "漲跌家數差不多" if less and more / less < 1.15 else f"{word} {more / less:.1f} 倍" if less else "幾乎全面" + ("上漲" if up else "下跌")
    parts = [(up, RED, UP, "漲", "left"), (flat, GREY, SUB, "平", "center"), (down, GREEN, DOWN, "跌", "right")]
    bar = "".join(f'<td width={max(1, round(n / total * 100))}% style="padding:0;height:14px;background:{c};font-size:0">&nbsp;</td>' for n, c, *_ in parts if n)
    label = "".join(f'<td align={a} style="color:{c}">{w} <b>{n}</b></td>' for n, _, c, w, a in parts)
    return ('<div data-chart="1">' + _title(said, f"上市 {total:,} 檔" + (f"，{day} 收盤" if day else "") + f"；上漲佔 {up / total * 100:.1f}%")
            + f'<table role=presentation cellpadding=0 cellspacing=0 style="width:100%;table-layout:fixed;border-collapse:collapse"><tr>{bar}</tr></table>'
            + f'<table role=presentation cellpadding=0 style="width:100%;font-size:15px;line-height:1.6"><tr>{label}</tr></table>'
            + (f'<div style="margin:6px 0 18px;font-size:15px;line-height:1.7">{lines}</div>' if lines else "") + "</div>")
