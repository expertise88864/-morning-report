"""信裡的圖(2026-12-28 使用者:圖表比一堆字清楚)。寄出前最後一步放進排好版的信。

只用表格與底色,不用圖檔:Gmail 會擋圖片,也不支援 SVG。標題由程式從數字寫出結論,數字只用當天已經取得的資料;
原本的文字一個字都不動。每張圖各自失敗、各自略過;整封超過 `LIMIT` 時從排在後面的圖開始不放。
長條一律從 0 開始;紅綠只代表漲跌,其餘用深藍與中藍,而且說明寫位置不寫深淺(深色模式會把深淺對調)。
"""
from __future__ import annotations

from copy import deepcopy
import datetime as dt
import re

from base_rates import measure
from brief_theme import DOWN, INK, LINE, NAVY, SUB, UP
from email_inline import Node, dump, parse
from mail_spec import TINT
import mail_tidy

#: 放圖之後整封的上限。Gmail 超過約 102KB 會剪信;排好版之後不會再加東西,留 3KB
LIMIT = 99_000
BLUE, PALE_UP, PALE_DOWN = "#6c93c4", "#fbe1e2", "#e2f1e8"
_DAYS = "一二三四五六日"
_NOTE = f"font-size:13px;color:{SUB}"


# ---------- 小元件 ----------

def _figure(title: str, note: str, body: str, margin: str = "0 0 24px") -> str:
    return (f'<div style="margin:{margin}"><div style="margin:0 0 4px;line-height:1.5;font-weight:700;color:{NAVY}">{title}</div>'
            + (f'<div style="margin:0 0 6px;{_NOTE}">{note}</div>' if note else "") + body + "</div>")


def _table(body: str, size: int = 15, gap: int = 0, pad: int = 0, css: str = "") -> str:
    return (f'<table role=presentation cellpadding={pad} cellspacing={gap} style="width:100%;table-layout:fixed;'
            f'{"" if gap else "border-collapse:collapse;"}font-size:{size}px;line-height:1.5{css}">{body}</table>')


def _signed(value: float, digits: int = 0) -> str:
    text = f"{value:+,.{digits}f}"
    return text.replace("-", "−") if float(f"{value:.{digits}f}") else f"{0:.{digits}f}"


def _day(text: str) -> dt.date:
    return dt.date.fromisoformat(str(text)[:10])


def _blocks(cell: Node, name: str) -> list:
    """段名開頭是 `name` 的那一段(不含段名);空字串是第一個段名之前。"""
    out, on = [], not name
    for kid in cell.tags():
        if kid.name == "h2":
            if on:
                break
            on = kid.text().strip().startswith(name)
        elif on:
            out.append(kid)
    return out


def _put(parent: Node, at: Node, html: str, after: bool = True) -> bool:
    i = next(i for i, k in enumerate(parent.kids) if k is at) + after
    parent.kids[i:i] = parse(html).kids[:-1]          # 最後一個是空字串
    return True


def _holder(blocks: list, words: str) -> tuple:
    """寫著 `words` 的最內層標籤與包著它的標籤;直接在最外層的回 (None, 標籤)。"""
    for block in blocks:
        parent, node = None, block
        while words in node.text():
            inner = next((k for k in node.tags() if words in k.text() and k.name in ("div", "p")), None)
            if inner is None:
                return parent, node
            parent, node = node, inner
    return None, None


# ---------- 天氣:一週溫度條 ----------

def week_days(places: list) -> list:
    """[(日期, 低溫, 高溫, 降雨)];兩地取較極端的。缺低溫的那一天不列。"""
    days: dict = {}
    for place in places or []:
        for day in (place.get("week") or [])[1:8]:
            if day.get("date") and all(isinstance(day.get(k), (int, float)) for k in ("t_min", "t_max")):
                days.setdefault(day["date"], []).append(day)
    out = []
    for date in sorted(days)[:7]:
        rain = [d["rain_prob"] for d in days[date] if isinstance(d.get("rain_prob"), (int, float))]
        out.append((_day(date), min(d["t_min"] for d in days[date]), max(d["t_max"] for d in days[date]), max(rain) if rain else None))
    return out


