"""公司這次說的和上次差在哪(2026-12-31 使用者選定,先看樣張)。

只收公司自己公布的財測,不收分析師預估。公司、項目、期間、口徑都相同才比;口徑改了就照實寫不能直接比。
12 項最新財測裡,信上寫出新數字的有 6 項,把上次的數字並排的是 0 項。
"""
from __future__ import annotations

import html as htmllib

from brief_theme import DOWN, UP
from market_table import table


def verdict(old: tuple | None, new: tuple | None, same_basis: bool = True, burden: bool = False) -> str:
    """區間 (下限, 上限) 的比較;單一數字就上下限相同。`burden`:數字愈小愈好的項目(海外廠稀釋毛利率)寫加重或減輕。"""
    if not same_basis:
        return "口徑改了，不能直接比"
    if old is None or new is None:
        return ""
    low, high = new[0] - old[0], new[1] - old[1]
    if not low and not high:
        return "沒變"
    if burden and low * high >= 0:
        return "加重" if low + high > 0 else "減輕"
    if low >= 0 and high >= 0:
        return "調高" if low and high else "下限提高" if low else "上限提高"
    if low <= 0 and high <= 0:
        return "調低" if low and high else "下限降低" if low else "上限降低"
    return "區間縮小" if low > 0 else "區間放寬"


def said(value: tuple, unit: str) -> str:
    low, high = (f"{v:,g}" for v in value)
    return f"{low}{unit}" if low == high else f"{low}～{high}{unit}"


def render(title: str, rows: list[dict], note: str = "") -> str:
    """`rows`:`[{"name", "old", "new", "how"}]`(文字);沒變的併成表格下面一句。"""
    moved, same = [r for r in rows if r["how"] != "沒變"], [r["name"] for r in rows if r["how"] == "沒變"]
    esc = htmllib.escape

    def how(text: str) -> str:
        colour = UP if "高" in text else DOWN if "低" in text else ""
        return f'<b style="color:{colour};">{esc(text)}</b>' if colour else f"<b>{esc(text)}</b>"

    def whole(text: str) -> str:      # 「1,300～1,450」這種純數字區間不拆成兩行
        return f'<span style="white-space:nowrap;">{esc(text)}</span>' if len(text) <= 12 else esc(text)
    body = [(f"<b>{esc(r['name'])}</b><br>{how(r['how'])}", whole(r["old"]), whole(r["new"])) for r in moved]
    foot = "；".join(x for x in (f"沒變的：{'、'.join(same)}" if same else "", note) if x)
    return (f'<div style="font-size:17px;font-weight:700;line-height:1.5;margin:0 0 8px;">{esc(title)}</div>'
            + table(("", "上次說", "這次說"), body, "40%")
            + (f'<div style="font-size:15px;line-height:1.6;margin:8px 0 18px;">{esc(foot)}。</div>' if foot else ""))
