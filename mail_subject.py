"""信件主旨與收件匣預覽(2026-12-30 使用者同意):當天的事寫最前面,報名與日期放最後。

原本每天都是「美股晨報 2026-12-30 (Wed) | QQQ … / TSM …」,手機的收件匣只看得到前 17 個字,十天都沒露出任何內容。
報名「台股晨報」「週日綜合」是固定用詞,給搜尋與篩選器用,不要改。純函式,不連網。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re

from brief_blocks import ACTION

NAME, SUNDAY = "台股晨報", "週日綜合"
#: 中文字寬;手機約看得到 17,電腦約 40
_LONG, _SHORT = 24, 6
_OPEN, _CLOSE = "《「『（(〈", "》」』）)〉"
#: 只說盤勢、沒有說發生什麼事的開頭;有新聞標題時先用新聞
_TONE = re.compile(r"^(?:今日|今天|昨日|昨天)?(?:台股|加權|大盤|開盤|指數|多空|外資|電子|權值|短線|盤勢)")


def width(text: str) -> float:
    return sum(1 if ord(c) >= 0x2E80 else 0.55 for c in text)


def first_clause(title: str) -> str:
    """第一個能單獨看懂的子句;書名號、括號裡與數字中間的逗號不算斷句。太短就接下一個子句。"""
    text = re.sub(r"\[([^\]\n]+)\]\([^)\s]*\)|\*\*|<[^>]+>", lambda m: m[1] or "", str(title or ""))
    text = re.sub(r"^\s*\d+[.、]\s*", "", " ".join(htmllib.unescape(text).split()))
    out, deep = "", 0
    for i, c in enumerate(text):
        deep += (c in _OPEN) - (c in _CLOSE and deep > 0)
        stop = c in "，；。！？｜" or c in ":：" and not re.match(r"\d", text[i + 1:i + 2]) or c == "," and not re.match(r"\d", text[i + 1:i + 2])
        if stop and deep <= 0 and width(out) >= _SHORT:
            break
        out += c
    return out.strip("，；。、：:,｜ ")


def event(headline: str, titles: list | None = None) -> str:
    """大標寫了發生什麼事就用大標;只講盤勢或操作時,改用第一則重點的標題。都不能用回空字串。"""
    def fits(text: str) -> bool:
        return _SHORT <= width(text) <= _LONG and not ACTION.search(text) and "資料不足" not in text
    lead = first_clause(headline)
    rest = [t for t in map(first_clause, titles or []) if fits(t)]
    if fits(lead) and not (_TONE.match(lead) and rest):
        return lead
    return rest[0] if rest else ""


def _dated(report_date: str) -> str:
    try:
        day = dt.date.fromisoformat(str(report_date)[:10])
    except ValueError:
        return str(report_date)
    return f"{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"


def _estimate(name: str, value, last=None, digits: int = 0) -> str:
    """「加權估 38,510 −0.7%」;和昨收差到離譜就只寫估值。"""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return ""
    text = f"{name} {value:,.{digits}f}"
    if isinstance(last, (int, float)) and last > 0 and abs(value / last - 1) < 0.2:
        move = f"{(value / last - 1) * 100:+.1f}".replace("-", "−")
        text += f" {move if move[1:] != '0.0' else '0.0'}%"
    return text


def weekday(quotes: dict, report_date: str) -> str:
    """平日主旨;寫不出事件就寫加權估值,再沒有就只留報名與日期。"""
    said, taiex = quotes.get("SAID") or {}, quotes.get("TAIEX_PRED") or {}
    what = event(said.get("headline"), quotes.get("TOP_TITLES")) or _estimate("加權估", taiex.get("pred_open"), taiex.get("last_close"))
    return "｜".join(x for x in (what, f"{NAME} {_dated(report_date)}") if x)


def preview(rows: list, mood: str = "") -> str:
    """收件匣第二行。`rows`:[(名稱, 估值, 昨收, 小數位)];波動偏大的日子先寫波動。"""
    parts = [x for x in (_estimate(*r) for r in rows) if x]
    return "　".join([mood, *parts] if mood and "波動偏大" in mood else [*parts, mood] if mood else parts)


_LEAD = re.compile(r"<h3>這週推動市場的事</h3>\s*<ul>(.*?)</ul>", re.S)


def sunday(page: str, report_date: str, watch: list | None = None) -> tuple[str, str]:
    """(主旨, 預覽)。`page` 是週日信的回顧段;`watch` 是下週有數字可以對的事 [{date, short}]。"""
    block = _LEAD.search(page or "")
    titles = [t for t in re.findall(r"<li><b>(.*?)</b>", block[1], re.S) if t != "還沒有答案"] if block else []
    total = re.search(r"台股一週[漲跌持平][^；。（<]*", page or "")
    what = event("", titles) or (total[0].strip() if total else "")
    soon = "、".join(f"{r['date'].month}/{r['date'].day} {r['short']}" for r in (watch or [])[:3])
    said = "　".join(x for x in (total[0].strip() if total and total[0].strip() != what else "", f"下週：{soon}" if soon else "") if x)
    return "｜".join(x for x in (what, f"{SUNDAY} {_dated(report_date)}") if x), said


def hidden(text: str) -> str:
    """收件匣預覽用、信裡看不到的那一行;沒有字就不放。"""
    return (f'<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;font-size:1px;line-height:1px;color:#f1f5f9;opacity:0;">{htmllib.escape(text)}</div>'
            if text else "")