def _week_title(days: list) -> str:
    drop, at = min(((b[2] - a[2], b) for a, b in zip(days, days[1:])), key=lambda x: x[0])
    cold, hot = min(days, key=lambda d: d[1]), max(days, key=lambda d: d[2])
    wet = [d for d in days if d[3] is not None and d[3] >= 50]
    said = []
    if drop <= -5:
        said.append(f"週{_DAYS[at[0].weekday()]}變冷：最高 {at[2]} 度、最低 {at[1]} 度")
    elif cold[1] <= 14:
        said.append(f"週{_DAYS[cold[0].weekday()]}最冷，最低 {cold[1]} 度")
    elif hot[2] >= 33:
        said.append(f"週{_DAYS[hot[0].weekday()]}最熱，最高 {hot[2]} 度")
    if len(wet) >= 5:
        said.append("幾乎天天可能下雨")
    elif wet:
        said.append("、".join(f"週{_DAYS[d[0].weekday()]}" for d in wet) + "可能下雨")
    return "；".join(said) or f"未來一週 {cold[1]} 到 {hot[2]} 度"


def weather(cell: Node, data: dict) -> bool:
    """換掉「未來一週」那張小表:多了每天的低溫,高溫與降雨照舊。"""
    box = next(b for b in _blocks(cell, "") if b.all("table"))
    old = [k for k in box.tags() if k.name == "table"][1]
    note = box.tags()[box.tags().index(old) - 1]
    days = week_days(data.get("weather"))
    if len(days) != len(old.all("tr")[0].tags()) - 1 or len(days) < 4 or "未來一週" not in note.text():
        return False
    low, high = min(d[1] for d in days), max(d[2] for d in days)
    scale = min(4, 54 / max(1, high - low))

    def tds(cells: list) -> str:
        return "".join(f"<td{f' style=background:{TINT}' if d[3] is not None and d[3] >= 50 else ''}>{c}</td>" for c, d in zip(cells, days))

    def bar(d: tuple) -> str:
        return (f"<div style=height:{round((high - d[2]) * scale)}px></div>{d[2]}"
                f'<div style="width:14px;height:{max(4, round((d[2] - d[1]) * scale))}px;margin:0 auto;background:{NAVY}"></div>{d[1]}')
    label = f"<td align=left style={_NOTE}>"
    body = (f"<tr style={_NOTE}><td width=13%></td>{tds([_DAYS[d[0].weekday()] for d in days])}</tr><tr valign=top>{label}氣溫</td>{tds([bar(d) for d in days])}</tr>"
            f"<tr>{label}雨 %</td>" + tds(["–" if d[3] is None else f"<b>{d[3]}</b>" if d[3] >= 50 else str(d[3]) for d in days]) + "</tr>")
    _put(box, old, _figure(_week_title(days), "未來一週：條頂是高溫、條底是低溫（°C），兩地取極端值", _table(body, pad=2, css=";text-align:center"), "14px 0 0"))
    box.kids = [k for k in box.kids if k is not old and k is not note]
    return True


# ---------- 今天的判斷:每一次的結果 ----------

