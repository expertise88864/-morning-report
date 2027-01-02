"""信頭寫要讀多久;核心段落之後放分界,列出後面有什麼(2026-12-27 使用者核可的閱讀體驗)。

只加兩小段說明,不動任何內容;數字從真正要寄出的那一份算。不做成可以點的目錄:iOS 的 Gmail 點了沒有反應。
"""
from __future__ import annotations

import re

from brief_theme import INK, NAVY, SUB

#: 核心:讀到這裡就掌握當天;後面依序放,挑想看的讀(2026-12-27 使用者核可的分界)。
_CORE = ("先看這裡", "今天的判斷", "上次的判斷", "昨夜三大重點", "深度解讀", "接下來的日子", "關鍵數據的三種情況", "市場數字")
_READ_SPEED = 300        # 每分鐘字數;中文加上英數詞


def _minutes(html: str) -> float:
    plain = re.sub(r"<(style|script)\b.*?</\1>|<[^>]+>", " ", html, flags=re.S)
    return len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9.,%+-]+", plain)) / _READ_SPEED


def add(html: str) -> str:
    """信頭寫要讀多久;核心段落之後放分界,列出後面有什麼。算的是真正要寄出的內容。"""
    parts = re.split(r"(?=<h2\b)", html)
    names = [re.sub(r"<[^>]+>", "", re.sub(r"<span\b.*?</span>", "", p[:p.find("</h2>")], flags=re.S)).strip() for p in parts]
    core = [i for i, n in enumerate(names) if i and n.startswith(_CORE)]
    if "先看這裡" not in names[1:]:       # 週日綜合沒有核心段落:每一段都是主菜
        return html
    if not core or len(parts) - core[-1] < 4 or "data-core" in html:
        return html
    cut = core[-1] + 1
    rows = []
    for name, part in zip(names[cut:], parts[cut:]):
        count = len(re.findall(r"\bdata-item\b", part))
        rows.append(f"{re.split(r'[（(]| Top ', name)[0].strip()}{f' {count} 則' if count > 1 else ''}")
    first = sum(_minutes(p) for n, p in zip(names[1:], parts[1:]) if n.startswith("先看這裡"))
    middle, rest = sum(map(_minutes, parts[1:cut])), sum(map(_minutes, parts[cut:]))
    times = f"重點約 {max(1, round(first))} 分　核心約 {max(1, round(middle))} 分　全部約 {round(middle + rest)} 分"
    parts[cut] = (f'<div data-core="1" style="margin:44px 0 0;padding:14px 0;border-top:3px double {NAVY};border-bottom:3px double {NAVY};">'
                  f'<div style="font-size:17px;font-weight:700;line-height:1.5;color:{NAVY};">核心到這裡</div>'
                  f'<div style="font-size:15px;line-height:1.7;color:{INK};">以下約 {max(1, round(rest))} 分，挑想看的讀：{"、".join(rows)}。</div></div>') + parts[cut]
    return "".join(parts).replace("</h1>", f'</h1><div style="font-size:13px;line-height:1.6;color:{SUB};">{times}</div>', 1)
