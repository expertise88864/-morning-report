"""週日「一週總覽」的四張圖(2026-12-28 使用者看過整封樣張同意)。資料進、HTML 出,不連網。

和平日的圖同一套:只用表格與底色、標題寫結論、長條從 0 開始、紅漲綠跌。畫不出來就回空字串,信裡原本的表格與句子照留。
"""
from __future__ import annotations

import datetime as dt
import statistics

from brief_theme import BAR, BAR_UP, DOWN, INK, LINE, SUB, UP
from mail_figures import _DAYS, _NOTE, _figure, _signed, _table

HEAD = f'style="{_NOTE};border-bottom:1px solid {INK}"'
ROW = f'style="border-bottom:1px solid {LINE}"'
#: 「美元兌台幣上漲」要多想一步,直接寫台幣升貶
_WORDS = {"USDTWD": ("台幣貶", "台幣升")}


def move(value: float | None, rate: bool = False, bold: bool = True) -> str:
    if value is None:
        return "—"
    text = _signed(value, 0 if rate else 1)
    tag = "b" if bold else "span"
    return f"<{tag} style=color:{SUB if not text.strip('0.') else UP if value > 0 else DOWN}>{text}{'bp' if rate else '%'}</{tag}>"


def _bar(value: float, scale: float, zero: float) -> str:
    """從 `zero`(%)往左右長的橫條;`scale` 是一單位佔幾 %。"""
    width = max(1, abs(value) * scale)
    return f'<div style="margin-left:{zero if value >= 0 else max(0, zero - width):.0f}%;width:{width:.0f}%;height:14px;background:{BAR_UP if value >= 0 else DOWN}"></div>'


def _ruler(values: list) -> tuple:
    left, right = max(0, -min(values)), max(0, *values)
    scale = 100 / ((left + right) or 1)
    return scale, left * scale


def _name(row: dict) -> str:
    return f'<td>{row["name"]}<div style="{_NOTE}">{row["shown"]}</div></td>'


def stocks(rows: list, year: str, span: str) -> str:
    """`rows`:week_overview.measure 的列。缺一週漲跌的列照列,長條留白、印「—」。"""
    known = [r for r in rows if r["week"] is not None]
    if len(known) < 3:
        return ""
    scale, zero = _ruler([r["week"] for r in known])
    body = f"<tr align=left {HEAD}><th width=29%>收盤</th><th></th><th width=19% align=right>一週</th><th width=21% align=right>{year}</th></tr>"
    for r in rows:
        body += (f'<tr valign=top {ROW}>{_name(r)}<td style="padding-top:9px">{_bar(r["week"], scale, zero) if r in known else ""}</td>'
                 f'<td align=right>{move(r["week"])}</td><td align=right>{move(r["ytd"], bold=False)}</td></tr>')
    up, flat = sum(round(r["week"], 1) > 0 for r in known), sum(not round(r["week"], 1) for r in known)
    down = len(known) - up - flat
    said = "全部上漲" if up == len(rows) else "全部下跌" if down == len(rows) else f"{up} 漲 {down} 跌"
    long = [r["ytd"] for r in rows if r["ytd"] is not None]
    rises = sum(v > 0 for v in long)
    total = "" if not long else f"，{year}全部上漲" if rises == len(long) else f"，{year}全部下跌" if not rises else f"，{year} {rises} 漲 {len(long) - rises} 跌"
    return _figure(f"這週{'' if said[0] == '全' else ' '}{said}{total}", f"往右漲、往左跌；{span}", _table(body, pad=2))


def others(rows: list, year: str) -> str:
    """利率、匯率、油金:單位不同,不共用一把尺,每列只和自己這一年的最低與最高比。"""
    if len(rows) < 2:
        return ""
    body = f"<tr align=left {HEAD}><th width=29%>收盤</th><th align=center>一年低→高</th><th width=19% align=right>一週</th><th width=20% align=right>{year}</th></tr>"
    for r in rows:
        digits, unit = 0 if r["high"] >= 50 else 1, "%" if r["rate"] else ""
        word = _WORDS.get(r["key"])
        extra = f'<div style="{_NOTE}">{word[r["week"] < 0]}</div>' if word and round(r["week"] or 0, 1) else ""
        body += (f'<tr valign=top {ROW}>{_name(r)}'
                 f'<td style="padding:8px 3px 3px"><div style=background:{LINE}><div style="margin-left:{min(.93, r["place"]) * 100:.0f}%;width:7%;height:14px;background:{BAR}"></div></div>'
                 f'<table role=presentation cellpadding=0 cellspacing=0 style="width:100%;{_NOTE}"><tr><td>{r["low"]:,.{digits}f}{unit}</td><td align=right>{r["high"]:,.{digits}f}{unit}</td></tr></table></td>'
                 f'<td align=right>{move(r["week"], r["rate"])}{extra}</td><td align=right>{move(r["ytd"], r["rate"], False)}</td></tr>')
    return _figure(_others_title(rows), "藍色塊是現在的位置，每一列只和自己比。利率 1bp＝0.01 個百分點", _table(body, pad=2))