def after(cell: Node, data: dict) -> bool:
    """大漲(大跌)之後隔天的每一次,由低到高;接在同一句歷史對照後面。"""
    found = measure(data.get("history"), data.get("pct"))
    if not found:
        return False
    parent, node = _holder(_blocks(cell, "今天的判斷"), f"以上共 {found['n']} 次")
    if parent is None:
        return False
    moves, n, rises = sorted(found["moves"]), found["n"], found["rises"]
    scale = 84 / (max(0, moves[-1]) + max(0, -moves[0]))
    falls = [m for m in moves if m <= 0]

    def half(side: list, up: bool) -> str:
        blank = f"<td colspan={n - len(side)}></td>" if n > len(side) else ""
        bars = "".join(f"<td><div style=height:{max(2, round(abs(m) * scale))}px;background:{UP if up else DOWN}></div></td>" for m in side)
        return f'<tr valign={"bottom" if up else "top"}>{blank + bars if up else bars + blank}</tr>'
    chart = _table(half(moves[len(falls):], True) + f"<tr><td colspan={n} style=height:1px;background:{INK}></td></tr>" + half(falls, False), 1, 1)
    words = [f"<td style=color:{DOWN}>沒漲 {len(falls)} 次，最差 {_signed(moves[0], 1)}%</td>" if falls else "",
             f"<td align=right style=color:{UP}>漲 {rises} 次，最好 {_signed(moves[-1], 1)}%</td>" if rises else ""]
    kind = ("大" if found["level"] >= 2 else "") + ("漲" if found["up"] else "跌")
    again = rises if found["up"] else n - rises
    title = f"{kind}後隔天，{n} 次有 {again} 次續{kind[-1]}" if again * 2 >= n else f"{kind}後隔天，{n} 次有 {n - again} 次{'沒有續漲' if found['up'] else '反彈'}"
    return _put(parent, node, _figure(title, f"加權單日{kind[-1]} {found['level']:g}% 以上的隔天，一條是一次；平常隔天漲的機會 {found['usual']}%",
                                      chart + _table(f"<tr>{''.join(words)}</tr>"), "12px 0"))


# ---------- 接下來的日子:三週月曆 ----------

#: (標題裡的字, 格子裡的短名, 影響大不大);由上往下第一個符合的
_SHORT = (("台股與美股休市", "台美休市", None), ("台股休市", "台股休市", None), ("美股休市", "美股休市", None),
          ("台灣消費者物價", "台灣 CPI", True), ("美國消費者物價", "美國 CPI", True), ("非農", "美國非農", True), ("個人消費支出", "美國 PCE", True),
          ("生產者物價", "美國 PPI", False), ("零售銷售", "美國零售", False), ("職缺", "美國職缺", False), ("歐洲央行", "歐洲央行", True),
          ("景氣燈號", "景氣燈號", False), ("台灣採購經理人", "台灣 PMI", False), ("進出口", "台灣出口", False), ("外銷訂單", "外銷訂單", True),
          ("會議紀要", "Fed 紀要", True), ("FOMC", "Fed 利率", True), ("台積電法說", "台積法說", True), ("季度調整", "指數調整", False),
          ("稀土管制", "稀土管制", True), ("美國國內生產毛額", "美國 GDP", False), ("台灣國內生產毛額", "台灣 GDP", True), ("台灣GDP", "台灣 GDP", True), ("美國GDP", "美國 GDP", False))


def events(rows: list, today: dt.date) -> dict:
    """{日期: [(短名, 影響大/小/休市)]}。`rows` 是信裡那張表的 (日期字, 標題);沒有短名的寫「見下表」。"""
    out: dict = {}
    for when, title in rows:
        found = re.findall(r"(\d{1,2})/(\d{1,2})", when)
        if not found:
            continue
        ends = [dt.date(today.year + ((int(m), int(d)) < (today.month, today.day)), int(m), int(d)) for m, d in found[:2]]
        name, big = next(((n, b) for word, n, b in _SHORT if word in title), ("見下表", False))
        day = ends[0]
        while day <= ends[-1]:
            if (name, big) not in out.setdefault(day, []):
                out[day].append((name, big))
            day += dt.timedelta(days=1)
    return out


