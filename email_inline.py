"""信件樣式全部寫在行內,靠繼承省大小(2026-12-28 使用者:手機 Gmail 上不好閱讀)。

Gmail 在幾種情況會拿掉整個 `<style>`(iPhone 上用非 Google 帳號開信、展開被剪的信、列印);原本的段距與連結顏色
都放在裡面,拿掉後段落黏在一起、標題變成藍色。這裡只留行內樣式:和外層相同、會自動繼承的就不再寫一次。
只改 `style`、`class` 與可省略的引號,不碰文字、網址與標籤順序;標籤沒有成對時放棄,由呼叫端用舊的做法。
"""
from __future__ import annotations

import re

_SKIP = re.compile(r"<!--.*?-->|<(style|script|title|pre|textarea)\b[^>]*>.*?</\1\s*>", re.S | re.I)
_TAG = re.compile(r"""<(/?)([A-Za-z][A-Za-z0-9]*)((?:"[^"]*"|'[^']*'|[^'">])*)>""")
_ATTR = re.compile(r"""\s+([^\s=/>]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
_VOID = frozenset("br img hr meta link input col wbr".split())
_INHERIT = frozenset({"color", "font-size", "line-height", "font-weight", "font-variant-numeric", "font-family", "text-align",
                      "white-space", "text-autospace", "letter-spacing", "border-collapse"})
#: 瀏覽器對這些標籤有自己的預設值,不會沿用外層的
_OWN = {"a": {"color"}, "b": {"font-weight"}, "strong": {"font-weight"}, "h1": {"font-size", "font-weight"}, "h2": {"font-size", "font-weight"},
        "h3": {"font-size", "font-weight"}, "h4": {"font-size", "font-weight"}, "th": {"font-weight", "text-align"}, "small": {"font-size"},
        # 有些閱讀環境的表格不沿用外層的字級與顏色:表格自己寫一次,裡面的格子再沿用
        "table": {"color", "font-size", "line-height", "font-weight", "text-align"}}
_RESET = {"font-size": "17px", "line-height": "1.7", "color": "#16202e"}
_BARE = re.compile(r"[^\s\"'=<>`&]+")
_WEIGHT = {"normal": "400", "bold": "700"}
_ZERO = re.compile(r"(?<![\w.])0px\b")


def _declarations(css: str) -> dict:
    out: dict = {}
    for part in re.split(r";(?![^()]*\))", css.replace("&quot;", "'")):
        name, sep, value = part.partition(":")
        if sep and value.strip():
            name = name.strip().lower()
            out.pop(name, None)
            value = _ZERO.sub("0", value.strip())
            out[name] = _WEIGHT.get(value, value) if name == "font-weight" else value
    return _margins(out)


def _margins(css: dict) -> dict:
    """`margin:0 0 8px;margin-top:4px` 併成一個。"""
    for side, at in (("margin-top", 0), ("margin-bottom", 2)):
        if side in css and "margin" in css and list(css).index(side) > list(css).index("margin"):
            box = css["margin"].split()
            box = {1: box * 4, 2: box * 2, 3: [*box, box[-2]] if len(box) == 3 else box}.get(len(box), box)
            box[at] = css.pop(side)
            css["margin"] = " ".join(box[:3] if box[1] == box[3] else box)
    return css


def _quote(value: str) -> str:
    return value if _BARE.fullmatch(value) and not value.endswith("/") else f'"{value}"' if '"' not in value else f"'{value}'"


def apply(html: str) -> str:
    """回全部寫在行內的版本;標籤不成對就丟出 ValueError。"""
    html = re.sub(r"<style\b[^>]*>.*?</style\s*>", "", html, flags=re.S | re.I)
    kept: list[str] = []

    def hold(match):
        kept.append(match[0])
        return f"\x00{len(kept) - 1}\x00"
    html = _SKIP.sub(hold, html)
    stack: list[tuple[str, dict]] = [("", {"font-weight": "400"})]
    out, at = [], 0
    for tag in _TAG.finditer(html):
        out.append(html[at:tag.start()])
        at, name = tag.end(), tag[2].lower()
        if (name == "li" and not tag[1] or tag[1] and name in ("ul", "ol")) and stack[-1][0] == "li":
            stack.pop()                  # `</li>` 可以省略(精簡時會拿掉)
        if tag[1]:
            if stack[-1][0] != name:
                raise ValueError(f"unbalanced:{name} in {stack[-1][0]} at {tag.start()}")
            stack.pop()
            out.append(tag[0])
            continue
        attrs = [(m[1].lower(), (m[2] or "").strip("\"'") if m[2] else None) for m in _ATTR.finditer(tag[3])]
        css = _declarations(next((v for k, v in attrs if k == "style" and v), ""))
        around = {k: v for k, v in stack[-1][1].items() if k not in _OWN.get(name, ())}
        if name == "table":              # 表格重寫外層的字級、行高與顏色,格子才沿用得到
            for key, value in _RESET.items():
                css.setdefault(key, stack[-1][1].get(key, value))
        inside = {**around, **{k: v for k, v in css.items() if k in _INHERIT}}
        css = {k: v for k, v in css.items() if k not in _INHERIT or around.get(k) != v}
        style = ";".join(f"{k}:{v}" for k, v in css.items())
        text = "".join(f" {k}" if v is None else f" {k}={_quote(v)}" for k, v in attrs if k not in ("style", "class"))
        out.append(f"<{name}{text}" + (f" style={_quote(style)}" if style else "") + ">")
        if name not in _VOID and not tag[3].rstrip().endswith("/"):
            stack.append((name, inside))
    if len(stack) != 1:
        raise ValueError(f"unclosed:{stack[-1][0]}")
    return re.sub("\x00(\\d+)\x00", lambda m: kept[int(m[1])], "".join(out) + html[at:])
