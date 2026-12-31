"""寄出那一份的表格重排(2026-12-28 第五輪):同一種東西用同一種格子,單位與日期只寫一次。

在 `mail_design` 套完版型之後做。數字全部從原表取出,不重算、不四捨五入;每一段自己核對數字與字都還在
(刻意拿掉的贅字列在 `PARTS`),對不上或認不得就整段用原本的樣子。
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import re

from brief_theme import DOWN, INK, LINE, NAVY, SUB, UP
from email_inline import Node, dump, parse
from mail_spec import TINT

TABLE = "width:100%;border-collapse:collapse;font-size:15px;line-height:1.5"
SMALL = f"font-size:13px;color:{SUB}"


# ---------- 小元件(寫成 HTML 字串再讀成標籤;文字本來就是跳脫過的) ----------

def _style(css: str) -> str:
    return f' style="{css}"' if css else ""


def _td(text: str, css: str = "", attrs: str = "") -> str:
    return f"<td{attrs}{_style(css)}>{text}</td>"


def _left(text: str) -> str:
    return _td(text, "", " align=left")


def _small(text: str) -> str:
    return f"<div{_style(SMALL)}>{text}</div>" if text else ""


def _tr(cells: list, line: bool = True) -> str:
    """數字列:整列靠右,第一格自己寫靠左。"""
    return f'<tr valign=top{_style("text-align:right" + (f";border-bottom:1px solid {LINE}" if line else ""))}>{"".join(cells)}</tr>'


def _group(text: str, columns: int) -> str:
    return f"<tr><td colspan={columns}{_style(f'background:{TINT};font-weight:700;color:{NAVY}')}>{text}</td></tr>"


def _table(head: list, rows: list, css: str = "", pad: int = 3) -> Node:
    """`head` 是 [(欄名, 寬, 對齊)];空的就沒有表頭。"""
    cells = "".join(f'<th align={align}{f" width={width}" if width else ""}>{text}</th>' for text, width, align in head)
    top = f'<tr valign=bottom{_style(f"{SMALL};border-bottom:1px solid {INK}")}>{cells}</tr>' if head else ""
    return parse(f'<table cellpadding={pad}{_style(TABLE + css)}>{top}{"".join(rows)}</table>').kids[0]


def _tone(text: str) -> str:
    """漲紅跌綠;零與沒有數字的不上色。"""
    number = re.search(r"-?\d[\d.,]*", text)
    value = float(number[0].replace(",", "")) if number else 0
    return f"color:{UP if value > 0 else DOWN}" if value else ""


def _note(text: str, css: str = "margin:6px 0 0") -> Node:
    return Node("div", f"{css};{SMALL}", [text])


def _h4(text: str, margin: str = "24px 0 6px") -> Node:
    return Node("h4", f"margin:{margin};color:{NAVY}", [text])


def _lines(cell: Node) -> list:
    """格子裡用換行或區塊隔開的每一行字。"""
    out = [""]
    for kid in cell.kids:
        if isinstance(kid, Node) and kid.name == "br":
            out.append("")
        elif isinstance(kid, Node) and kid.name == "div":
            out += [kid.text(), ""]
        else:
            out[-1] += kid.text() if isinstance(kid, Node) else kid
    return [x.strip() for x in out if x.strip()]


def _first_table(blocks: list) -> Node:
    return next(b for b in blocks if b.name == "table")


# ---------- 各段 ----------

def weather(blocks: list) -> list:
    """未來一週加上列名;下雨機率過半的那一天整欄淺底。"""
    box = blocks[0]
    tables = [k for k in box.tags() if k.name == "table"]
    for cell in tables[0].all("td"):
        cell.css["vertical-align"] = "baseline"      # 溫度字比較大,同一列的字要站在同一條線上
    if len(tables) < 2:
        return blocks
    days, highs, rain = [[c.text() for c in r.tags()] for r in tables[1].all("tr")][:3]
    wet = [bool(re.match(r"\d", x)) and int(x.rstrip("%")) >= 50 for x in rain]

    def row(label: str, cells: list, css: str = "", width: str = "", bold: bool = False) -> str:
        return f"<tr{_style(css)}>" + _td(label, SMALL, f" align=left{width}") + "".join(
            _td(f"<b>{x}</b>" if bold and w else x, f"background:{TINT}" if w else "") for x, w in zip(cells, wet)) + "</tr>"
    box.kids[box.kids.index(tables[1])] = parse(
        f'<table role=presentation cellpadding=2{_style(TABLE + ";table-layout:fixed;text-align:center")}>' + row("", days, SMALL, " width=13%")
        + row("高溫", highs) + row("降雨", rain, "font-size:13px", bold=True) + "</table>").kids[0]
    return blocks


_NIGHT = re.compile(r"夜盤台指期 ([\d,]+)（([+-][\d.]+%)）　?(.*)$", re.S)


def forecast(blocks: list) -> list:
    """夜盤台指期是最重要的對照:從表格下的小灰字移進表格最後一列。"""
    table = _first_table(blocks)
    at = blocks.index(table)
    table.attrs["cellpadding"] = "4"
    table.all("th")[0].attrs["width"] = "48%"
    for block in blocks[at + 1:at + 4]:
        m = _NIGHT.match(block.text().strip())
        if block.name == "div" and m:
            index = next((r for r in table.all("tr") if r.text().startswith("加權指數")), None)
            if m[3] and index is not None:             # 「訊號共識」說的是加權,放回加權那一格
                index.tags()[0].kids.append(_note(m[3].removeprefix("加權"), "margin:0"))
            row = _tr([_left("<b>夜盤台指期</b>" + ("" if index else _small(m[3]))), _td(f"<b>{m[1]}</b>"), _td(m[2], _tone(m[2]))])
            table.kids += parse(row).kids
            blocks.remove(block)
    return blocks


_ERROR = re.compile(r"上一個交易日的誤差：((?:[^、。]+ [+-]?[\d.]+%、?)+)。")
_CHANGE = re.compile(r"\s*較上次報告預測[:：]((?:[^・(]+ [+-]?[\d.]+%・?)+)\s*(?:\(基準 ([\d-]+)\))?\s*$")
_CALLED = {"2330": "台積電", "加權": "加權指數"}


def accuracy(blocks: list) -> list:
    """「開盤預估怎麼算」的兩串百分比排成一張對齊的小表。"""
    at = next((i for i, b in enumerate(blocks) if b.name == "h4" and b.text().startswith("開盤預估怎麼算")), None)
    if at is None:
        return blocks
    said = next((b for b in blocks[at + 1:] if _ERROR.search(b.text().replace("\xa0", " ")) and all(isinstance(k, str) for k in b.kids)), None)
    moved = next((b for b in blocks[at + 1:] if _CHANGE.match(b.text().replace("\xa0", " "))), None)
    if said is None or moved is None:
        return blocks
    text = said.text().replace("\xa0", " ")
    found = _ERROR.search(text)
    change = _CHANGE.match(moved.text().replace("\xa0", " "))
    errors = dict(x.rsplit(" ", 1) for x in found[1].split("、") if x)
    changes = {_CALLED.get(name.strip(), name.strip()): value for name, value in (x.strip().rsplit(" ", 1) for x in change[1].split("・") if x.strip())}
    if set(errors) != set(changes):
        return blocks
    said.kids = [text.replace(found[0], "")]
    rows = [_tr([_left(name), _td(errors[name]), _td(changes[name])]) for name in errors]
    spot = blocks.index(moved)
    blocks[spot:spot + 1] = [_table([("", "34%", "left"), ("上一個交易日<br>的誤差", "33%", "right"), ("較上次<br>報告預測", "33%", "right")], rows)] + (
        [_note(f"基準 {change[2]}")] if change[2] else [])
    return blocks


def dates(blocks: list) -> list:
    """同一天只寫一次日期,時間移到日期下面。"""
    table, rows, last = _first_table(blocks), [], None
    data = []
    for row in table.all("tr")[1:]:
        day, event = row.tags()
        under = [k for k in event.tags() if k.name == "div"]
        title = "".join(dump(k) for k in event.kids if k not in under)
        why = under[0].text() if under else ""
        clock = re.match(r"(\d\d:\d\d)　?(.*)", why, re.S)
        data.append(("".join(dump(k) for k in day.kids), clock[1] if clock else "", title, clock[2] if clock else why, row.css.get("background", "")))
    for i, (day, clock, title, why, back) in enumerate(data):
        more = i + 1 < len(data) and data[i + 1][0] == day
        css = ";".join(([] if more else [f"border-bottom:1px solid {LINE}"]) + ([f"background:{back}"] if back else []))
        rows.append(f"<tr valign=top{_style(css)}>" + _td(("" if day == last else day) + _small(clock)) + _td(title + _small(why)) + "</tr>")
        last = day
    blocks[blocks.index(table)] = _table([("日期、時間", "31%", "left"), ("事件", "", "left")], rows, pad=5)
    return blocks


_PIECE = re.compile(r"(\S+) ([\d,.]+(?: 億)?)\s*[（ ]?([+-][^）]*)?）?$")
_ABOVE = re.compile(r"\s*(.+?) (站上|跌破) ([+-][\d.]+%)")


def _pieces(box: Node) -> list[str]:
    """一項一段:可能用換行、全形空格或分號隔開。"""
    text = "".join("　" if isinstance(k, Node) and k.name == "br" else k.text() if isinstance(k, Node) else k for k in box.kids)
    return [x.strip() for x in re.split(r"　|；(?=\d)", text) if x.strip()]


def market(blocks: list) -> list:
    """百分比寫在表頭一次,只有「1 日」加粗,眼睛有一條主線;成交、融資與均線改成一列一項。"""
    table, rows = _first_table(blocks), []
    year = table.all("th")[-1].text() or "今年"          # 1/1～1/4 的信是「2026 年」

    def number(cell: Node, bold: bool = False) -> str:
        value = cell.text().removesuffix("%")
        return _td(f"<b>{value}</b>" if bold else value, _tone(value))
    for row in table.all("tr")[1:]:
        cells = row.tags()
        if len(cells) == 1:
            rows.append(_group(cells[0].text(), 5))
            continue
        name = "".join(k if isinstance(k, str) else _small(k.text()) if k.name == "div" else dump(k) for k in cells[0].kids)
        rows.append(_tr([_left(name), _td(cells[1].text()), number(cells[2], True), number(cells[3]), number(cells[4])]))
    blocks[blocks.index(table)] = _table([("漲跌單位：%", "32%", "left"), ("收盤", "18%", "right"), ("1 日", "16%", "right"),
                                          ("5 日", "15%", "right"), (year, "19%", "right")], rows, ";table-layout:fixed", 2)
    for block in list(blocks):
        if block.attrs.get("data-chart") and "成交金額" in block.text():
            box = block.tags()[-1]
            pieces = _pieces(box)
            found = [m for m in map(_PIECE.match, pieces) if m]
            # 「誰推動指數」與市場規則是整句話,放在表格下面(12-29 實信:整段因此退回舊版面)
            at = block.kids.index(box)
            block.kids[at:at + 1] = [_table([], [_tr([_left(m[1]), _td(f"<b>{m[2]}</b>"), _td(m[3] or "", _tone(m[3]) if m[3] and "%" in m[3] else "")])
                                                 for m in found], ";margin:6px 0 0"), *(_note(x) for x in pieces if not _PIECE.match(x))]
        elif block.name == "p" and block.text().startswith("長線趨勢參考"):
            title = block.tags()[0].text()
            found = [_ABOVE.match(x) for x in _pieces(block)[1:]]
            at = blocks.index(block)
            blocks[at:at + 1] = [_h4(title), _table([], [_tr([_left(m[1]), _td(m[2]), _td(f"<b>{m[3]}</b>", _tone(m[3]))]) for m in found])]
    return blocks


_MOVES = ["降息2碼+", "降息1碼", "利率不變", "升息1碼", "升息2碼+"]
_ODDS = re.compile(r"(.+?) ([\d.]+%)(?:\((.*?)pp\))?$")


def polymarket(blocks: list) -> list:
    """Fed 幾次會議排成一張對照表,可以上下比;其他題目機率與變化各自對齊。"""
    table, fed, other = _first_table(blocks), [], []
    if "本週回顧" in table.text():               # 週日每題多一行一週變化,放不進對照表
        return blocks
    for row in table.all("tr"):
        name, odds = row.tags()
        link = name.all("a")[0]
        found = [(m[1], m[2], "持平" if m[3] == "0" else m[3] or "") for m in map(_ODDS.match, _lines(odds))]
        month = re.match(r"Fed (?:(\d{4})年)?(\d+月)決議", link.text())
        (fed if month and all(x[0] in _MOVES for x in found) else other).append((link, month, found))

    def linked(link: Node, text: str) -> str:
        return f'<a href="{link.attrs["href"]}"{_style(f"color:{NAVY};font-weight:700")}>{text}</a>'
    out = []
    if len(fed) > 1 and len({m[1] for _, m, _ in fed}) == 1:
        columns, rows = [o for o in _MOVES if any(o == x[0] for f in fed for x in f[2])], []
        for link, month, found in fed:
            best, by = max(found, key=lambda x: float(x[1][:-1]))[0], {x[0]: x for x in found}
            rows.append(_tr([_left(linked(link, month[2]))] + [
                _td((f"<b>{by[c][1]}</b>" if c == best else by[c][1]) + _small(by[c][2]), f"background:{TINT}" if c == best else "") if c in by else _td("–")
                for c in columns]))
        out.append(_table([("Fed 決議" + (f"<br>{fed[0][1][1]} 年" if fed[0][1][1] else ""), "20%", "left")]
                          + [(c.replace("息", "息<br>").replace("利率不變", "利率<br>不變"), "", "right") for c in columns], rows, ";table-layout:fixed"))
    else:
        fed, other = [], fed + other
    rows = []
    for link, _, found in other:
        rows.append(f'<tr><td colspan=3{_style("padding-top:12px")}>{linked(link, link.text())}</td></tr>')
        rows += [_tr([_left(name), _td(f"<b>{odds}</b>" if i == 0 else odds), _td(change, SMALL)], line=i == len(found) - 1)
                 for i, (name, odds, change) in enumerate(found)]
    if rows:
        out.append(_table([], rows))
    at = blocks.index(table)
    blocks[at:at + 1] = out
    for block in blocks:
        if block.name == "div" and block.text().startswith("括號為較昨日變化"):
            block.kids = [("底色是機率最高的結果；– 是機率較低、沒有列出的選項。" if fed else "") + "小字是較昨日變化，單位為百分點（pp）。"]
    return blocks


_RECORD = re.compile(r"五檔成績(（.*?）)：(.*?)共 (\d+) 個交易日，開盤買進、當天收盤賣出，平均(輸|贏)大盤 ([\d.]+%)，(?:只有 )?(\d+%) 的日子贏。(.*?)。(這份名單.*)$", re.S)
_HELD = re.compile(r"持有 (\d+) 日平均(輸|贏)大盤 ([\d.]+%)（(\d+) 期，(\d+%) 贏）")


def ranking(blocks: list) -> list:
    out = []
    todo = list(blocks)
    while todo:
        block = todo.pop(0)
        text = block.text()
        if block.name == "h4" and text.startswith("近 5 日資金輪動") and todo and todo[0].name == "table":
            out += _rotation(text, todo.pop(0))
        elif block.name == "table" and block.all("th") and block.all("th")[0].text() == "個股":
            rows = []
            for row in block.all("tr")[1:]:
                stock, price, change, who = row.tags()
                code = stock.all("b")[0].text()
                by = {x[:2]: x[2:] for x in _lines(who)}
                name, *why = [x.strip() for x in _lines(stock) if x.strip()]
                rows.append(_tr([_left(f"<b>{code}</b> {name[len(code):].strip()}{_small(''.join(why).replace('、', '<br>'))}"), _td(price.text()), _td(f"<b>{change.text()}</b>", _tone(change.text())),
                                 *(_td(by.get(w, "–")) for w in ("外資", "投信"))]))
            out.append(_table([("個股", "32%", "left"), ("昨收", "18%", "right"), ("漲跌", "18%", "right"), ("外資", "16%", "right"), ("投信", "16%", "right")], rows))
        elif block.name == "div" and (m := _RECORD.match(text)):
            rows = [_tr([_left("當天收盤"), _td(f"<b>{m[4]} {m[5]}</b>"), _td(m[6]), _td(m[3] + " 日")])]
            rows += [_tr([_left(f"持有 {q[0]} 日"), _td(f"<b>{q[1]} {q[2]}</b>"), _td(q[4]), _td(q[3] + " 期")]) for q in _HELD.findall(m[7])]
            out += [_h4("五檔成績"), Node("div", "font-size:15px;line-height:1.7", [m[8]]), _note(f"{m[1][1:-1]}；{m[2].strip()}，開盤買進", "margin:6px 0"),
                    _table([("賣出時間", "30%", "left"), ("平均比大盤", "30%", "right"), ("贏的比例", "21%", "right"), ("樣本", "19%", "right")], rows)]
        else:
            out.append(block)
    return out


def _rotation(title: str, table: Node) -> list:
    """資金輪動分成比大盤強、比大盤弱兩組,圖例不用寫在標題裡。"""
    middle = re.search(r"大盤中位\s*([+-][\d.]+%)", title)[1]
    groups: dict = {1: [], 0: [], -1: []}
    for row in table.all("tr")[1:]:
        name, moved, share, flow = row.tags()
        names, moves, flows = _lines(name), _lines(moved), _lines(flow)
        gap = float(moves[1].rstrip("%")) or {"▲": 1, "▼": -1}.get(names[0][0], 0)     # 顯示成 0.0 的看原本的記號
        groups[(gap > 0) - (gap < 0)].append(_tr([
            _left(f"<b>{re.sub('^[▲▼] ?', '', names[0])}</b>" + _small(names[1] if len(names) > 1 else "")),
            _td(f'<b>{moves[0]}</b><div style="font-size:13px">{moves[1]}</div>', _tone(moves[0])), _td(share.text()),
            _td(flows[0] + _small(re.sub(r"^法人\s", "", flows[1]) if len(flows) > 1 else ""))]))
    rows = [x for strong, said in ((1, "▲ 比大盤強"), (0, "與大盤差不多"), (-1, "▼ 比大盤弱")) if groups[strong] for x in [_group(said, 4), *groups[strong]]]
    return [_h4("近 5 日資金輪動"), _note(f"各類股中位漲幅；大盤中位 {middle}", "margin:0 0 6px"),
            _table([("類股<br>成交代表", "43%", "left"), ("5 日中位<br>相對大盤", "21%", "right"), ("上漲<br>檔數", "13%", "right"), ("成交占比<br>法人", "23%", "right")], rows)]


def _games(rows: list, middle: str, by_day: bool) -> Node:
    """賽果與賽程同一種格子:贏的(或勝率高的)加粗,另一邊用灰字;一樣高就都不強調。"""
    out, last = [], None
    for day, clock, away, x, y, home in rows:
        home_wins, away_wins = int(y) > int(x), int(x) > int(y)
        if by_day and day != last:
            out.append(_group(day, 4))
            last = day

        def side(text: str, wins: bool) -> str:
            return f"<b>{text}</b>" if wins else text
        grey = f"color:{SUB}"
        out.append(f'<tr{_style(f"border-bottom:1px solid {LINE}")}>' + _td(clock, SMALL) + _td(side(away, away_wins), grey if home_wins else "", " align=right")
                   + _td(f"{side(x, away_wins)}:{side(y, home_wins)}", "", " align=center") + _td(side(home, home_wins), grey if away_wins else "") + "</tr>")
    return _table([("時間", "14%", "left"), ("客隊", "33%", "right"), (middle, "20%", "center"), ("主隊", "33%", "left")], out, "", 2)


_GAME = re.compile(r"(\d+/\d+) (\d+:\d+)　(.+?) @ (.+?)賭盤：(.+?) (\d+)%・(.+?) (\d+)%$", re.S)


def _fixture(block: Node):
    m = _GAME.match(block.text()) if block.name == "div" else None
    if not m or {m[3], m[4]} != {m[5], m[7]}:
        return None
    odds = {m[5]: m[6], m[7]: m[8]}
    return m[1], m[2], m[3], odds[m[3]], odds[m[4]], m[4]


def sports(blocks: list) -> list:
    out: list = []
    todo = list(blocks)
    while todo:
        block = todo.pop(0)
        rows = block.all("tr") if block.name == "table" else []
        title = block.tags()[0] if block.name == "div" and block.tags() else None
        if rows and len(rows[0].tags()) == 4 and re.match(r"\d+/\d+ ", rows[0].text()):
            games = []
            for row in rows:
                when, away, score, home = [c.text().strip() for c in row.tags()]
                (day, clock), (x, y) = when.split(" "), score.split(":")
                games.append((day, clock, away, x, y, home))
            days = {g[0] for g in games}
            if len(days) == 1:
                _say(out, days.pop())
            out.append(_games(games, "比分", len({g[0] for g in games}) > 1))
        elif _fixture(block):
            games = [_fixture(block)]
            while todo and (more := _fixture(todo[0])):
                games.append(more)
                todo.pop(0)
            days = {g[0] for g in games}
            _say(out, "勝率單位 %" if len(days) > 1 else f"{days.copy().pop()}　勝率單位 %")
            out.append(_games(games, "勝率", len(days) > 1))
        elif title is not None and "冠軍盤" in title.text() and title.css.get("font-weight") == "700":
            group = [block]
            while todo and todo[0].name == "div" and todo[0].tags() and "冠軍盤" in todo[0].tags()[0].text():
                group.append(todo.pop(0))
            out += _titles(group)
        else:
            out.append(block)
    return out


def _say(out: list, text: str) -> None:
    """日期與單位接在小標下那行小字;沒有那一行就補一行。"""
    if out and out[-1].name == "div" and out[-1].css.get("font-size") == "13px":
        out[-1].kids.append("　" + text)
    else:
        out.append(_note(text, "margin:0"))


def _titles(group: list) -> list:
    rows, year, thin = [], re.match(r"\d{4}-\d\d", group[0].text()), False
    for block in group:
        for line in block.tags()[1:]:
            text = line.text()
            thin |= "部分量低" in text
            text = re.sub(r"　?\(部分量低\)", "", text).strip()
            side = re.match(r"([東西])：(.*)", text, re.S)
            teams = "　".join(x.strip().replace(" ", "\u00a0") for x in (side[2] if side else text).split("・"))
            rows.append(f'<tr valign=top{_style(f"border-bottom:1px solid {LINE}")}>' + _td(f"<b>{side[1] + '區' if side else '總冠軍'}</b>", f"color:{NAVY}", " width=19%")
                        + _td(teams, "word-break:keep-all") + "</tr>")
    return [_h4((year[0] + " " if year else "") + "冠軍盤"), _note("Polymarket" + ("（部分量低）" if thin else ""), "margin:0 0 6px"), _table([], rows)]


def priced(blocks: list) -> list:
    """週日「市場已經押多少」:市場押、算意外,兩列對齊。"""
    out = []
    for block in blocks:
        breaks = [i for i, k in enumerate(block.kids) if isinstance(k, Node) and k.name == "br"]
        if block.name != "p" or len(breaks) != 2 or "什麼才算意外：" not in block.text():
            out.append(block)
            continue
        said, odd = ("".join(dump(k) if isinstance(k, Node) else k for k in part) for part in (block.kids[breaks[0] + 1:breaks[1]], block.kids[breaks[1] + 1:]))
        label = f"padding-left:0;font-size:15px;color:{NAVY}"
        rows = "".join(f"<tr valign=baseline>{_td(f'<b>{name}</b>', label, ' width=20%')}{_td(text)}</tr>" for name, text in (("市場押", said), ("算意外", odd.replace("什麼才算意外：", ""))))
        out += [Node("h3", f"margin:24px 0 0;font-size:19px;color:{INK}", block.kids[:breaks[0]]),
                parse(f'<table role=presentation cellpadding=3 style="width:100%;font-size:17px;line-height:1.7">{rows}</table>').kids[0]]
    return out


# ---------- 核對與套用 ----------

#: 段名開頭 → (重排, 刻意拿掉的字, 同一個整數可不可以合併成一次)
PARTS = {
    "天氣": (weather, "", False),
    "先看這裡": (forecast, "（）", False),
    "接下來的日子": (dates, "", True),
    "市場數字": (market, "", False),
    "預測市場": (polymarket, "括號代表 (↓↑0)", True),
    "台股關注": (ranking, "vs強勢轉弱/只有的日子共個交易：（）", False),
    "體育": (sports, "@：()賭盤", False),
    "市場已經押多少": (priced, "什麼才：", False),
}


def _apart(node: Node) -> str:
    """每一小段字中間隔開:相鄰兩格的數字不可黏成一個。"""
    return "".join(_apart(k) if isinstance(k, Node) else "" if k.startswith("<") else f"{k} " for k in node.kids)


def _facts(blocks: list, merge: bool) -> tuple[Counter, set]:
    """數字(連次數)與出現過的字。日期本來就要合併;`merge` 時整數也可以,百分比與小數仍要逐個都在。"""
    text = re.sub(r"[\s\u00a0,、；・　]|&nbsp;", " ", "".join(map(_apart, blocks)).replace("−", "-").replace(",", ""))
    plain = re.sub(r"\d{1,2}/\d{1,2}|(?<!\d)76\s?人", " ", text)      # 「費城76人」是隊名,勝率併進對戰表後只寫一次(12-30)
    numbers = re.findall(r"\d+\.\d+|\d+(?=%)" if merge else r"\d+(?:\.\d+)?", plain)
    return Counter(numbers), set(re.findall(r"\d{1,2}/\d{1,2}|\d+(?:\.\d+)?|[^\s\d.%]", text))


def rearrange(name: str, blocks: list) -> list:
    """重排一段;數字少了、字不見了或出錯,都回原本那一段。"""
    part = next((v for k, v in PARTS.items() if name.startswith(k)), None)
    if part is None or not any(b.name == "table" or b.all("table") or name.startswith(("體育", "市場已經")) for b in blocks):
        return blocks
    build, gone, merge = part
    before = deepcopy(blocks)
    try:
        out = build(blocks)
        (count, seen), (now, there) = _facts(before, merge), _facts(out, merge)
        if not count - now and not seen - there - set(gone):
            return out
        why = "text_lost:" + "".join(sorted([*(count - now), *(seen - there - set(gone))]))[:40]
    except Exception as exc:  # noqa: BLE001 - 一張表排不了不影響其他段
        why = type(exc).__name__
    print(f"::warning::mail_table_kept:{name[:10]}:{why}", flush=True)
    return before