def _date_title(found: dict, shown: list) -> str:
    def said(days: list) -> str:
        return "、".join(f"{d.month}/{d.day}" for d in days)
    load = {d: (sum(b is True for _, b in found[d]), sum(b is not None for _, b in found[d])) for d in found if d in shown}
    top = max(load.values(), default=(0, 0))
    busy = sorted(d for d, v in load.items() if v == top) if top[1] >= 2 else []
    closed = sorted(d for d in load if any(b is None for _, b in found[d]))
    parts = ([f"{said(busy)} 事情最多"] if 0 < len(busy) <= 3 else []) + ([f"{said(closed)} 休市"] if 0 < len(closed) <= 3 else [])
    return "；".join(parts) or "未來三週的大事"


def calendar(cell: Node, data: dict) -> bool:
    """三週月曆,每格寫短名;下面的清單照舊。週末有事才多一列。"""
    today, blocks = data.get("today"), _blocks(cell, "接下來的日子")
    table = next(b for b in blocks if b.name == "table")
    rows, last = [], ""
    for row in table.all("tr")[1:]:
        when, what = row.tags()
        last = when.text() if re.match(r"\d+/\d+", when.text()) else last
        rows.append((last, what.text()))
    if not today or len(rows) < 4:
        return False
    found = events(rows, today)
    start = today - dt.timedelta(days=today.weekday()) if today.weekday() < 5 else today + dt.timedelta(days=7 - today.weekday())
    grid = [[start + dt.timedelta(days=7 * w + i) for i in range(7)] for w in range(3)]
    body = f"<tr align=center style=color:{SUB}>" + "".join(f"<td>{x}</td>" for x in _DAYS[:5]) + "</tr>"

    def names(day: dt.date) -> str:
        return "".join(f"<div>{f'<b>{n}</b>' if big else n}</div>" for n, big in found.get(day, []))
    for week in grid:
        body += f'<tr valign=top style="border-top:1px solid {LINE}">'
        for day in week[:5]:
            label = "今天" if day == today else f"{day.month}/{day.day}" if day.day == 1 or day == start else str(day.day)
            label = f"<b style=color:{NAVY}>{label}</b>" if day == today else f"<span style=color:{SUB}>{label}</span>"
            body += f"<td{f' style=background:{TINT}' if any(b for _, b in found.get(day, [])) else ''}>{label}{names(day)}</td>"
        body += "</tr>"
        for day in week[5:]:
            if found.get(day):
                body += (f'<tr style="border-top:1px solid {LINE}"><td colspan=5><span style=color:{SUB}>{day.month}/{day.day}（{_DAYS[day.weekday()]}）</span>　'
                         + "、".join(f"<b>{n}</b>" if big else n for n, big in found[day]) + "</td></tr>")
    note = "粗體加底色是影響較大的；時間與前值在下面的表"
    return _put(cell, blocks[0], _figure(_date_title(found, [d for w in grid for d in w]), note, _table(body, 13, pad=2, css=f";border-bottom:1px solid {LINE}")), after=False)


# ---------- 市場數字:少見的漲跌、法人 ----------

def _unusual(series: list, days: int, value: float, rate: bool) -> bool:
    """這個漲跌在自己過去一年的同天數變動裡,是不是前兩成大。樣本不到 200 筆不判斷。"""
    closes = [v for _, v in series[-253:]]
    past = [abs((b - a) * 100 if rate else (b / a - 1) * 100) for a, b in zip(closes, closes[days:]) if a]
    return len(past) >= 200 and sum(p < abs(value) for p in past) / len(past) >= .8


