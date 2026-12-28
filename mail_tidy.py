"""寄出前最後的整理:字級、行高、顏色收斂到一張規格表,重複的樣式只寫一次(2026-12-28 第五輪版面研究)。

規格:字級 13 註記、15 表格與說明、17 內文與小標、19 新聞標題、22 段落名與大標;行高 1.4、1.5、1.7;
顏色每色一個工作:內文、說明、深藍=結構、琥珀=提醒、紅綠=漲跌、一種細線、淺藍與米色兩種底。文字與順序不變。
"""
from __future__ import annotations

import re

from brief_theme import DOWN, INK, LINE, NAVY, UP
from email_inline import Node

NOTE_PX, TABLE_PX, BODY_PX, ITEM_PX, HEAD_PX = 13, 15, 17, 19, 22
TINT, WARM = "#edf3fa", "#fcf4e6"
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


_LIFT = ("font-size", "line-height", "font-weight", "color", "text-align", "white-space")


def _lift(node: Node) -> None:
    """每一格都寫的同一個樣式移到那一列、那張表寫一次;畫面不變,只省大小。"""
    for kid in node.tags():
        _lift(kid)
    kids = node.tags()
    if node.name not in ("tr", "table") or len(kids) < 2 or len(kids) != len([k for k in node.kids if isinstance(k, Node) or k.strip()]):
        return
    if any(k.name == "th" for k in kids) or node.name == "table" and any(c.name == "th" for r in kids for c in r.tags()):
        return
    if node.name == "tr" and all(k.css.get("vertical-align") == "top" for k in kids):
        node.attrs["valign"] = "top"
        for k in kids:
            del k.css["vertical-align"]
    for name in _LIFT:
        values = {k.css.get(name) for k in kids}
        if len(values) == 1 and None not in values:
            node.css[name] = values.pop()
            for k in kids:
                del k.css[name]


def _merge(cell: Node) -> None:
    """相鄰、樣子相同的單列小表併成一張表。"""
    def plain(node) -> bool:
        return isinstance(node, Node) and node.name == "table" and node.attrs.get("role") == "presentation" and all(r.name == "tr" for r in node.tags())

    def shape(node: Node) -> tuple:
        first = node.tags()[0].tags()
        return node.css, node.attrs, len(first), first[0].attrs
    out: list = []
    for kid in cell.kids:
        if plain(kid) and out and plain(out[-1]) and len(kid.tags()) == 1 and shape(kid) == shape(out[-1]):
            out[-1].kids += kid.kids
        else:
            out.append(kid)
    cell.kids = out


def _minus(cell: Node) -> None:
    """表格裡的負號改成和加號一樣寬的「−」:色弱的讀者分不出紅綠,只能看正負號。"""
    for table in cell.all("table"):
        for spot in [c for c in table.all("td", "b", "div", "span") if c.kids and isinstance(c.kids[0], str)]:
            spot.kids[0] = re.sub(r"^-(?=\d)", "−", spot.kids[0])


def run(root: Node, cell: Node) -> None:
    _merge(cell)
    _minus(cell)
    _snap(cell)
    _lift(cell)
    for frame in root.all("table"):                 # 信末沒有字的灰條
        frame.kids = [r for r in frame.kids if not (isinstance(r, Node) and r.name == "tr" and not r.text().strip() and len(r.all()) == 1)]
