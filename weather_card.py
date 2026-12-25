"""信首的天氣:今天兩地各一列、警示、一句建議、未來一週一天一欄(2026-12-25 使用者:天氣排版不好)。

警特報、停班停課與颱風風雨門檻照舊完整顯示 —— 那是使用者要求的,不可因版面變短而消失。
"""
from __future__ import annotations

import html as htmllib

from brief_theme import INK, LINE, SUB, UP


def _cells(row: list, style: str) -> str:
    return "<tr>" + "".join(f'<td style="{style}{extra}">{text}</td>' for text, extra in row) + "</tr>"


def _today(locs: list) -> str:
    """兩地各一列,氣溫、天氣、降雨上下對齊。"""
    return ('<table role="presentation" style="width:100%;border-collapse:collapse;">'
            + "".join(_cells([(f"<b>{htmllib.escape(str(x['name']))}</b>", "white-space:nowrap;"),
                              (f"<b>{x['t_min']}–{x['t_max']}°</b>", "padding-left:10px;white-space:nowrap;"),
                              (htmllib.escape(str(x["label"])), "padding-left:10px;"),
                              (f"雨 {x['rain_prob']}%", "padding-left:10px;text-align:right;white-space:nowrap;")],
                             f"padding:4px 0;font-size:16px;line-height:1.5;color:{INK};vertical-align:top;") for x in locs)
            + "</table>")


def _week(locs: list) -> str:
    """未來七天一天一欄:星期、白天高溫(兩地合併成範圍)、降雨機率。依日期對齊:缺一天的地點不會錯位。"""
    days: dict = {}
    for loc in locs:
        for day in (loc.get("week") or [])[1:8]:
            if day.get("date") and isinstance(day.get("t_max"), (int, float)):
                days.setdefault(day["date"], []).append(day)
    names, highs, rains = [], [], []
    for date in sorted(days)[:7]:
        rows = days[date]
        low, high = min(r["t_max"] for r in rows), max(r["t_max"] for r in rows)
        rain = max((r["rain_prob"] for r in rows if isinstance(r.get("rain_prob"), (int, float))), default=None)
        names.append((htmllib.escape(str(rows[0].get("wd") or "")), ""))
        highs.append((f"{low}" + (f"–{high}" if high != low else ""), ""))
        rains.append(("–" if rain is None else f"{rain}%", f"color:{INK};font-weight:700;" if rain is not None and rain >= 50 else ""))
    if not names:
        return ""
    base = "padding:2px 0;text-align:center;line-height:1.5;white-space:nowrap;"
    return (f'<div style="font-size:13px;line-height:1.5;color:{SUB};margin:12px 0 2px;">未來一週　白天高溫（°C）與降雨機率</div>'
            '<table role="presentation" style="width:100%;border-collapse:collapse;table-layout:fixed;">'
            + _cells(names, base + f"font-size:13px;color:{SUB};") + _cells(highs, base + f"font-size:15px;color:{INK};")
            + _cells(rains, base + f"font-size:13px;color:{SUB};") + "</table>")


def _link(url: str, color: str, text: str) -> str:
    return (f'<br><a href="{htmllib.escape(url, quote=True)}" style="color:{color};text-decoration:none;font-weight:700;">'
            f"{htmllib.escape(text)}</a>")


def render(locs: list, alerts: list, notices: list, signal: str, advice: str, credit: str, href) -> str:
    """`notices` 是停班停課公告;`href` 是呼叫端的網址檢查。全部皆空回空字串。"""
    if not locs and not alerts and not notices:
        return ""
    today = _today(locs) if locs else "天氣資料暫缺"
    warn = "".join(_link(href(a.get("link")), UP if a.get("typhoon") else INK,
                         f"⚠ 氣象署：{a.get('title', '')}" + (f"（{'、'.join(map(str, a['counties']))}）" if a.get("counties") else ""))
                   for a in alerts)
    warn += f'<br><b style="color:{UP};">⚠ {htmllib.escape(signal)}</b>' if signal else ""
    warn += "".join(_link(href(n.get("link")), INK, str(n.get("title", ""))) for n in notices)
    said = f'<div style="margin-top:6px;">{advice}{credit}</div>' if advice or credit else ""
    warn = f'<div style="margin-top:6px;">{warn.removeprefix("<br>")}</div>' if warn else ""
    return (f'<div style="padding:0 0 12px;border-bottom:1px solid {LINE};margin:0 0 14px;font-size:16px;line-height:1.7;color:{INK};">'
            f"{today}{warn}{said}{_week(locs)}</div>")
