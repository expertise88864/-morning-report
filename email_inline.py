"""信件樣式全部寫在行內,靠繼承省大小(2026-12-28 使用者:手機 Gmail 上不好閱讀)。

Gmail 在幾種情況會拿掉整個 `<style>`(iPhone 上用非 Google 帳號開信、展開被剪的信、列印);原本的段距與連結顏色
都放在裡面,拿掉後段落黏在一起、標題變成藍色。這裡只留行內樣式:和外層相同、會自動繼承的就不再寫一次。
`parse` 與 `dump` 也給 `mail_design` 用。標籤沒有成對就丟 ValueError,由呼叫端寄原本的版本。
"""
from __future__ import annotations

import re

_TOKEN = re.compile(r"""<!--.*?-->|<!doctype[^>]*>|<(style|script)\b[^>]*>.*?</\1\s*>|<(/?)([A-Za-z][A-Za-z0-9]*)((?:"[^"]*"|'[^']*'|[^'">])*)>""", re.S | re.I)
_ATTR = re.compile(r"""\s*([^\s=/>]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
_VOID = frozenset("br img hr meta link input col wbr".split())
_INHERIT = frozenset({"color", "font-size", "line-height", "font-weight", "font-variant-numeric", "font-family", "text-align",
                      "white-space", "text-autospace", "letter-spacing", "border-collapse"})
_BOLD = {"font-size", "font-weight"}
#: 瀏覽器對這些標籤有自己的預設值,不會沿用外層的
_OWN = {"a": {"color"}, "b": {"font-weight"}, "strong": {"font-weight"}, "h1": _BOLD, "h2": _BOLD, "h3": _BOLD, "h4": _BOLD,
        "th": {"font-weight", "text-align"}, "small": {"font-size"}, "table": {"border-collapse"}}
#: 有些閱讀環境的表格不沿用外層的字級與顏色:最外層以外的表格自己寫一次,裡面的格子再沿用
_TABLE = ("font-size", "line-height", "color")
_BARE = re.compile(r"[^\s\"'=<>`&]+")
_WEIGHT = {"normal": "400", "bold": "700", "600": "700"}
_ZERO = re.compile(r"(?<![\w.])0px\b")


class Node:
    """一個標籤:名稱、屬性、樣式與內容(文字或標籤)。"""
    __slots__ = ("name", "attrs", "css", "kids")

    def __init__(self, name: str, css=None, kids=(), **attrs):
        self.name, self.attrs, self.kids = name, {k.rstrip("_").replace("_", "-"): v for k, v in attrs.items()}, list(kids)
        self.css = declarations(css) if isinstance(css, str) else dict(css or {})

    def tags(self) -> list:
        return [k for k in self.kids if isinstance(k, Node)]

    def all(self, *names: str) -> list:
        out = []
        for kid in self.tags():
            out += ([kid] if not names or kid.name in names else []) + kid.all(*names)
        return out

    def text(self) -> str:
        return "".join(k.text() if isinstance(k, Node) else "" if k.startswith("<") else k for k in self.kids)


def declarations(css: str) -> dict:
    out: dict = {}
    for part in re.split(r";(?![^()]*\))", css.replace("&quot;", "'")):
        name, sep, value = part.partition(":")
        if sep and value.strip():
            name = name.strip().lower()
            out.pop(name, None)
            value = _ZERO.sub("0", value.strip())
            out[name] = _WEIGHT.get(value, value) if name == "font-weight" else value
    for side, at in (("margin-top", 0), ("margin-bottom", 2)):      # `margin:0 0 8px;margin-top:4px` 併成一個
        if side in out and "margin" in out and list(out).index(side) > list(out).index("margin"):
            box = out["margin"].split()
            box = {1: box * 4, 2: box * 2, 3: [*box, box[1] if len(box) > 1 else "0"]}.get(len(box), box)
            box[at] = out.pop(side)
            out["margin"] = " ".join(box[:3] if box[1] == box[3] else box)
    return out


def parse(html: str) -> Node:
    root, at = Node(""), 0
    stack = [root]
    for tag in _TOKEN.finditer(html):
        if tag.start() > at:
            stack[-1].kids.append(html[at:tag.start()])
        at = tag.end()
        if not tag[3]:                       # 註解、樣式表與文件宣告照原樣
            stack[-1].kids.append(tag[0])
            continue
        name = tag[3].lower()
        if stack[-1].name == "li" and (name == "li" and not tag[2] or tag[2] and name in ("ul", "ol")):
            stack.pop()                      # `</li>` 可以省略
        if tag[2]:
            if stack[-1].name != name:
                raise ValueError(f"unbalanced:{name} in {stack[-1].name}")
            stack.pop()
            continue
        node = Node(name)
        for key, value in _ATTR.findall(tag[4]):
            value = value[1:-1] if value[:1] in "\"'" else value
            if key.lower() == "style":
                node.css = declarations(value)
            elif key.lower() != "class":
                node.attrs[key.lower()] = value
        stack[-1].kids.append(node)
        if name not in _VOID:
            stack.append(node)
    if len(stack) != 1:
        raise ValueError(f"unclosed:{stack[-1].name}")
    root.kids.append(html[at:])
    return root


def _quote(value: str) -> str:
    return value if _BARE.fullmatch(value) and not value.endswith("/") else f"'{value}'" if '"' in value else f'"{value}"'


def dump(node, around=None, tables: int = 0) -> str:
    """寫回 HTML;和外層相同的樣式不寫。"""
    if not isinstance(node, Node):
        return node
    around = {k: v for k, v in (around or {"font-weight": "400"}).items() if k not in _OWN.get(node.name, ())}
    css = dict(node.css)
    if node.name == "table":
        tables += 1
        if tables > 2:                       # 前兩層是整封信的外框
            css = {**{k: around.pop(k) for k in _TABLE if k in around}, **css}
    inside = {**around, **{k: v for k, v in css.items() if k in _INHERIT}}
    body = "".join(dump(k, inside, tables) for k in node.kids)
    if not node.name:
        return body
    style = ";".join(f"{k}:{v}" for k, v in css.items() if k not in _INHERIT or around.get(k) != v)
    attrs = "".join(f" {k}={_quote(str(v))}" if str(v) else f" {k}" for k, v in node.attrs.items())
    return (f"<{node.name}{attrs}" + (f" style={_quote(style)}" if style else "") + ">"
            + ("" if node.name in _VOID else f"{body}</{node.name}>"))


def apply(html: str) -> str:
    """樣式表拿掉、每個標籤只留需要的行內樣式;文字、網址與順序不變。"""
    return dump(parse(re.sub(r"<style\b[^>]*>.*?</style\s*>", "", html, flags=re.S | re.I)))