def _others_title(rows: list) -> str:
    said = []
    for r in rows:
        if .1 < r["place"] < .9:
            continue
        high = r["place"] >= .9
        said.append(f"台幣接近一年最{'弱' if high else '強'}" if r["key"] == "USDTWD" else f"{r['name'].replace(' ', '')}接近一年最{'高' if high else '低'}")
    return "，".join(said) or "利率、匯率、油金都在一年區間的中段"


def daily(days: dict, start: float, sox: list, monday: dt.date, usual: float | None) -> str:
    """加權每天的漲跌幅與點數,下面寫前一晚的費半。`days` 是證交所的 {日期: (收盤, 成交, 點數)}。"""
    if len(days) < 2:
        return ""
    moves, before = {}, start
    for day in sorted(days):
        close, _, points = days[day]
        moves[day] = ((close / before - 1) * 100, points)
        before = close
    scale, zero = _ruler([p for p, _ in moves.values()])
    nights = [(b[0], (b[1] / a[1] - 1) * 100, a[0]) for a, b in zip(sox, sox[1:])]
    body = "<tr><td width=16%></td><td></td><td width=20%></td><td width=22%></td></tr>"
    for n in range(5):
        day = monday + dt.timedelta(days=n)
        label = f'<td style="padding:6px 0 0"><b>週{_DAYS[n]}</b></td>'
        when = f'<td style="{_NOTE}">{day.month}/{day.day}</td>'
        if str(day) not in moves:
            body += f'<tr valign=top>{label}<td colspan=3 style="padding:6px 0 0;color:{SUB}">休市</td></tr><tr {ROW}>{when}<td colspan=3></td></tr>'
            continue
        pct, points = moves[str(day)]
        eve = day - dt.timedelta(days=1 if day.weekday() else 3)          # 開盤前最近一個美股該收盤的日子
        last = next((x for x in nights if x[0] == str(eve)), None)
        us = f"{'前一晚' if day.weekday() else '上週五'}費半 {_signed(last[1], 1)}%" if last else ""
        body += (f'<tr valign=top>{label}<td style="padding:10px 0 0">{_bar(pct, scale, zero)}</td>'
                 f'<td align=right style="padding:6px 0 0">{move(pct)}</td><td align=right style="padding:6px 0 0">{_signed(points)}</td></tr>'
                 f'<tr valign=top {ROW}>{when}<td colspan=3 style="padding:0 0 6px;{_NOTE}">{us}</td></tr>')
    note = "加權每天的漲跌幅與點數" + (f"；平常一天約 ±{usual:.1f}%" if usual else "")
    return _figure(_daily_title(moves, start, before), note, _table(body))


def _daily_title(moves: dict, start: float, end: float) -> str:
    week, total, count = (end / start - 1) * 100, end - start, len(moves)
    big = sum(abs(p) >= 2 for p, _ in moves.values())
    if big >= 3 and abs(week) < 2:            # 每天大震盪、一週卻沒走多遠
        return f"{count} 天{'都' if big == count else f'有 {big} 天'}漲跌超過 2%，一週合計只{'漲' if week > 0 else '跌'} {abs(week):.1f}%"
    up = sum(points > 0 for _, points in moves.values())
    how = f"{count} 天都漲" if up == count else f"{count} 天都跌" if not up else f"{count} 天 {up} 漲 {count - up} 跌"
    return f"{how}，一週合計{'漲' if total > 0 else '跌'} {abs(total):,.0f} 點"


def top_sectors(found: dict, total: float) -> tuple:
    """(拖累與撐盤各最多三類, 其餘合計);加總等於指數漲跌。"""
    rows = sorted(found["sectors"], key=lambda r: r[1])
    keep = [r for r in rows[:3] if r[1] < 0] + [r for r in rows[-3:] if r[1] > 0]
    least = max(20, .03 * max(abs(r[1]) for r in rows))
    keep = sorted((r for r in keep if abs(r[1]) >= least), key=lambda r: r[1], reverse=total > 0)
    return keep, total - sum(r[1] for r in keep)