def heat(cell: Node, data: dict) -> bool:
    """行情表裡,和同一個市場過去一年比算大的漲跌加底色。每個市場和自己比:VIX 動 5% 很平常,美元動 0.5% 就算大。"""
    from market_table import GROUPS
    keys = {name: (key, rate) for _, rows in GROUPS for name, key, _, rate in rows}
    blocks, marked = _blocks(cell, "市場數字"), 0
    table = next(b for b in blocks if b.name == "table")
    for row in table.all("tr"):
        cells = row.tags()
        name = "".join(k for k in cells[0].kids if isinstance(k, str)).replace("&amp;", "&").strip()
        if len(cells) != 5 or name not in keys:
            continue
        key, rate = keys[name]
        for spot, days in ((cells[2], 1), (cells[3], 5)):
            number = re.match(r"[+−-]?\d[\d.]*", spot.text())
            value = float(number[0].replace("−", "-")) if number else 0
            if value and _unusual((data.get("markets") or {}).get(key) or [], days, value, rate):
                spot.css = {"background": PALE_UP if value > 0 else PALE_DOWN, **spot.css}
                marked += 1
    note = next((b for b in blocks if b.text().startswith("利率的變化以 bp")), None)
    if not marked or note is None:
        return False
    note.kids[:0] = ["有底色的，和自己過去一年比算是大漲跌（前兩成）。"]
    return True


def flows(cell: Node, data: dict) -> bool:
    """三大法人買賣超;有大額對作的日子,下面再畫扣掉之後的。買賣不是漲跌,不用紅綠。"""
    facts = data.get("facts") or {}
    money, pair = facts.get("flows"), facts.get("offsets")
    if not money:
        return False
    parent, node = _holder(_blocks(cell, "市場數字"), "扣掉後外資" if pair else "全市場法人")
    if node is None:
        return False
    rows = [(k, money[k]) for k in ("外資", "投信", "自營商")]
    rest = [(k, money[k] - pair[k]) for k in ("外資", "投信")] if pair else []
    values = [v for _, v in rows + rest]
    left = max(0, -min(values))
    scale = 100 / ((left + max(0, *values)) or 1)

    def side(v: float) -> str:
        return "買超" if v > 0 else "賣超"

    def line(name: str, v: float) -> str:
        width = max(2, abs(v) * scale)
        start = left * scale - (width if v < 0 else 0)
        return (f'<tr><td>{name}</td><td><div style="margin-left:{min(98, max(0, start)):.0f}%;width:{width:.0f}%;height:16px;background:{NAVY if v > 0 else BLUE}"></div></td>'
                f"<td align=right><b>{_signed(v)}</b></td></tr>")
    foreign, now = money["外資"], rest[0][1] if rest else 0
    if rest:
        title = f"外資{side(foreign)} {abs(foreign):,.0f} 億，扣掉對作後約" + (f"剩 {abs(now):,.0f} 億" if foreign * now > 0 and abs(now) < abs(foreign) else f"{side(now)} {abs(now):,.0f} 億")
    else:
        title = f"外資{side(foreign)} {abs(foreign):,.0f} 億，投信{side(money['投信'])} {abs(money['投信']):,.0f} 億"
    day = _day(money["date"])
    head = "<tr><td width=20%></td><td></td><td width=18%></td></tr>"
    body = head + "".join(line(*r) for r in rows)
    if rest:
        body += f"<tr><td colspan=3 style=padding-top:6px;{_NOTE}>扣掉外資和投信等量對作的 {pair['n']} 檔（約）</td></tr>" + "".join(line(*r) for r in rest)
    return _put(parent or cell, node, _figure(title, f"{day.month}/{day.day} 上市現貨，億元；往右是買超，往左是賣超", _table(body, css=";line-height:1.7")))


# ---------- 預測市場:下次會議的機率,每週一根 ----------

