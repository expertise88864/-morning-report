"""寄出去的那一份套上手機閱讀版型(2026-12-28 使用者:「在手機gmail上不好閱讀…前端UIUX全面優化」)。

各區塊的渲染函式照舊,存檔與跨日回顧看到的也照舊;這裡只在寄出前把整封信讀成標籤樹,重排層次:
段落標題是粗線下整條淺底;判斷的小標併進句首,底色只留給結論與看錯的條件;新聞是標題、內文、貼著內文的來源。
文字只搬幾種:先看這裡表格下的計算說明移到「今天的判斷」後面;各段頭條的標題在先看這裡末尾多列一次;
Podcast 集名移到該集最後;清單標題尾巴的分類與發布時間移到媒體那一行。表格重排在 `mail_tables`。
認不得的區塊保持原樣;整封信套不上時回原信 —— 晨報不可斷。
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import re

from brief_blocks import name_only
from brief_theme import DOWN, FONT, INK, LINE, NAVY, SUB, UP
from email_inline import Node, dump, parse
import mail_figures
import mail_spec
import mail_tables
from mail_spec import AMBER, HEAD_PX, ITEM_PX, TINT, WARM
import mail_tidy
import mail_wayfinding
import mail_wide
import reading_guide

_NEWS = {"世界大事": "世界", "科技": "科技", "其他類股": "類股", "台灣": "台灣"}
P = "margin:0 0 18px"
NOTE = f"font-size:13px;color:{SUB}"
LONG_NOTE = f"font-size:15px;color:{SUB}"
CARD = f"margin:0 0 18px;padding:12px;background:{TINT};border:1px solid {LINE};border-radius:8px"
WARN = f"margin:24px 0 0;padding:12px;background:{WARM};border:1px solid {LINE};border-radius:8px"
ITEM = f"margin:0 0 24px;padding:0 0 18px;border-bottom:1px solid {LINE}"
TAG = f"padding:2px 8px;background:{TINT};border-radius:4px;font-size:13px;color:{NAVY}"


# ---------- 認出是哪一種區塊 ----------

def _px(node: Node) -> str:
    return node.css.get("font-size", "")


def _heavy(node: Node) -> bool:
    return node.css.get("font-weight") == "700"


def _long(node: Node) -> int:
    return len(re.sub(r"\s", "", node.text()))


def _is_meta(node: Node) -> bool:
    return _px(node) == "13px" and node.text().lstrip().startswith(("把握", "來源"))


# ---------- 小元件 ----------

def _p(kids, css: str = P) -> Node:
    """一段。句號後面多出來的半形空白(兩段併成一段時留下的)拿掉。"""
    return Node("p", css, [re.sub(r"(?<=[。！？]) (?=\S)", "", k) if isinstance(k, str) else k for k in kids])


def _h4(text, color: str = NAVY, margin: str = "24px 0 6px") -> Node:
    return Node("h4", f"margin:{margin};color:{color}", text if isinstance(text, list) else [text])


def _bold(kids, color: str = "") -> Node:
    return Node("b", {"color": color} if color else {}, kids)


def _note(kids, css: str = "margin:6px 0 0") -> Node:
    node = Node("div", css, kids)
    node.css.update(Node("div", LONG_NOTE if _long(node) > 75 else NOTE).css)
    return node


_MOVE = re.compile(r"([漲跌]\s?)(\d[\d.,]*%)|(?<![\w.%])([+-]\d[\d.,]*%)|(?<![\d.])(\d[\d.,]*%)(?=\s?([漲跌])幅)")
_AND = re.compile(r"\s?[與和及、]\s?(\d[\d.,]*%)(?!\s?[漲跌])")      # 「分別漲 3.26% 與 2.18%」的第二個數字


def _colour(kids: list) -> list:
    """「跌 0.78%」「+2.1%」的數字加粗上色;連結與已經加粗的字不動,零不上色。"""
    out: list = []
    for kid in kids:
        if isinstance(kid, Node):
            out.append(kid)
            continue
        at = 0
        for m in _MOVE.finditer(kid):
            number = m[2] or m[3] or m[4]
            if not float(re.sub(r"[+%,-]", "", number) or 0):
                continue
            down = (m[1] or m[5] or number)[0] in "跌-"
            out += [kid[at:m.start()] + (m[1] or ""), _bold([number], DOWN if down else UP)]
            at = m.end()
            if m[1] and (more := _AND.match(kid, at)):
                out += [kid[at:more.start(1)], _bold([more[1]], DOWN if down else UP)]
                at = more.end()
        out.append(kid[at:])
    return [k for k in out if k != ""]


def _first_sentence(node: Node, limit: int = 72):
    """第一段的第一句夠短就回 (第一句, 剩下的);不然回 (None, 原段)。"""
    if node.kids and isinstance(node.kids[0], str):
        head = re.match(r"[^。]+。", node.kids[0])
        if head and len(head[0]) <= limit:
            rest = [node.kids[0][head.end():], *node.kids[1:]]
            return head[0], [k for k in rest if k != ""]
    return None, node.kids


# ---------- 各種區塊 ----------

_UNIT = {"Podcast": "集", "醫學": "篇"}


def _size(name: str, blocks: list) -> str:
    """段名旁邊寫「7 則・約 5 分」;核心段落信頭已經寫過,週日的敘述段落沒有則數,只寫時間。"""
    if name.startswith(reading_guide._CORE):
        return ""
    count = sum(1 for b in blocks if b.attrs.get("data-item")) or sum(1 for b in blocks for i in (b.tags() if b.name == "ul" else []) if i.attrs.get("data-item"))
    if name.startswith("敘事變化"):                        # 每一條都是一則;模型有時漏標其中一條(2027-01-01 寫 2 則、列了 3 則)
        count = sum(k.name == "li" for b in blocks if b.name == "ul" for k in b.tags()) or count
    elif name.startswith("Podcast"):
        count = sum(1 for b in blocks if "border-bottom" in b.css)
    elif name.startswith(("在地", "醫學")):
        count = sum(len(b.all("a")) for b in blocks)
    unit = next((u for k, u in _UNIT.items() if name.startswith(k)), "則")
    minutes = round(sum(reading_guide._minutes(dump(b)) for b in blocks))
    return "・".join([f"{count} {unit}"] * (count > 1) + [f"約 {minutes} 分"] * (minutes > 1))


def _heading(node: Node, size: str = "") -> Node:
    """標題是粗線下整條淺底,每一段同一個樣子;旁邊小字寫幾則、多久。"""
    aside = [k for k in node.tags() if k.name == "span"]
    name = [k for k in node.kids if k not in aside]
    out = Node("h2", f"margin:48px 0 18px;padding:6px 12px;border-top:4px solid {NAVY};background:{TINT};font-size:22px;line-height:1.4;color:{NAVY}",
               name)
    if size:
        out.kids += ["　", Node("small", f"font-size:13px;font-weight:400;color:{SUB}", [size])]
    if aside:
        out.kids += [Node("small", f"display:block;font-size:13px;font-weight:400;color:{SUB}", aside[0].kids)]
    return out


def _meta(node: Node) -> Node:
    """把握與來源:連結之間留空,手指點得準;把握低的要看得出來。"""
    kids: list = []
    for i, kid in enumerate(node.kids):
        if isinstance(kid, str):
            kid = re.sub(r"^ | $" if i else r"(?<=.) $", "　", kid)      # 沒有連結的媒體名連著空格,一樣要放寬
            low = re.match(r"把握：(低[^　]*)", kid)
            kids += ["把握：", _bold([low[1]], AMBER), kid[low.end():]] if low else [kid]
        else:
            kids.append(Node("a", f"color:{SUB}", kid.kids, href=kid.attrs.get("href", "")) if kid.name == "a" else kid)
    return Node("div", NOTE, kids)


def _story(node: Node, lead: bool, number: int = 0) -> Node:
    """一則新聞:類別、編號與標題、內文、接下來看、把握與來源。內文只有一種黑:調淡的段落會被當成可以跳過。"""
    out = []
    tags = node.tags()
    for i, kid in enumerate(tags):
        if _is_meta(kid):
            out.append(_meta(kid))
        elif _px(kid) == "13px":
            before = any(_heavy(k) for k in tags[i + 1:])
            out.append(Node("div", f"font-size:13px;font-weight:700;color:{NAVY}"
                            if before and _long(kid) <= 14 else f"margin:0 0 6px;{NOTE}", kid.kids))
        elif _heavy(kid):
            out.append(Node("h3", f"margin:0 0 6px;font-size:{HEAD_PX if lead else ITEM_PX}px;line-height:1.4;color:{INK}", [f"{number}. "] * bool(number) + kid.kids))
        else:
            first = kid.tags()[0] if kid.tags() and kid.kids and kid.kids[0] is kid.tags()[0] else None
            watch = first is not None and first.name in ("b", "strong") and first.text().strip() == "接下來看"
            if watch:
                first.css = {"color": NAVY}
            out.append(_p(kid.kids))
    return Node("div", ITEM, _near(out), data_item="1")


def _near(out: list) -> list:
    """把握與來源靠近它說明的那一段:同一則的東西近,不同則的遠。"""
    for this, following in zip(out, out[1:]):
        if this.name == "p" and following.name == "div" and following.text().startswith(("把握", "來源")):
            this.css["margin"] = "0 0 6px"
    return out


def _labelled(node: Node):
    """「小標+幾段」回 (小標, [段落]);不是這種區塊回 ("", [])。"""
    kids = node.tags()
    if node.name == "div" and len(kids) > 1 and _heavy(kids[0]) and kids[0].css.get("color") == NAVY and _px(kids[0]) == "15px":
        return kids[0].text().strip(), kids[1:]
    return "", []


def _argument(node: Node, item: bool) -> Node:
    """一則判斷或深度解讀。"""
    out = []
    for kid in node.tags():
        name, rows = _labelled(kid)
        if rows and any(r.all("table", "ul", "br") or r.name == "table" for r in rows[:1]):
            out += [_h4(name), *rows]               # 小標下面是表格或清單,不能接在句首
        elif name == "看錯的條件":
            first, *more = rows
            out.append(Node("div", WARN, [_p([_bold([name], AMBER), "　", *first.kids], "margin:0;font-weight:700"), *(_p(r.kids, "margin:0;font-weight:700") for r in more)]))
        elif name and name != "為什麼重要":
            first, *more = rows
            paint = _colour if name == "市場反映了多少" else list
            begin = "margin:0 0 18px" if not out or out[-1].name == "h3" else "margin:24px 0 18px"
            out += [_p([_bold([name], AMBER if name in ("另一種可能", "反面證據") else NAVY), "　", *paint(first.kids)], begin), *(_p(paint(r.kids)) for r in more)]
        elif name:
            point, rest = _first_sentence(rows[0]) if name == "為什麼重要" else (None, rows[0].kids)
            out.append(Node("div", CARD, [_p([_bold([name], NAVY), "　", point], "margin:0")]) if point else _p([_bold([name], NAVY), "　", *rest], "margin:24px 0 18px"))
            out += [_p(kids) for kids in ([rest] if rest and point else []) + [r.kids for r in rows[1:]]]
        elif _heavy(kid):
            out.append(Node("h3", f"margin:0 0 12px;font-size:{HEAD_PX}px;line-height:1.4;color:{INK}", kid.kids))
        else:
            out.append(_meta(kid) if _is_meta(kid) else kid)
    return Node("div", ITEM, _near(out), **({"data_item": "1"} if item else {}))


def _table(node: Node, big: bool = False, today: str = "") -> Node:
    """數字表:15px、等寬數字、每列一條細線;`big` 把第二欄放大(開盤預估),`today` 那一列加底色。"""
    rows = [r for r in node.all("tr")]
    wide = max((len(r.tags()) for r in rows), default=0) > 3
    node.attrs["cellpadding"] = "3" if wide else "5"
    node.css.update({"border-collapse": "collapse", "font-size": "15px", "line-height": "1.5", "font-variant-numeric": "tabular-nums"})
    for row in rows:
        cells = row.tags()
        if cells and cells[0].name == "td" and cells[0].attrs.get("colspan"):
            cells[0].css = {"background": TINT, "font-weight": "700", "color": NAVY}
        elif big and len(cells) > 1 and cells[1].name == "td":
            cells[1].css.update({"font-size": f"{HEAD_PX}px", "line-height": "1.4"})
            for name in cells[0].all("b"):
                name.css["font-size"] = "17px"
        if today and cells and cells[0].name == "td" and cells[0].text().startswith(f"{today}（"):    # 12/1 不可連 12/10 一起標
            row.css["background"] = TINT
    return node


#: 標題尾巴的分類(「- NBA - 籃球」「| 上市電子」):半形短橫或直線後 8 字內;全形「｜」只認運動分類,免得切到標題本身
_KIND = re.compile(r"\s*(?:(?:- ?|\|)\s*[\u4e00-\u9fffA-Z]{2,8}\s*|[｜│]\s*(?:籃球|棒球|網球|中華職棒|美國職籃|美國職棒)\s*)+$")


def _underlined(said: str) -> list:
    """媒體名加底線:和「來源:」同一種可以點的記號(2026-12-30 使用者同意);後面的時間與分類不加。"""
    name, gap, rest = said.partition("　")
    return [Node("u", None, [name]), gap + rest] if name.strip() else [said]


def _links(rows: list, media: bool = True) -> list:
    """一行一則的連結清單:標題 17px 一行,媒體與時間另起一行小字。文獻標題沒有媒體名,`media=False` 不拆。"""
    out = []
    for link in rows:
        text = link.text()
        m = re.match(r"(.+?)\s?(- (?:(?! - ).)+)$", text, re.S) if media else None
        title, said = (m[1], re.sub(r"（發布 (\d+/\d+ \d+:\d+) 台北）", r"　\1", m[2][2:])) if m else (text, "")
        kind = _KIND.search(title) if m else None
        if kind and len(title) - len(kind[0]) >= 8:
            title, said = title[:kind.start()], said + "　" + "・".join(x for x in re.split(r"\s*[-|｜│]\s*", kind[0]) if x.strip())
        kids = [title, Node("br"), Node("small", f"font-size:13px;color:{SUB}", _underlined(said))] if m else [text]
        out.append(Node("div", f"padding:6px 0;border-bottom:1px solid {LINE}",
                        [Node("a", f"color:{INK};text-decoration{':none' if m else '-color:#9aa7b5'}", kids, href=link.attrs["href"])] if link.attrs.get("href") else kids))
    return out


def _titles(blocks: list) -> list:
    """只有標題的日子(`headlines_only`):標題一行、媒體小字一行,和在地快訊同一種排法。"""
    out: list = []
    for block in blocks:
        for item in block.tags() if block.name == "ul" else []:
            links, said = item.all("a"), "".join(k if isinstance(k, str) else k.text() for k in item.kids if isinstance(k, str) or k.name != "a").strip()
            title = links[0].kids if links else []
            small = [Node("br"), Node("small", f"font-size:13px;color:{SUB}", _underlined(said))] if links and said else []
            out.append(Node("div", f"padding:6px 0;border-bottom:1px solid {LINE}",
                            [Node("a", f"color:{INK};text-decoration:none" if small else f"color:{INK}", [*title, *small], href=links[0].attrs["href"])] if links else item.kids))
        if block.name != "ul":
            out.append(block)
    return _close(out)


def _tag(kids: list) -> Node:
    return _h4(kids, NAVY, "18px 0 0")


# ---------- 各段 ----------

def _weather(node: Node) -> Node:
    tables = [k for k in node.tags() if k.name == "table"]
    node.css = Node("div", f"margin:12px 0 0;padding:12px 0 0;border-top:4px solid {NAVY}").css
    for row in tables[0].all("tr") if tables else []:
        cells = row.tags()
        if len(cells) > 1:
            cells[1].css["font-size"] = f"{ITEM_PX}px"
        for cell in cells:
            cell.css.pop("font-size", None) if cell is not cells[1 if len(cells) > 1 else 0] else None
    for kid in node.tags():
        links = kid.all("a")
        if kid.name == "div" and links and links[0].text().startswith("⚠"):
            kid.css = Node("div", f"{WARN};font-size:15px").css
            kid.css["margin"] = "6px 0"
            for link in links:
                link.css["color"] = AMBER
    return node


_WEAK = re.compile(r"直接[拿看用](?:昨收|夜盤)")      # 「平均誤差高於直接用昨收,點位只供參考」也要留在表格下


def _minute(blocks: list, later: list) -> list:
    """先看這裡。`later` 收走計算說明,放到「今天的判斷」之後。"""
    out, fix = [], ""
    for block in blocks:
        tables, text = block.all("table"), block.text().strip()
        if tables and block.name == "div" and block.tags()[0] is tables[0]:
            out.append(_table(tables[0], big=True))
            for kid in block.tags()[1:]:
                said = kid.text().strip()
                if not said:
                    continue
                if said.startswith("夜盤"):
                    out.append(_note(kid.kids))
                    continue
                later.append(_p(kid.kids, f"margin:0 0 12px;{LONG_NOTE}"))
                weak = "。".join(s for s in said.split("。") if _WEAK.search(s))
                if weak:                       # 輸給最簡單的猜法時,警語留在表格正下方
                    out.append(_note([f"{weak}。"]))
                    later[-1].kids = [k.replace(weak + "。", "") if isinstance(k, str) else k for k in later[-1].kids]
        elif block.attrs.get("data-block") == "conclusion":
            for i, kid in enumerate(block.tags()):
                if _heavy(kid):
                    out.append(Node("h3", f"margin:24px 0 12px;font-size:{HEAD_PX}px;line-height:1.4;color:{INK}", kid.kids))
                elif i == 1 and _px(kid) == "15px":
                    out.append(Node("div", CARD, [_p(_colour(kid.kids), "margin:0")]))
                else:
                    out.append(_meta(kid) if _is_meta(kid) else _p(_colour(kid.kids)))
        elif _heavy(block) and block.css.get("color") == NAVY and text in ("更正", "上次看錯了"):
            fix = text
        elif _heavy(block) and block.css.get("color") == NAVY:
            out.append(_h4(block.kids, NAVY, "24px 0 6px"))
        elif fix:                                  # 更正是一段話,不是一個大標題
            out.append(_p([_bold([fix], AMBER), "　", *block.kids], f"margin:0 0 18px;{LONG_NOTE}"))
            fix = ""
        elif (m := re.match(r"(\d)\.\s", text)) and block.tags() and block.tags()[0].name == "b":
            title, *rest = block.kids
            title.kids = [re.sub(r"^\d\.\s*", "", title.kids[0]) if isinstance(title.kids[0], str) else title.kids[0], *title.kids[1:]]
            out.append(_row(f"{m[1]}.", [title, Node("br"), *rest], "26", f"font-weight:700;color:{NAVY}"))
        else:
            out.append(_p(block.kids) if block.name == "div" and _px(block) == "17px" else block)
    return out


def _row(label: str, kids: list, width: str, css: str, gap: int = 12) -> Node:
    """左邊一個編號或類別,右邊一段字。"""
    return Node("table", "width:100%", [Node("tr", {}, [Node("td", {**Node("td", css).css, "padding": "0"}, [label], **({"width": width} if width else {})),
                                                          Node("td", f"padding:0 0 {gap}px 6px", kids)], valign="top")], role="presentation")


def _headlines(sections: list) -> list:
    """先看這裡末尾:世界、科技、類股、台灣各一行頭條標題。"""
    rows = []
    for name, _, blocks in sections:
        short = next((v for k, v in _NEWS.items() if name == k), "")
        titles = [("把握：低" in b.text(), name_only(k.text()), k) for b in blocks if short and b.attrs.get("data-item")
                  for k in b.tags() if _heavy(k) and _long(k) >= 8]
        if titles:      # 先避開把握低的,再避開只有公司名的;都一樣就用排最前面的
            title = min(titles, key=lambda t: t[:2])[2]
            rows.append(_row(short, [title.text()], "", f"width:2em;white-space:nowrap;font-weight:700;color:{NAVY}", 6))
    return [_h4("其他要聞", NAVY, "24px 0 6px"), *rows] if len(rows) > 1 else []


def _market(blocks: list) -> list:
    out, first = [], True
    for block in blocks:
        if block.name == "table":
            out.append(_table(block))
        elif block.attrs.get("data-core"):
            out.append(_band(block))
        elif _px(block) == "13px":
            out.append(_note(block.kids))
        elif block.name == "div" and _px(block) in ("16px", "17px"):
            watch = block.tags() and block.tags()[0].name == "b" and block.kids[0] is block.tags()[0]
            out.append(Node("div", CARD, [_p(_colour(block.kids), "margin:0")]) if first and not watch
                       else _p(block.kids if watch else _colour(block.kids), "margin:18px 0" if watch else P))
            first = False
        else:
            out.append(block)
    return out


def _band(node: Node) -> Node:
    title, *rest = node.tags()
    return Node("div", f"margin:48px 0 0;padding:12px;background:{TINT};border-top:4px solid {NAVY}",
                [Node("b", f"font-size:{HEAD_PX}px;line-height:1.4;color:{NAVY}", title.kids), *(Node("div", "font-size:15px", r.kids) for r in rest)], data_core="1")


def _news(name: str, blocks: list) -> list:
    """世界大事、科技、其他類股、台灣、敘事變化,以及其他由條列與段落組成的段落。"""
    out, notes, lead, number = [], [], name in ("世界大事", "科技"), 0
    many = sum(1 for b in blocks if b.attrs.get("data-item")) > 2
    for block in blocks:
        if block.name == "ul":
            items = block.tags()
            if all(not i.attrs.get("data-item") for i in items) and name != "敘事變化":
                rows = [_p(_deadline(i.kids), f"margin:0;padding:6px 0;border-bottom:1px solid {LINE}") for i in items]
                if name == "台灣" and not out and any(r.kids[0] != i.kids[0] for r, i in zip(rows, items)):
                    out.append(_h4("接下來盯什麼、盯多久", NAVY, "0"))
                out += rows
                continue
            for item in items:
                body, meta = (item.tags(), []) if item.attrs.get("data-item") else ([item], [])
                body, meta = [k for k in body if not _is_meta(k)], [k for k in body if _is_meta(k)]
                out.append(Node("div", ITEM,
                                _near([*(_p([_bold(k.kids)] if _heavy(k) else _topic(k.kids), P if meta else "margin:0") for k in body), *map(_meta, meta)]), data_item="1"))
        elif block.name == "p" and (kids := _deadline(block.kids)) is not block.kids:      # 觀察點沒寫成清單(12-31)
            out.append(_p(kids, f"margin:0;padding:6px 0;border-bottom:1px solid {LINE}"))
        elif block.attrs.get("data-item"):
            if out and out[-1].css.get("padding") == "6px 0":      # 觀察點清單與第一則新聞之間
                out[-1].css["margin"] = "0 0 24px"
            number += 1
            out.append(_story(block, lead and "把握：低" not in block.text(), number if many else 0))
            lead = False
        elif _px(block) == "13px" and block.text().startswith("※"):
            notes.append(_note(block.kids))
        elif block.name in ("h3", "h4"):           # 段落裡的分節要比段落名小
            out.append(_h4(block.kids))
        else:
            out.append(block)
    return _close(out) + notes


_WATCH = re.compile(r"(.*?)\s*[（(]觀察期[:：]\s*([^）)]*)[）)]\s*$", re.S)


def _deadline(kids: list) -> list:
    """「…（觀察期：5 天內）」的期限放到句首。"""
    m = _WATCH.match(kids[-1]) if kids and isinstance(kids[-1], str) else None
    return [_bold([m[2]], NAVY), "　", *kids[:-1], m[1]] if m else kids


def _topic(kids: list) -> list:
    """「油價｜昨日…」的主題加粗。"""
    m = re.match(r"\s*([^｜<]{2,12}｜)", kids[0]) if kids and isinstance(kids[0], str) else None
    return [_bold([m[1]], NAVY), kids[0][m.end():], *kids[1:]] if m else kids


def _close(blocks: list) -> list:
    """一段的最後一則不畫線:下一段的粗線就在下面。"""
    if blocks and "border-bottom" in blocks[-1].css:
        last = blocks[-1].css
        last.pop("border-bottom")
        last["margin"], last["padding"] = "0", f"{last.get('padding', '0').split()[0]} 0 0"      # 上方留白要在,不然會貼到前一則的線
    return blocks


def _podcast(blocks: list) -> list:
    out = []
    for block in blocks:
        kids = block.tags()
        if "border-bottom" not in block.css or len(kids) < 2:
            out.append(_note(block.kids, "margin:0 0 18px") if _px(block) == "13px" else block)
            continue
        show, _, episode = kids[0].text().partition("　")
        when = re.match(r"(.*?)\s*・\s*(\d+/\d+ 發布)\s*$", episode, re.S)
        episode, aired = (when[1], f"　{when[2]}") if when else (episode, "")
        rows = [Node("div", f"margin:0 0 6px;{NOTE}", [Node("b", TAG, [show]), aired]), Node("h3", f"margin:0 0 6px;font-size:{ITEM_PX}px;line-height:1.4;color:{INK}", kids[1].kids)]
        for kid in kids[2:]:
            if kid.name == "ul":
                kid.css = Node("ul", "margin:0 0 12px;padding-left:20px").css
                for item in kid.tags():
                    item.css = {"margin": "0 0 6px"}
            else:
                kid.css = {"margin": "0"}
                for b in kid.all("b"):
                    b.css = {"color": UP if "看多" in b.text() else DOWN if "看空" in b.text() else INK}
            rows.append(kid)
        if episode.strip():                        # 集名常有兩三行:重點先看到,集名放最後
            rows.append(_note([f"本集　{episode.strip()}"]))
        out.append(Node("div", ITEM, rows))
    return _close(out)


_BOOK = re.compile(r"\s*\(([^()]*運彩)\)\s*$")
_SCORE = re.compile(r"\s*(\d+/\d+ \d+:\d+)\s+(.+?)\s+(\d+:\d+)\s+(.+?)\s*$")


def _sports(blocks: list) -> list:
    out: list = []
    for box in (b for block in blocks for b in (block.tags() if block.css.get("background") else [block])):
        scores: list = []
        for i, kid in enumerate(box.tags()):
            m = _SCORE.match(kid.text()) if kid.name == "div" and len(kid.tags()) == 2 else None
            if m:                              # 比分四欄對齊:時間、客隊、比數、主隊
                won = [b.text() for b in kid.all("b")]
                team = [_bold([m[n]]) if m[n] in won else m[n] for n in (2, 4)]
                scores.append(Node("tr", f"border-bottom:1px solid {LINE}", [
                    Node("td", f"font-size:13px;color:{SUB}", [m[1]], width="13%"), Node("td", {}, [team[0]], align="right", width="35%"),
                    Node("td", {}, [_bold([m[3]])], align="center", width="17%"), Node("td", {}, [team[1]], width="35%")]))
                continue
            if scores:
                out.append(Node("table", "width:100%;font-size:15px;line-height:1.5;font-variant-numeric:tabular-nums;border-collapse:collapse", scores, cellpadding="5"))
                scores = []
            if i == 0 and kid.name == "b":
                books = {m[1] for k in box.tags() if (m := _BOOK.search(k.text()))}
                out.append(_h4(kid.kids))
                if len(books) == 1:            # 每一場都寫同一家運彩:移到小標下寫一次
                    out.append(Node("div", NOTE, [f"賭盤來源：{books.copy().pop()}"]))
                    for line in box.all("div"):
                        line.css.pop("margin-left", None)
                        line.kids = [_BOOK.sub("", k) if isinstance(k, str) else k for k in line.kids]
            elif kid.name == "ul":
                out += _links(kid.all("a"))
            elif kid.name == "span":
                out.append(Node("div", NOTE, [kid.text().strip("　 ")]))
            elif "dashed" in kid.css.get("border-bottom", ""):
                kid.css = Node("div", f"padding:6px 0;border-bottom:1px solid {LINE};font-size:15px").css
                out.append(kid)
            else:
                kid.css["margin"] = "12px 0 0"
                kid.css.update({"font-size": "15px", "line-height": "1.7"})
                out.append(kid)
        if scores:
            out.append(Node("table", "width:100%;font-size:15px;line-height:1.5;font-variant-numeric:tabular-nums;border-collapse:collapse", scores, cellpadding="5"))
    return _close(out)


def _local(blocks: list, media: bool = True) -> list:
    """在地快訊與醫學文獻:類別色標,下面一行一則。"""
    out: list = []
    for block in blocks:
        groups = [g for g in block.tags() if g.all("a")] if block.name == "div" and block.css.get("background") == "#ffffff" else []
        if not groups:
            out.append(block)
        for group in groups:
            rows, items = _links(group.all("a"), media), group.all("li")
            for row, item in zip(rows, items) if len(rows) == len(items) else ():      # 週日文獻:中文標題下的英文原題
                row.kids += [_note(d.kids, "margin:0") for d in item.tags() if d.name == "div"]
            out += [_tag(group.tags()[0].kids), *rows]
    return _close([b for b in out if b.name != "div" or _px(b) != "13px" or b.css.get("display")]) + [
        b for b in out if b.name == "div" and _px(b) == "13px" and not b.css.get("display")]


def _polymarket(blocks: list) -> list:
    out: list = []
    for block in blocks:
        tables = block.all("table")
        if not tables:
            out.append(block)
            continue
        for row in tables[0].all("tr"):
            name, odds = (row.tags() + [None, None])[:2]
            row.attrs["valign"] = "top"
            row.css = {"border-bottom": f"1px solid {LINE}"}
            name.css, name.attrs["width"] = {}, "45%"
            for link in name.all("a"):
                link.css = {"color": NAVY, "font-weight": "700"}
            if odds is not None:
                odds.css, odds.attrs["align"] = {}, "right"
                if isinstance(odds.kids[0], str):
                    odds.kids[0] = _bold([odds.kids[0].strip()])
        out.append(_table(tables[0]))
        out += [_note(k.kids) for k in block.tags() if k is not tables[0] and _px(k) == "13px"]
    return out


def _ranking(blocks: list) -> list:
    out: list = []
    for block in blocks:
        if block.name == "table":
            out.append(_table(block))
        elif _px(block) == "13px" and _heavy(block):
            out.append(_h4(block.kids))
        elif block.all("table") and _px(block.tags()[0]) == "13px":
            title, *_, note = block.tags()
            out += [_h4(title.kids, NAVY, "0 0 6px"), _table(block.all("table")[0]), _note(note.kids)]
        else:
            out.append(_note(block.kids) if _px(block) == "13px" else block)
    return out


# ---------- 組起來 ----------

_INLINE = frozenset("a b br em i small span strong sub sup u".split())


def _flat(cell: Node) -> list:
    """整封信的區塊攤平成一串。沒有標籤包著、直接寫在格子裡的字連同前後的行內標籤收成一段。"""
    out: list = []
    loose: list = []

    def close():
        bare = any(isinstance(k, str) and k.strip() for k in loose)
        out.extend([Node("div", P, loose)] if bare else [k for k in loose if isinstance(k, Node)])
        loose.clear()
    for kid in cell.kids:
        if isinstance(kid, str) and kid.startswith("<"):       # 註解
            continue
        if isinstance(kid, str) or kid.name in _INLINE:
            loose.append(kid)
            continue
        close()
        out += _flat(kid) if kid.name == "div" and kid.css == {"margin-top": "32px"} else [kid]
    close()
    return out


def _section(name: str, blocks: list, date: str, later: list) -> list:
    if name == "天氣":
        return [_weather(blocks[0])]
    if name == "先看這裡":
        return _minute(blocks, later)
    if name in ("今天的判斷", "深度解讀"):
        return _close([_argument(b, bool(b.attrs.get("data-item"))) if any(_labelled(k)[0] for k in b.tags()) else b for b in blocks])
    if name == "市場數字":
        return _market(blocks)
    if name.startswith("接下來的日子"):
        return [_table(b, today=date) if b.name == "table" else _note(b.kids, "margin:0 0 6px") if _px(b) == "13px" else b for b in blocks]
    for start, build in (("新聞標題", _titles), ("預測市場", _polymarket), ("台股關注", _ranking), ("Podcast", _podcast), ("體育", _sports), ("在地", _local), ("醫學", lambda b: _local(b, media=False))):
        if name.startswith(start):
            return build(blocks)
    return _news(name, blocks)


_MOVED = re.compile(r"[（(]觀察期[:：]\s*([^）)]*)[）)]")


def _letters(blocks: list) -> Counter:
    """看得到的字;空白、清單符號、分隔線、媒體名前的短橫、「發布…台北」與每場重複的運彩名稱不算。"""
    text = "".join(re.sub(r"\([^()]*運彩\)", "", b.text()) for b in blocks)
    text = re.sub(r"（發布 (\d+/\d+ \d+:\d+) 台北）", r"\1", _MOVED.sub(r"\1", text))
    return Counter(re.sub(r"-(?=\s?[^\d\s])|[\s・|｜│]", "", text))


def _checked(name: str, blocks: list, today: str, later: list) -> list:
    """套完版型逐字比對,少一個字就整段用原樣:認不得的新格式寧可樸素,不可漏內容。"""
    before, held = deepcopy(blocks), len(later)
    try:
        built = _section(name, blocks, today, later)
        if not _letters(before) - _letters(built + later[held:]):
            return built
        why = "text_lost"
    except Exception as exc:  # noqa: BLE001 - 一段套不上不影響其他段
        why = type(exc).__name__
    print(f"::warning::mail_design_section_kept:{name[:12]}:{why}", flush=True)
    del later[held:]
    return before


def restyle(root: Node) -> Node:
    cell = next(n for n in root.all("td") if n.attrs.get("lang"))
    written = _letters([cell])
    flat, sections, front = _flat(cell), [], []
    for block in flat:
        if block.name == "h2":
            name = "".join(k if isinstance(k, str) else "" for k in block.kids).strip() or block.text().strip()
            sections.append((name, block, []))
        else:
            (sections[-1][2] if sections else front).append(block)
    date = re.search(r"\d{4}-(\d\d)-(\d\d)", front[0].text() if front else "")
    today = f"{int(date[1])}/{int(date[2])}" if date else ""
    out: list = []
    for i, block in enumerate(front):
        if i == 0:
            block.css = {}
        out += _checked("天氣", [block], today, []) if block.all("table") else [block]
    more, later = _headlines(sections), []
    for name, head, blocks in sections:
        size = _size(name, blocks)
        built = _checked(name, blocks, today, later)
        out += [_heading(head, size), *built]
        if name == "先看這裡":
            out += more
        if later and name != "先看這裡":       # 接在今天的判斷後面;沒有那一段就接在下一段後面
            out += [_h4("開盤預估怎麼算、準不準"), *later]
            later = []
    cell.kids = [*out, *([_h4("開盤預估怎麼算、準不準"), *later] if later else [])]
    if written - _letters(cell.kids):          # 逐段比對之外再比一次整封:段落之間的字也不可漏
        raise ValueError("text_lost")
    _tables(cell)
    mail_spec.run(cell)
    mail_tidy.run(root, cell)
    cell.css = Node("td", f"padding:12px 6px 24px;font-size:17px;line-height:1.7;color:{INK};text-autospace:normal").css | {"font-family": FONT}
    mail_wayfinding.add(cell)
    mail_figures.place(root, cell)                 # 先放圖,剩下的大小才給電腦兩欄
    mail_wide.widen(root, cell)                    # 一定是最後一步:量的就是寄出的大小
    return root


def _tables(cell: Node) -> None:
    """每一段的表格重排;一段一段核對,見 `mail_tables`。"""
    parts: list = [["", []]]
    for block in cell.kids:
        if block.name == "h2":
            parts.append([block.text(), [block]])
        else:
            parts[-1][1].append(block)
    out: list = []
    for name, blocks in parts:
        if name:
            out += [blocks[0], *mail_tables.rearrange(name, blocks[1:])]
        for block in blocks if not name else ():
            out += mail_tables.rearrange("天氣", [block]) if block.all("table") else [block]
    cell.kids = mail_tables.accuracy(out)


def apply(html: str) -> str:
    """寄出前最後一步;不是這種版面(沒有信頭標記)或出任何錯都回原信。"""
    if "data-brief" not in html:
        return html
    try:
        out = dump(restyle(parse(re.sub(r"<style\b[^>]*>.*?</style\s*>", "", html, flags=re.S | re.I))))
        return mail_tidy.fit(re.sub(r"\s*\n\s*", "\n", out))
    except Exception as exc:  # noqa: BLE001 - 版面不可讓晨報斷
        print(f"::warning::mail_design_failed:{type(exc).__name__}", flush=True)
        return html