def sectors(found: dict, total: float) -> str:
    if not found:
        return ""
    keep, rest = top_sectors(found, total)
    if not keep:
        return ""
    lead, own, way = keep[0], found["tsmc"], "漲" if total > 0 else "跌"
    if lead[0] == "半導體" and lead[1] * total > 0:
        title = f"加權{way} {abs(total):,.0f} 點，半導體占 {abs(lead[1]):,.0f} 點" + (f"，台積電一檔 {abs(own):,.0f} 點" if own * total > 0 else "")
    else:
        title = f"{lead[0]}只占大盤 {lead[2]:.0f}%，" if lead[2] < 15 else f"{lead[0]}"
        title += f"{'拉高' if lead[1] > 0 else '拖累'}最多：{abs(lead[1]):,.0f} 點"
    big, body = max(abs(v) for v in [rest, *(r[1] for r in keep)]), ""
    for name, points, _, pct in [*keep, ("其他類股合計", rest, None, None)]:
        colour = UP if points > 0 else DOWN
        bar = f'<div style="width:{max(2, round(abs(points) / big * 100))}%;height:14px;background:{BAR_UP if points > 0 else DOWN};margin:0 0 0 {"auto" if points < 0 else "0"}"></div>'
        small = f'<span style="{_NOTE}"> {_signed(pct, 1)}%</span>' if pct is not None else ""
        body += (f'<tr><td width=42% style="padding:3px 0">{name}{small}</td><td width=20% style="border-right:1px solid {INK}">{bar if points < 0 else ""}</td>'
                 f'<td width=20%>{bar if points >= 0 else ""}</td><td width=18% align=right><b style=color:{colour}>{_signed(points)}</b></td></tr>')
    return _figure(title, "讓加權漲跌幾點（估算）；灰字是類股一週漲跌", _table(body), "14px 0 24px")


def usual_day(closes: list) -> float | None:
    """過去一年加權單日漲跌幅的中位數。"""
    year = closes[-253:]
    moves = [abs(b[1] / a[1] - 1) * 100 for a, b in zip(year, year[1:])]
    return statistics.median(moves) if len(moves) > 100 else None


def months(closes: list, today: dt.date, name: str = "加權", count: int = 12) -> str:
    """這一年每個月漲跌:每月第一個週日放一次(2026-12-30 使用者同意)。15 日以前不畫當月:只有幾天的月份不該和整個月並排。"""
    end: dict = {}
    for day, value in closes:
        end[day[:7]] = (day, value)
    now = today.isoformat()[:7]
    keys = [k for k in sorted(end) if k < now or k == now and today.day > 15][-count - 1:]
    if len(keys) < 7:
        return ""
    rows = [(k, (end[k][1] / end[p][1] - 1) * 100) for p, k in zip(keys, keys[1:])]
    n, values = len(rows), [round(v, 1) for _, v in rows]
    scale = 90 / ((max(0, *values) + max(0, *(-v for v in values))) or 1)

    def cell(v: float, top: bool) -> str:
        if (v >= 0) != top:
            return "<td></td>"
        bar = f'<div style="margin:0 3px;height:{max(2, round(abs(v) * scale))}px;background:{BAR_UP if v > 0 else DOWN if v < 0 else SUB}"></div>'
        return f"<td>{_signed(v) + bar if top else bar + _signed(v)}</td>"
    body = ("<tr valign=bottom>" + "".join(cell(v, True) for v in values) + f"</tr><tr><td colspan={n} style=height:1px;background:{INK}></td></tr>"
            + "<tr valign=top>" + "".join(cell(v, False) for v in values) + f"</tr><tr style=color:{SUB}>" + "".join(f"<td>{int(k[5:])}</td>" for k, _ in rows) + "</tr>")
    best, worst = max(rows, key=lambda r: r[1]), min(rows, key=lambda r: r[1])
    last = end[keys[-1]][0]
    note = ("一根是一個月，漲跌 %。" + (f"最好 {int(best[0][5:])} 月 {_signed(best[1], 1)}%，" if best[1] > 0 else "") + f"最差 {int(worst[0][5:])} 月 {_signed(worst[1], 1)}%"
            + (f"；{int(last[5:7])} 月算到 {int(last[5:7])}/{int(last[8:10])}" if keys[-1] == now else ""))
    whole = rows[0][0][5:] == "01" and n == 12
    return _figure(_months_title(f"{name} {rows[0][0][:4]} 年" if whole else f"{name}近 {n} 個月", values, (end[keys[-1]][1] / end[keys[0]][1] - 1) * 100),
                   note, _table(body, 13, css=";text-align:center"))


def _months_title(span: str, values: list, total: float) -> str:
    n, up, way = len(values), values[-1] > 0, "漲" if values[-1] > 0 else "跌"
    run = next((i for i, v in enumerate(reversed(values)) if v * (1 if up else -1) <= 0), n)
    title = f"{span}{'漲' if total > 0 else '跌'} {abs(total):.1f}%" if abs(total) >= .05 else f"{span}幾乎沒漲沒跌"
    if run == n:
        return f"{title}，每個月都{way}"
    if run >= 3:
        return title + (f"，但最近 {run} 個月連{way}" if up != (total > 0) else f"，最近 {run} 個月都在{way}")
    return f"{title}，{sum(v > 0 for v in values)} 個月漲、{sum(v < 0 for v in values)} 個月跌"
