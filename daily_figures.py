"""平日的三張圖(2026-12-30 使用者看過樣張同意):離看錯還有多遠、外資近 8 個交易日、AI 模型競賽這一個月。

和 `mail_figures` 同一套:只用表格與底色、標題由數字寫出結論、資料不夠就回空字串。純函式,不連網;放進信裡由 `mail_figures` 負責。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import statistics

from brief_theme import DOWN, INK, LINE, SUB, UP
from mail_figures import _NOTE, BAR, BLUE, _figure, _signed, _table

HEAD = f'style="{_NOTE};border-bottom:1px solid {INK}"'
ROW = f'style="border-bottom:1px solid {LINE}"'


def md(day) -> str:
    d = dt.date.fromisoformat(str(day)[:10])
    return f"{d.month}/{d.day}"


# ---------- 離看錯還有多遠 ----------

def targets(calls: list | None, markets: dict | None, opens: dict, today: dt.date) -> list:
    """還沒到期的價位條件,一個市場一列。同一邊有兩條時只留離現在最近的那一條。"""
    out, now = [], today.isoformat()
    for key, name in (("TAIEX", "加權"), ("2330", "台積電")):
        closes = [(str(d), float(v)) for d, v in (markets or {}).get(key) or [] if str(d) < now]
        if not closes or (today - dt.date.fromisoformat(closes[-1][0])).days > 12:      # 春節封關最長 11 天
            continue
        year = [v for _, v in closes[-253:]]
        moves = [abs(b / a - 1) * 100 for a, b in zip(year, year[1:]) if a]
        row = {"name": name, "last": closes[-1][1], "est": opens.get(key), "usual": statistics.median(moves) if len(moves) > 100 else 0}
        for op, pick in (("below", max), ("above", min)):
            open_ = [c for c in calls or [] if c.get("m") == key and c.get("op") == op and str(c.get("due") or "") >= now]
            if open_:
                c = pick(open_, key=lambda x: x["lv"])
                row[op] = (float(c["lv"]), c["due"], "今天" if c["on"] == now else md(c["on"]))
        out.append(row)
    return out


def bounds(rows: list) -> str:
    """一個市場一把尺:左端是「跌破」、右端是「站上」,藍色塊是開盤預估。昨收已經過線的那一邊不畫,文字那段會寫看錯了。"""
    near, body, over, drawn = [], "", [], []
    for r in rows:
        last, est, sides = r["last"], r.get("est"), {}
        for side, crossed in (("below", lambda v: v >= last), ("above", lambda v: v <= last)):
            if r.get(side) and not crossed(r[side][0]):
                sides[side] = r[side]
        if not sides:
            continue
        drawn.append(bool(est))
        away = {k: (v[0] / last - 1) * 100 for k, v in sides.items()}
        near += [(abs(v), r["name"], k, r.get("usual") or 0, sides[k][2]) for k, v in away.items()]
        over += [(r["name"], word, sides[k][0]) for k, word, past in (("below", "跌破", lambda v: est < v), ("above", "站上", lambda v: est > v))
                 if est and k in sides and past(sides[k][0])]
        shift = (est / last - 1) * 100 if est else 0
        far = max([abs(v) for v in away.values()] + ([abs(shift) * 1.25] if len(away) == 1 else []))      # 只有一邊有門檻:另一邊留一樣長
        a, b = away.get("below", -far), away.get("above", far)
        left = min(97, max(0, (shift - a) / (b - a) * 100 - 1.5))

        def end(side: str, word: str, align: str) -> str:
            if side not in sides:
                return f"<td align={align} style={_NOTE}>這邊沒有門檻</td>"
            level, due, said = sides[side]
            return (f'<td align={align}>{word} <b>{level:,.0f}</b> <span style="{_NOTE}">{_signed(away[side], 1)}%</span>'
                    f'<div style="{_NOTE}">{said}說的，{md(due)} 前</div></td>')
        body += (f'<tr><td colspan=2 style="padding-top:8px"><b>{r["name"]}</b> <span style="{_NOTE}">昨收 {last:,.0f}{f"，開盤預估 {est:,.0f}" if est else ""}</span>'
                 f'<div style="margin:4px 0;background:{LINE}"><div style="margin-left:{left:.0f}%;width:3%;height:14px;background:{BAR if est else BLUE}"></div></div></td></tr>'
                 f"<tr valign=top {ROW}>{end('below', '跌破', 'left')}{end('above', '站上', 'right')}</tr>")
    if not near:
        return ""
    gap, name, side, usual, who = min(near)
    title = (f"{over[0][0]}照預估開盤，就先{over[0][1]} {over[0][2]:,.0f} 的門檻" if over
             else f"{name}再{'跌' if side == 'below' else '漲'} {gap:.1f}%，{who}的判斷就算錯")
    mark = "藍色塊是" + ("今天的開盤預估" if all(drawn) else "開盤預估，沒有預估的用昨收" if any(drawn) else "昨天收盤")
    return _figure(title, f"兩端是門檻，收盤過了就算看錯；{mark}" + (f"。{name}平常一天漲跌約 {usual:.1f}%" if usual else ""), _table(body))


# ---------- 外資近 8 個交易日 ----------

def sessions(saved: dict | None, closes: list | None, last: str, days: int = 8) -> list:
    """[(日期, 外資億元, 加權漲跌 %)],由舊到新、到 `last` 為止;中間缺一天就只留缺口之後的。"""
    rows, closes = [], [(str(d), float(v)) for d, v in closes or [] if str(d) <= last]
    if not closes or closes[-1][0] != last:
        return []
    for before, now in reversed(list(zip(closes, closes[1:]))):
        money = (saved or {}).get(now[0]) or {}
        if "外資" not in money or len(rows) == days:
            break
        rows.append((now[0], money["外資"], (now[1] / before[1] - 1) * 100))
    return rows[::-1]


def foreign(rows: list, paired: float = 0) -> str:
    """線上買超、線下賣超,下面並列同一天的加權漲跌 —— 免得看成「外資買所以漲」。`paired`:最後一天和投信等量對作的金額。"""
    if len(rows) < 5:
        return ""
    n, values = len(rows), [r[1] for r in rows]
    up, down = max(0, *values), max(0, *(-v for v in values))
    if not round(up) and not round(down):
        return ""
    scale = 84 / (up + down)

    def cell(v: float, last: bool, top: bool) -> str:
        if not round(v):
            return "<td>0</td>" if top else "<td></td>"
        if (v > 0) != top:
            return "<td></td>"
        bar = f'<div style="margin:0 4px;height:{max(2, round(abs(v) * scale))}px;background:{BAR if last else BLUE}"></div>'
        number = _signed(v).replace(",", "")
        number = f"<b>{number}</b>" if last else number
        return f"<td>{number + bar if top else bar + number}</td>"

    def half(top: bool) -> str:
        return f"<tr valign={'bottom' if top else 'top'}>" + "".join(cell(v, i == n - 1, top) for i, v in enumerate(values)) + "</tr>"

    def label(i: int) -> str:
        day = rows[i][0]
        return md(day) if i in (0, n - 1) or day[5:7] != rows[i - 1][0][5:7] else str(int(day[8:10]))

    def tint(v: float) -> str:
        return UP if v > 0 else DOWN if v < 0 else SUB
    body = (half(True) + f"<tr><td colspan={n} style=height:1px;background:{INK}></td></tr>" + half(False)
            + f"<tr style=color:{SUB}>" + "".join(f"<td>{label(i)}</td>" for i in range(n)) + "</tr>"
            + f'<tr style="border-top:1px solid {LINE}"><td colspan={n} align=left style="{_NOTE};padding-top:4px">同一天加權指數漲跌 %</td></tr><tr>'
            + "".join(f"<td style=color:{tint(round(r[2], 1))}>{_signed(r[2], 1)}</td>" for r in rows) + "</tr>")
    same = sum((round(r[1]) > 0) == (r[2] > 0) for r in rows if round(r[1]) and round(r[2], 1))
    note = (f"上市現貨，億元；線上是買超、線下是賣超。{n} 天裡有 {same} 天和加權同方向"
            + (f"。最後一天約 {abs(paired):,.0f} 億是和投信等量對作" if paired else ""))
    return _figure(_foreign_title(values), note, _table(body, 13, css=";text-align:center"))


def _foreign_title(values: list) -> str:
    n, last, run = len(values), values[-1], 0
    for v in reversed(values):
        if v * last <= 0 or not round(v):
            break
        run += 1
    if run >= 3:
        return f"外資{'至少' if run == n else '連'} {run} 天{'買超' if last > 0 else '賣超'}，合計 {abs(sum(values[-run:])):,.0f} 億"
    total = sum(values)
    return (f"外資 {n} 天買 {sum(round(v) > 0 for v in values)} 賣 {sum(round(v) < 0 for v in values)}，"
            f"合計{'買超' if total > 0 else '賣超'} {abs(total):,.0f} 億")


# ---------- AI 模型競賽這一個月 ----------

def lead(days: dict, names: dict, today: dt.date, most: int = 3) -> str:
    """每週一格。領先者換人,或第一名四週變動 10 個百分點以上才放;`days` 是 {日期: {選項: 機率}}。"""
    cols = [today - dt.timedelta(days=7 * i) for i in range(4, -1, -1)]
    got = [days.get(d.isoformat()) or {} for d in cols]
    if not got[0] or not got[-1] or sum(map(bool, got)) < 4:
        return ""
    first, now = max(got[0], key=got[0].get), max(got[-1], key=got[-1].get)
    if first not in names or now not in names or first == now and abs(got[-1][now] - got[0].get(now, 0)) < 10:
        return ""
    peak = {k: max(g.get(k) or 0 for g in got) for k in names}
    rank = [k for k in sorted(names, key=lambda k: (-(got[-1].get(k) or 0), -peak[k])) if peak[k] >= 5][:most]
    if len(rank) < 2:
        return ""
    if first not in rank:
        rank[-1] = first

    def whole(v: float) -> int:
        return int(v + .5)

    def shade(v: float) -> str:      # 字色固定深色;深色模式整頁反色時仍看得到
        return ("", "#eaf1fa", "#cfdef0", "#aac4e3", "#8fb0d8")[sum(v >= x for x in (10, 30, 50, 75))]
    body = f'<tr align=center {HEAD}><td width=26%></td>' + "".join(f"<td>{'今天' if d == today else md(d)}</td>" for d in cols) + "</tr>"
    for k in rank:
        body += f"<tr align=center {ROW}><td align=left><b>{htmllib.escape(names[k])}</b></td>"
        for g in got:
            v = g.get(k)
            text = "–" if v is None else "不到 1%" if v < .5 else f"{whole(v)}%"
            tint = f" style=background:{shade(v)}" if v is not None and shade(v) else ""
            body += f"<td{tint}>{f'<b>{text}</b>' if v is not None and v == max(g.values()) else text}</td>"
        body += "</tr>"
    a, z = whole(got[0].get(now, 0)), whole(got[-1][now])
    if first != now:
        title = f"最佳 AI 模型：領先的從 {names[first]} 換成 {names[now]}，{z}%"
    else:
        always = {max(g, key=g.get) for g in got if g} == {now}
        title = f"最佳 AI 模型：{names[now]} {'一路領先' if always else '又回到領先'}，4 週從 {a}% {'升' if z > a else '降'}到 {z}%"
    return _figure(htmllib.escape(title), "Polymarket 的下注價格，每週同一天；粗體是當天第一名，底色越深機率越高", _table(body, 15, pad=5))