def odds(cell: Node, data: dict) -> bool:
    """最近一次 Fed 會議裡機率最高的結果,過去四週同一天的機率。用信裡那張表的數字對回存檔的選項,對不上就不畫。"""
    blocks = _blocks(cell, "預測市場")
    table = next(b for b in blocks if b.name == "table")
    rows = table.all("tr")
    if not table.all("th") or not table.all("th")[0].text().startswith("Fed 決議"):
        return False
    meeting = rows[1].tags()
    link = meeting[0].all("a")[0]
    at, top = next((i, c.all("b")[0].text()) for i, c in enumerate(meeting) if i and c.all("b"))
    choice = rows[0].tags()[at].text()
    past = (data.get("odds") or {}).get("days") or {}
    end = _day(max(past))
    if not data.get("today") or (data["today"] - end).days > 1:
        return False
    match = [k for k, v in past[max(past)].get(link.attrs["href"], {}).items() if f"{v:g}%" == top]
    if len(match) != 1:
        return False
    days = [end - dt.timedelta(days=7 * i) for i in range(4, -1, -1)]
    values = [past.get(d.isoformat(), {}).get(link.attrs["href"], {}).get(match[0]) for d in days]
    if values[0] is None or sum(v is not None for v in values) < 4:
        return False

    def whole(v: float) -> int:
        return int(v + .5)
    bars = "".join('<td valign=bottom>–</td>' if v is None else
                   f'<td valign=bottom style="padding:0 8px"><b>{whole(v)}%</b><div style=height:{max(2, round(v * .84))}px;background:{NAVY if d == end else BLUE}></div></td>' for d, v in zip(days, values))
    names = "".join(f"<td>{'今天' if d == end else f'{d.month}/{d.day}'}</td>" for d in days)
    what = f"{link.text()}{re.sub(r'(?<=息)(?=[0-9])', ' ', choice).replace('碼+', ' 碼以上').replace('碼', ' 碼').replace('  ', ' ')}的機率"
    first, last = whole(values[0]), whole(values[-1])
    title = f"{what}，4 週從 {first}% 到 {last}%" if abs(values[-1] - values[0]) >= 5 else f"{what}，4 週來都在 {last}% 上下"
    return _put(cell, blocks[0], _figure(title, "Polymarket 的下注價格，每週同一天；長條從 0 開始",
                                        _table(f'<tr align=center>{bars}</tr><tr align=center style="color:{SUB};border-top:1px solid {INK}">{names}</tr>', 13)), after=False)


# ---------- 資金輪動:表內長條 ----------

def rotation(cell: Node, data: dict) -> bool:
    """每個類股名稱下面加一條 5 日漲跌的長條;全部從信裡那張表取數。"""
    blocks = _blocks(cell, "台股波段")
    at = next(i for i, b in enumerate(blocks) if b.name == "h4" and b.text().startswith("近 5 日資金輪動"))
    note, table = blocks[at + 1], blocks[at + 2]
    rows = [r.tags() for r in table.all("tr")[1:] if len(r.tags()) == 4]
    values = [float(r[1].all("b")[0].text().rstrip("%").replace("−", "-")) for r in rows]
    top = max(map(abs, values))
    if not top:
        return False
    for row, value in zip(rows, values):
        if value:
            row[0].kids += parse(f"<div style=width:{max(2, round(abs(value) / top * 100))}%;height:8px;background:{UP if value > 0 else DOWN}></div>").kids[:-1]
    note.kids.append("。長條是 5 日中位漲跌")
    return True


# ---------- 放進信裡 ----------

#: 由重要到次要;信太大時從後面開始不放
FIGURES = (("weather", weather), ("heat", heat), ("rotation", rotation), ("flows", flows), ("odds", odds), ("after", after), ("calendar", calendar))


def size(root: Node) -> int:
    return len(mail_tidy.fit(re.sub(r"\s*\n\s*", "\n", dump(root))).encode("utf-8"))


def place(root: Node, cell: Node, data: dict | None) -> list:
    """把圖放進 `cell`,回放上的名字。失敗或會超過大小的那一張還原。"""
    done = []
    for name, build in FIGURES if data else ():
        before = deepcopy(cell.kids)
        try:
            if build(cell, data) and size(root) <= LIMIT:
                done.append(name)
                continue
            why = ""
        except Exception as exc:  # noqa: BLE001 - 一張圖畫不出來不影響信
            why = type(exc).__name__
        cell.kids = before
        print(f"[figures] {name} 沒有放{f':{why}' if why else ''}", flush=True)
    return done
