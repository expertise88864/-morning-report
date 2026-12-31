"""日期要配對那一天的收盤;「前日」要寫成昨天(2026-12-31 實信)。

12/31 的信寫「12/30…當天加權指數收盤站回 38,774 點」:38,774 是 12/29 的收盤,12/30 收 39,076。
同一封有四處把昨天寫成「前日」,而「前日」一般是指前天。兩種都有唯一答案,寄出前由程式改;
條件句、新聞連結文字、數字對不上任何一天收盤的,都不動。純文字處理,由 `figure_guard.safe` 呼叫。
"""
from __future__ import annotations

import re

import figure_guard
import market_table
import session_wording

_DAY = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
_CLOSE = re.compile(r"(?P<head>(?:加權(?:指數)?|台股|大盤)[^。；，\n｜|\d]{0,6}?)(?P<verb>收盤|收在|收於|收)(?P<mid>價|為|是|在|於|報|\s)*"
                    r"(?P<back>站回|站上|收復|突破|守住|重回)?\s*(?P<n>\d{2},?\d{3})(?:\.\d+)?(?P<unit>\s*點)")
#: 「較前日」「目前日」「前日本首相」不是在說昨天的台股
_BEFORE = re.compile(r"(?<![目提較比與和同跟])前日(?=[^。；，\n｜|]{0,12}(?:收|漲|跌|單點|撐盤|作價|買超|賣超|成交|台股|加權|大盤|法人|外資|投信))(?!本)")

#: 日期後面又說了別天(「12/29 我們寫過，上週五加權收…」):數字是那一天的
_OTHER_DAY = re.compile(r"昨|前[一天日]|今[早天日]|[隔翌次][天日]|週[一二三四五六日]")
_OWN_WEEKDAY = re.compile(r"\s*[（(]\s*(?:週|星期)?[一二三四五六日]\s*[）)]")
#: 「收在 38,774 點以上」說的是界線,不是那天的收盤
_BOUND = re.compile(r"[^。；，\n]{0,4}(?:以上|以下|之上|之下|上方|下方|附近|支撐|壓力|關口|大關)")
_ABROAD = re.compile(r"日經|日股|韓股|KOSPI|美股|道瓊|費半|費城|那斯達克|標普|陸股|上證|港股|恒生|歐股")
#: 「前日」後面寫的加權收盤或漲跌點數;億元、日期、百分比都不算
_TOLD = re.compile(r"(?P<close>\d{2},?\d{3}(?:\.\d+)?)\s*點|[漲跌彈落挫揚](?:約|逾|達|了|\s)*(?P<move>\d[\d,]*(?:\.\d+)?)\s*點")


def _known(quotes: dict) -> tuple[dict, str]:
    """{(月, 日): 收盤} 與最近一個交易日。"""
    rows = {str(d)[:10]: float(c) for d, c, *_ in (quotes.get("MARKET_HISTORY") or {}).get("TAIEX") or [] if c}
    close, _, session = market_table._known(quotes, "TAIEX")
    if close and session:
        rows[session[:10]] = float(close)
    recent = sorted(rows)[-30:]
    return {(int(d[5:7]), int(d[8:10])): rows[d] for d in recent}, session[:10] if session else ""


def _dated(text: str, closes: dict, log: list) -> str:
    def fix(m: re.Match) -> str:
        before = figure_guard._before(text, m.start())
        days = list(_DAY.finditer(before))
        truth = closes.get((int(days[-1][1]), int(days[-1][2]))) if days else None
        said = float(m["n"].replace(",", ""))
        if (not truth or abs(said - truth) < 2 or figure_guard._IF.search(before) or figure_guard._in_link(text, m.start())
                or _OTHER_DAY.search(_OWN_WEEKDAY.sub("", before[days[-1].end():], count=1) + m["head"]) or _BOUND.match(text[m.end():]) or not any(abs(said - c) < 2 for c in closes.values())):
            return m[0]
        if m["back"] and truth < said:        # 沒有站回去:數字不是唯一的錯,不猜
            return m[0]
        log.append(m[0])
        return f"{m['head']}收在 {truth:,.0f} 點" + (f"、{m['back']} {said:,.0f} 點" if m["back"] else "")
    return _CLOSE.sub(fix, text)


def _yesterday(text: str, closes: dict, session: str, name: str, log: list) -> str:
    """有一處「前日」後面的收盤或漲跌點數就是最近一個交易日的、又沒有一處是別天的收盤,「前日」才都是在說那一天。"""
    now = closes.get((int(session[5:7]), int(session[8:10]))) if session else None
    past = [closes[d] for d in closes]
    move = abs(now - past[-2]) if now and len(past) > 1 else 0

    def skip(m: re.Match) -> bool:
        """連結文字、同一個分句在說國外股市,或同一句另外寫了「昨天」(那就真的在說前天)。"""
        front, back = figure_guard._before(text, m.start()), re.split(r"[。；;\n]", text[m.start():])[0]
        near = re.split(r"[，、]", front)[-1] + re.split(r"[，、]", back)[0]
        return figure_guard._in_link(text, m.start()) or bool(_ABROAD.search(near) or re.search(r"昨[天日]", front + back))
    told = [t for m in _BEFORE.finditer(text) if not skip(m)
            for t in _TOLD.finditer(re.split(r"[。；，\n]", text[m.end():m.end() + 30])[0])]
    shut = [float(t["close"].replace(",", "")) for t in told if t["close"]]
    moved = [float(t["move"].replace(",", "")) for t in told if t["move"]]
    if (not now or any(abs(n - c) < 2 < abs(n - now) for n in shut for c in past)
            or not (any(abs(n - now) < 2 for n in shut) or (move >= 20 and any(abs(n - move) < 2 for n in moved)))):
        return text

    def fix(m: re.Match) -> str:
        if skip(m):
            return m[0]
        log.append(text[m.start():m.end() + 8])
        return name
    return _BEFORE.sub(fix, text)


def correct(text: str, quotes: dict) -> tuple[str, list]:
    """回傳 (改正後文字, 改了哪些原文)。"""
    log: list = []
    closes, session = _known(quotes)
    if not closes:
        return text, log
    text = _dated(text, closes, log)
    name = session_wording.yesterday(quotes, str(quotes.get("REPORT_DAY") or "") or None)
    return _yesterday(text, closes, session, "昨天" if name == "昨日" else name, log), log
