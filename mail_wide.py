"""電腦上並排、手機不變(2026-12-30 使用者看過樣張同意):只用一個行內樣式 `columns`。

`columns:340px` 是每欄至少 340px(一支手機寬)才分欄;手機與窄的預覽窗格放不下兩欄,就照一欄顯示。
段落順序、文字與連結不動,只在外面多包一層 div;長文限寬 680px。放不下的段落維持一欄,出任何錯整封維持原樣。
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy

from email_inline import Node
from mail_figures import LIMIT, size

WIDE, TEXT = "1000px", "680px"
COLS = "columns:340px;column-gap:2em"
KEEP = "break-inside:avoid"


def _sides(css: dict) -> list:
    box = css.get("margin", "0").split()
    return {1: box * 4, 2: box * 2, 3: [*box, box[1] if len(box) > 1 else "0"]}.get(len(box), box)


def _set(node: Node, top=None, bottom=None) -> None:
    box = _sides(node.css)
    box = [top if top is not None else box[0], box[1], bottom if bottom is not None else box[2], box[3]]
    if box == ["0"] * 4 and node.name not in ("p", "h2", "h3", "h4"):
        node.css.pop("margin", None)
    else:
        node.css["margin"] = "0" if box == ["0"] * 4 else " ".join(box[:3] if box[1] == box[3] else box)


def _lift(first: Node, last: Node) -> dict:
    """分欄的框不和外面的段距合併:頭尾兩個段距移到框上,手機上的距離才會一模一樣。"""
    css = {}
    top, bottom = _sides(first.css)[0], _sides(last.css)[2]
    if top != "0":
        _set(first, top="0")
    if bottom != "0":
        _set(last, bottom="0")
    if (top, bottom) != ("0", "0"):
        css["margin"] = f"{top} 0 {bottom}"
    return css


def _keep(blocks: list) -> Node:
    """一組不可被切到兩欄;只有一個 div 就直接寫在它身上,省一層。"""
    if len(blocks) == 1 and blocks[0].name == "div":
        blocks[0].css["break-inside"] = "avoid"
        return blocks[0]
    return Node("div", KEEP, blocks)


def row(*groups) -> list:
    groups = [g for g in groups if g]
    if not groups:
        return []
    css = _lift(groups[0][0], groups[-1][-1])
    return [Node("div", css | Node("div", COLS).css, [_keep(g) for g in groups])]


def text(blocks: list) -> list:
    """長文:維持 680px 一欄。第一塊與最後一塊的段距會穿過這層 div,不必移。"""
    return [Node("div", f"max-width:{TEXT}", blocks)] if blocks else []


def by_head(blocks: list, name: str = "h4") -> tuple[list, list]:
    lead, groups = [], []
    for b in blocks:
        if b.name == name:
            groups.append([b])
        else:
            (groups[-1] if groups else lead).append(b)
    return lead, groups


def pairs(groups: list) -> list:
    out = []
    for i in range(0, len(groups), 2):
        out += row(*groups[i:i + 2])
    return out


def tall(block: Node, width: int = 28) -> int:
    """粗估半欄寬時的高度,只用來決定左右怎麼分。"""
    rows = block.all("tr")
    if rows:
        return 34 * len(rows) + 40
    return 26 * (len(block.text().strip()) // width + 1) + 18


def halve(blocks: list) -> list:
    """順序不變,找左右最接近一樣高的切點;小標、說明和它的表不分開。"""
    def ok(i):
        return blocks[i - 1].name != "h4" and blocks[i].css.get("font-size") not in ("13px", "15px")
    spots = [i for i in range(1, len(blocks)) if ok(i)]
    if not spots:
        return text(blocks)
    cut = min(spots, key=lambda i: max(sum(map(tall, blocks[:i])), sum(map(tall, blocks[i:]))))
    return row(blocks[:cut], blocks[cut:])


def is_story(b: Node) -> bool:
    return b.name == "div" and bool(b.all("h3"))


def section(name: str, blocks: list) -> list:
    """一段的排法;缺了哪一塊(當天沒有表、沒有標題)就維持 680px 一欄,不影響別段。"""
    if not blocks:
        return []
    try:
        return _section(name, deepcopy(blocks))
    except (IndexError, StopIteration) as exc:
        print(f"::warning::mail_wide_section_kept:{name[:8]}:{type(exc).__name__}", flush=True)
        return text(blocks)


def _section(name: str, b: list) -> list:
    if name.startswith("先看這裡"):
        i = next(i for i, x in enumerate(b) if x.name == "h3")
        j = next((i for i, x in enumerate(b) if x.name == "h4"), len(b))
        return row(b[:i], b[i:j]) + b[j:]
    if name.startswith(("今天的判斷", "上次的判斷")):
        j = next((i for i, x in enumerate(b) if x.name == "h4"), len(b))
        t = next((i for i, x in enumerate(b) if i > j and x.name == "table"), len(b))
        return text(b[:j]) + (row(b[j:t], b[t:]) if t < len(b) else text(b[j:]))
    if name.startswith("接下來的日子"):
        for x in b:
            if x.name == "div":
                x.css["break-inside"] = "avoid"
        return [Node("div", COLS, b)]
    if name.startswith("市場數字"):
        t = next(i for i, x in enumerate(b) if x.name == "table")
        f = next((i for i, x in enumerate(b) if i > t and not x.css.get("font-size")), len(b))
        return halve(b[:t]) + row(b[t:f], b[f:])
    if name.startswith("預測市場"):
        t = [i for i, x in enumerate(b) if x.name == "table"]
        return row(b[:t[1]], b[t[1]:]) if len(t) > 1 else text(b)
    if name.startswith("台股關注"):
        lead, g = by_head(b)
        return lead + row(g[0], sum(g[1:], [])) if len(g) > 1 else text(b)
    if name.startswith("體育"):
        lead, g = by_head(b)
        full: list = []
        for x in g:                                        # 只有一行的小組(例:網球賽程)跟在前一組下面,不獨佔半欄
            if full and len(x) <= 2 and not x[-1].all("table"):
                full[-1] += x
            else:
                full.append(x)
        return lead + pairs(full)
    if name.startswith(("在地", "醫學")):
        lead, g = by_head(b)
        if not g:
            return b
        css = _lift(g[0][0], g[-1][-1])
        return lead + [Node("div", css | Node("div", COLS).css, [_keep(x) for x in g])]
    if name.startswith("深度解讀") or not any(map(is_story, b)):
        return text(b)
    out, run = [], []
    for x in [*b, None]:
        if x is not None and is_story(x):
            run.append([x])
            continue
        out += pairs(run)
        run = []
        if x is not None:
            out.append(x)
    return out


def _level(table: Node) -> None:
    """天氣那兩列:分欄裡的表格,Chrome 不照基線對齊;改成靠上、小字多 2px,和基線對齊差不到 1px。"""
    for tr in table.all("tr"):
        tr.attrs["valign"] = "top"
        for td in tr.tags():
            td.css.pop("vertical-align", None)
            if "font-size" not in td.css:
                td.css["padding"] = "6px 0 2px"


def _slim(cell: Node) -> None:
    """讓出並排要用的大小,畫面不變:同一張表每一列都寫的靠右,改在表上寫一次。"""
    for table in cell.all("table"):
        rows = [r for r in table.tags() if r.name == "tr"]
        right = [r for r in rows if r.css.get("text-align") == "right"]
        if len(right) < 3:
            continue
        table.css["text-align"] = "right"
        for r in rows:
            if r in right:
                del r.css["text-align"]
            elif "align" not in r.attrs and "text-align" not in r.css:
                for c in r.tags():
                    if "align" not in c.attrs and "text-align" not in c.css:
                        c.attrs["align"] = "center" if c.name == "th" else "left"


#: 放不下時先保留誰:每天一定看的在前。沒排到的段落維持今天的 680px 一欄
FIRST = ("天氣", "先看這裡", "市場數字", "今天的判斷", "上次的判斷", "接下來的日子", "世界大事", "科技", "其他類股", "台灣", "台股關注", "預測市場", "體育", "在地", "醫學", "Podcast")


def _said(cell: Node) -> Counter:
    """每個字與每個網址各出現幾次:版型改動前後要一模一樣。"""
    return Counter("".join(cell.text().split())) + Counter(a.attrs.get("href") for a in cell.all("a"))


def widen(root: Node, cell: Node) -> None:
    """一段一段放進兩欄,每放一段量一次大小;放不下、少了字或出錯就維持一欄。"""
    frame = next((t for t in root.all("table") if t.css.get("max-width") == TEXT), None)
    if frame is None:                                    # 不是這種外框就不動
        return
    kept = {id(n): (n, deepcopy(n.attrs), dict(n.css), list(n.kids)) for n in root.all()}
    try:
        before = _said(cell)
        _fit(root, cell, frame)
        if _said(cell) != before:
            raise ValueError("text_changed")
    except Exception as exc:  # noqa: BLE001 - 少了兩欄不可讓整封信退回舊版面
        print(f"::warning::mail_wide_kept:{type(exc).__name__}", flush=True)
        for node, attrs, css, kids in kept.values():
            node.attrs, node.css, node.kids = attrs, css, kids


def _fit(root: Node, cell: Node, frame: Node) -> None:
    for holder in root.all():                            # 版型註解不必寄出去
        holder.kids = [k for k in holder.kids if not (isinstance(k, str) and k.startswith("<!-- BODY"))]
    _slim(cell)
    plain, best, done = deepcopy(cell.kids), None, []
    frame.css["max-width"] = WIDE
    for name in ("", *FIRST):
        cell.kids = _layout(deepcopy(plain), [*done, name])
        if size(root) > LIMIT:
            print(f"[wide] {name or '外框'} 沒有並排:信太大", flush=True)
            continue
        best = cell.kids
        done.append(name)
    if best is None:                                     # 連底都放不下:整封維持原樣
        frame.css["max-width"], best = TEXT, plain
    cell.kids = best


def _layout(kids: list, chosen: list) -> list:
    parts = [["", []]]
    for b in kids:
        if isinstance(b, str):
            if b.strip():
                raise ValueError("loose_text")
            continue
        if b.name == "h2":
            parts.append([b.text(), [b]])
        else:
            parts[-1][1].append(b)
    out = list(parts[0][1])
    if "天氣" in chosen and out and out[-1].all("table"):                       # 天氣:今天 | 未來一週
        box = out[-1]
        inner = [k for k in box.kids if isinstance(k, Node)]
        if len(inner) == len(box.kids) == 3:
            _level(inner[0])
            box.kids = row(inner[:2], inner[2:])
    elif out:
        out[-1:] = text(out[-1:])
    for name, blocks in parts[1:]:
        head, body = blocks[0], blocks[1:]
        tail = []
        # 「核心到這裡」、結束記號與程式狀況是整封信的,不屬於最後一段(外審 PR #152)
        while body and (body[-1].css.get("margin", "").startswith("48px") or body[-1].text().lstrip().startswith("程式狀況")):
            tail.insert(0, body.pop())
        new = section(name, body) if any(c and name.startswith(c) for c in chosen) else text(body)
        if new and new[0].css.get("columns"):
            top, bottom = _sides(new[0].css)[0], _sides(new[0].css)[2]
            if top in ("24px", "18px"):                  # 標題下面的距離由標題自己寫,欄頂才會齊
                new[0].css.pop("margin", None) if bottom == "0" else _set(new[0], top="0")
                head.css["margin"] = f"48px 0 {top}"
        out += [head, *new, *tail]
    return out
