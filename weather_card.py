"""信首的天氣:今天兩地各一行、一句建議、未來一週一行(2026-12-25 使用者選定的閱讀樣張)。

警特報、停班停課與颱風風雨門檻照舊完整顯示 —— 那是使用者要求的,不可因版面變短而消失。
"""
from __future__ import annotations

import html as htmllib

from brief_theme import INK, LINE, SUB, UP


def _week(locs: list) -> str:
    """未來七天白天高溫(兩地合併成範圍),降雨機率五成以上才標。依日期對齊:缺一天的地點不會錯位。"""
    days: dict = {}
    for loc in locs:
        for day in (loc.get("week") or [])[1:8]:
            if day.get("date") and isinstance(day.get("t_max"), (int, float)):
                days.setdefault(day["date"], []).append(day)
    out = []
    for date in sorted(days)[:7]:
        rows = days[date]
        low, high = min(r["t_max"] for r in rows), max(r["t_max"] for r in rows)
        rain = max((r["rain_prob"] for r in rows if isinstance(r.get("rain_prob"), (int, float))), default=0)
        out.append(f"{htmllib.escape(str(rows[0].get('wd') or ''))} {low}" + (f"–{high}" if high != low else "") + "°"
                   + (f"（雨 {rain}%）" if rain >= 50 else ""))
    return f'<div style="font-size:15px;line-height:1.6;color:{SUB};margin-top:4px;">未來一週白天高溫：{"、".join(out)}</div>' if out else ""


def _link(url: str, color: str, text: str) -> str:
    return (f'<br><a href="{htmllib.escape(url, quote=True)}" style="color:{color};text-decoration:none;font-weight:700;">'
            f"{htmllib.escape(text)}</a>")


def render(locs: list, alerts: list, notices: list, signal: str, advice: str, credit: str, href) -> str:
    """`notices` 是停班停課公告;`href` 是呼叫端的網址檢查。全部皆空回空字串。"""
    if not locs and not alerts and not notices:
        return ""
    today = "<br>".join(f"<b>{htmllib.escape(str(x['name']))}</b> {x['t_min']}–{x['t_max']}°　{htmllib.escape(str(x['label']))}　雨 {x['rain_prob']}%"
                        for x in locs) or "天氣資料暫缺"
    warn = "".join(_link(href(a.get("link")), UP if a.get("typhoon") else INK,
                         f"⚠ 氣象署：{a.get('title', '')}" + (f"（{'、'.join(map(str, a['counties']))}）" if a.get("counties") else ""))
                   for a in alerts)
    warn += f'<br><b style="color:{UP};">⚠ {htmllib.escape(signal)}</b>' if signal else ""
    warn += "".join(_link(href(n.get("link")), INK, str(n.get("title", ""))) for n in notices)
    said = f"<br>{advice}{credit}" if advice or credit else ""
    return (f'<div style="padding:0 0 12px;border-bottom:1px solid {LINE};margin:0 0 14px;font-size:16px;line-height:1.7;color:{INK};">'
            f"{today}{said}{warn}{_week(locs)}</div>")
