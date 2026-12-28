"""寄出前最後的整理:字級、行高、顏色收斂到一張規格表(2026-12-28 第五輪版面研究)。

規格:字級 13 註記、15 表格與說明、17 內文與小標、19 新聞標題、22 段落名與大標;行高 1.4、1.5、1.7;
顏色每色一個工作:內文、說明、深藍=結構、琥珀=提醒、紅綠=漲跌、一種細線、淺藍與米色兩種底。文字與順序不變。
"""
from __future__ import annotations

import re

from brief_theme import DOWN, INK, LINE, NAVY, UP
from email_inline import Node

NOTE_PX, TABLE_PX, BODY_PX, ITEM_PX, HEAD_PX = 13, 15, 17, 19, 22
AMBER, TINT, WARM = "#8a5200", "#edf3fa", "#fcf4e6"
_LEVELS = (NOTE_PX, TABLE_PX, BODY_PX, ITEM_PX, HEAD_PX)
_SAME = {"#3a4657": INK, "#c3d2e4": LINE, "#e6cfa3": LINE, "#dde5ee": TINT, "#2f6fb5": NAVY, "#c93a42": UP, "#26864f": DOWN,
         "#7a8797": LINE, "#dfe6ee": LINE, "#f5f7fa": TINT}


def _snap(cell: Node) -> None:
    """規格以外的字級、行高與顏色換成最接近的一級;新區塊寫了別的數字也不會多出一種樣子。"""
    for node in cell.all():
        size, leading = node.css.get("font-size", ""), node.css.get("line-height", "")
        if size.endswith("px") and float(size[:-2]) >= 10:
            node.css["font-size"] = f"{min(_LEVELS, key=lambda v: (abs(v - float(size[:-2])), -v))}px"
        if re.fullmatch(r"\d(\.\d+)?", leading):
            node.css["line-height"] = "1.4" if float(leading) <= 1.45 else "1.5" if float(leading) < 1.6 else "1.7"
        for key, value in node.css.items():
            node.css[key] = re.sub(r"#[0-9a-f]{6}", lambda m: _SAME.get(m[0], m[0]), value)


def _minus(cell: Node) -> None:
    """表格裡的負號改成和加號一樣寬的「−」:色弱的讀者分不出紅綠,只能看正負號。"""
    for table in cell.all("table"):
        for spot in [c for c in table.all("td", "b", "div", "span") if c.kids and isinstance(c.kids[0], str)]:
            spot.kids[0] = re.sub(r"^-(?=\d)", "−", spot.kids[0])


def run(cell: Node) -> None:
    _snap(cell)
    _minus(cell)
