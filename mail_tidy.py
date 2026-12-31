"""寄出前最後的整理:只省標籤與樣式,看得到的字、連結與畫面不變(2026-12-28)。

12/28 的信套上手機版型後 96KB,多一集 Podcast、兩則類股、一張三種情況表就約 101KB,Gmail 會把信末剪掉。
每天都做的:相鄰同款小表併成一張、整列或整張表都一樣的樣式只寫一次、程式自己用的記號不寄出去。
超過 `BUDGET` 那天才做的:省略 HTML 規格允許省略的結尾標籤(`</td>`、`</tr>`、`</li>`、`</p>`),由收信端補回。
"""
from __future__ import annotations

import re

from email_inline import Node

BUDGET = 97_000      # Gmail 約 102KB 剪信;留給寄信時才加上的部分
_LIFT = ("font-size", "line-height", "font-weight", "color", "text-align", "white-space")
_MARKS = ("data-item", "data-core", "data-chart", "data-mobile-layout")
_BLOCK = "address|article|blockquote|div|dl|h[1-6]|hr|ol|p|table|ul"


def _lift(node: Node) -> None:
    """每一格都寫的同一個樣式,移到那一列、那張表寫一次。有表頭的表不動:瀏覽器給 th 的預設會蓋掉繼承。"""
    kids = node.tags()
    for kid in kids:
        _lift(kid)
    if node.name not in ("tr", "table") or len(kids) < 2 or any(isinstance(k, str) and k.strip() for k in node.kids):
        return
    if any(c.name == "th" for c in [*kids, *(c for r in kids for c in r.tags())]):
        return
    if node.name == "tr" and all(k.css.get("vertical-align") == "top" for k in kids):
        node.attrs["valign"] = "top"
        for kid in kids:
            del kid.css["vertical-align"]
    for name in _LIFT:
        values = {kid.css.get(name) for kid in kids}
        if len(values) == 1 and None not in values:
            node.css[name] = values.pop()
            for kid in kids:
                del kid.css[name]


def _merge(cell: Node) -> None:
    """相鄰、欄寬與樣式都相同的單列小表併成一張。"""
    def single(node) -> bool:
        return isinstance(node, Node) and node.name == "table" and len(node.tags()) == 1 and node.tags()[0].name == "tr"

    def shape(node: Node) -> tuple:
        return node.css, node.attrs, [k.attrs for k in node.tags()[0].tags()]
    out: list = []
    last = None      # 併進去的那張已經不只一列,形狀要記下來
    for kid in cell.kids:
        now = shape(kid) if single(kid) and kid.attrs.get("role") == "presentation" else None
        if now and now == last:
            out[-1].kids += kid.kids
        else:
            out.append(kid)
        last = now
    cell.kids = out


def _bare_row(row) -> bool:
    return isinstance(row, Node) and row.name == "tr" and not row.text().strip() and not row.all("img")


def run(root: Node, cell: Node) -> None:
    """標籤樹上的整理。信末那條沒有字的灰底是舊頁尾留下的空列。"""
    _merge(cell)
    _lift(cell)
    for node in root.all():
        for mark in _MARKS:
            node.attrs.pop(mark, None)
        if node.name == "table":
            node.kids = [kid for kid in node.kids if not _bare_row(kid)]


def _plain(html: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", html))


#: 常用的顏色換成三碼寫法,肉眼看不出差別(每通道最多差 12/255),一封信省約 2KB,圖與兩欄才放得下(2026-12-31)
_SHORT = {"#5b6675": "#567", "#c5ced8": "#ccd", "#12305a": "#136", "#16202e": "#123", "#b4232a": "#b22", "#1c7a4a": "#174", "#8a5200": "#850", "#9aa7b5": "#9ab"}
_COLOUR = re.compile(rf"(?<=[: ])(?:{'|'.join(_SHORT)})(?=[;\" >])")


def fit(html: str) -> str:
    """超過 `BUDGET` 才縮短顏色、省略結尾標籤;後面必須接規格允許的標籤才省,字有任何不同就用原本的。"""
    if len(html.encode("utf-8")) <= BUDGET:
        return html
    out = re.sub(r"<[^>]*>", lambda tag: _COLOUR.sub(lambda m: _SHORT[m[0]], tag[0]), html)
    out = re.sub(r"</(?:td|th)>(?=\s*<(?:td|th|/tr)\b)", "", out)
    out = re.sub(r"</tr>(?=\s*<(?:tr\b|/table))", "", out)
    out = re.sub(r"</li>(?=\s*<(?:li\b|/[uo]l))", "", out)
    out = re.sub(rf"</p>(?=\s*<(?:(?:{_BLOCK})\b|/(?:div|td)\b))", "", out)
    return out if _plain(out) == _plain(html) else html
