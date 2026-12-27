"""價格看到哪一刻為止:夜盤與美股收盤之後的消息,還沒有任何價格反映過(2026-12-28 實信)。

12/28(一)的信寫「12 月 28 日夜盤跌 0.78%,已反映中國未公布的反制清單」:期交所把夜盤記在下一個交易日,
那一夜其實是 12/24 15:00 到 12/25 清晨 5 點,中國商務部 12/27 傍晚才發言。平常的週一也一樣,週五夜盤會寫成週一夜盤。
交易時間由程式算好給模型,寫錯的日期由程式改。不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
import re

import tw_holidays

_TPE = dt.timezone(dt.timedelta(hours=8))
_BOOKED = r"(?<![\d/])(?:{m}/{d}(?!\d)|{m}\s*月\s*{d}\s*日)\s*(?:[（(][^）)]{{1,4}}[）)])?\s*的?夜盤"
_LAST_NIGHT = re.compile(r"(?:昨晚|昨夜|昨日|今晨|今早|今天凌晨|今日凌晨)的?夜盤")
#: 內部用語:「美股上週五休市，跨市場訊號新鮮度未通過，今日只信台股本地訊號。」只留第一句
_JARGON = re.compile(r"[，；](?:且|但|而)?[^，。；\n|｜]{0,14}(?:新鮮度(?:未通過|不足|未達標?|偏低)|只信(?:任)?(?:台股|TW)[^，。；\n|｜]{0,8})(?=[，。；\n|｜]|$)")


def _day(value) -> dt.date | None:
    try:
        return dt.date.fromisoformat(re.sub(r"\D", "", str(value or ""))[:8])
    except ValueError:
        return None


def span(quotes: dict | None, today: str | None = None) -> dict:
    """`{"start", "end", "booked", "old"}`:夜盤從哪天傍晚到哪天清晨、記在哪一天;日期對不上時回空字典,不猜。"""
    quotes = quotes or {}
    now = _day(today or quotes.get("REPORT_DAY") or dt.datetime.now(_TPE).date())
    start, wrote = _day(quotes.get("LAST_TRADING_SESSION")), _day((quotes.get("NIGHT_TXF") or {}).get("date"))
    if not (now and start and wrote and start < now):
        return {}
    end = start + dt.timedelta(days=1)
    booked = tw_holidays.on_or_after(end)
    # 來源記的可能是清晨收盤那天(鉅亨),也可能是下一個交易日(期交所、FinMind)
    return {"start": start, "end": end, "booked": booked, "old": end < now} if wrote in (end, booked) else {}


def _md(day: dt.date) -> str:
    return f"{day.month}/{day.day}"


def label(quotes: dict | None, today: str | None = None) -> str:
    """信上數字旁的說明;今天清晨剛收的不用寫。"""
    night = span(quotes, today)
    return f"，{_md(night['end'])} 清晨收盤" if night.get("old") else ""


def prompt_note(quotes: dict | None, today: str | None = None) -> str:
    """夜盤的交易時間,以及「這之後的消息還沒有價格反映過」。"""
    night = span(quotes, today)
    if not night:
        return ""
    text = f"  交易時間: {_md(night['start'])} 15:00～{_md(night['end'])} 05:00(台北)\n"
    if not night["old"]:
        return text
    qqq = (quotes or {}).get("QQQ") or {}      # 行情沒更新時日期仍是舊的,等於不知道;真的休市 stale 是 False(外審 PR #137)
    us = None if qqq.get("stale") or qqq.get("error") else _day(qqq.get("date"))
    closes = f"台股 {_md(night['start'])} 13:30、夜盤 {_md(night['end'])} 清晨 5 點" + (f"、美股 {_md(us)} 收盤(台北隔天清晨)" if us else "")
    seen = max(night["end"], us + dt.timedelta(days=1)) if us else night["end"]
    # 美股收盤日讀不到就不替美股下結論:台股放長假時美股可能已經開過好幾天(外審 PR #136)
    who = "台股與美股都" if us else "台股"
    unknown = "" if us else "美股最近一次收盤是哪一天讀不到,不可寫美股有沒有反映。"
    return (text + f"  ※ 期交所把這一夜記在 {_md(night['booked'])},信上不可寫「{_md(night['booked'])} 夜盤」「昨晚夜盤」,寫「{_md(night['end'])} 清晨收盤的夜盤」。\n"
            f"  ※ 最後的價格:{closes}。{_md(seen)} 清晨以後才出現的消息,{who}還沒有交易過:"
            "不可寫「夜盤已反映」「夜盤先跌是因為」這些消息,要寫「台股開盤才會第一次反映」。" + unknown + "先看新聞的時間再下筆。\n")


def rewrite(text: str, quotes: dict | None, today: str | None = None) -> str:
    """把寫錯日期的夜盤改成真正的那一夜,並刪掉內部用語的半句。"""
    if not isinstance(text, str):
        return text
    text = _JARGON.sub("", text)
    night = span(quotes, today)
    if not night.get("old"):
        return text
    said = f"{_md(night['end'])} 清晨收盤的夜盤"
    if night["booked"] != night["end"]:
        text = re.sub(_BOOKED.format(m=night["booked"].month, d=night["booked"].day), said, text)
    return _LAST_NIGHT.sub(said, text)
