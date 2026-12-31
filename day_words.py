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
        days = _DAY.findall(before)
        truth = closes.get(tuple(map(int, days[-1]))) if days else None
        said = float(m["n"].replace(",", ""))
        if (not truth or abs(said - truth) < 2 or figure_guard._IF.search(before) or figure_guard._in_link(text, m.start())
                or re.search(r"昨|前一|今[早天日]", before[before.rfind("/"):]) or not any(abs(said - c) < 2 for c in closes.values())):
            return m[0]
        if m["back"] and truth < said:        # 沒有站回去:數字不是唯一的錯,不猜
            return m[0]
        log.append(m[0])
        return f"{m['head']}收在 {truth:,.0f} 點" + (f"、{m['back']} {said:,.0f} 點" if m["back"] else "")
    return _CLOSE.sub(fix, text)


def _yesterday(text: str, closes: dict, session: str, name: str, log: list) -> str:
    """有一處「前日」後面的收盤或漲跌點數就是最近一個交易日的,整封信的「前日」才都是在說那一天。"""
    now = closes.get((int(session[5:7]), int(session[8:10]))) if session else None
    past = [closes[d] for d in closes]
    move = abs(now - past[-2]) if now and len(past) > 1 else 0
    told = [float(n.replace(",", "")) for m in _BEFORE.finditer(text)
            for n in re.findall(r"\d[\d,]*(?:\.\d+)?", re.split(r"[。；，\n]", text[m.end():m.end() + 30])[0])]
    if not now or not any(abs(n - now) < 2 or (move >= 20 and abs(n - move) < 2) for n in told):
        return text

    def fix(m: re.Match) -> str:
        if figure_guard._in_link(text, m.start()):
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
