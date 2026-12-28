"""週日信的三段程式內容:市場已經押多少、本週最重要的一個風險、每月第一個週日的總經五面向(2026-12-28 使用者同意)。

接在本週成績單之後、回顧之前。每一段各自失敗;抓不到就少那一段,信照寄。
"""
from __future__ import annotations

import datetime as dt
import json
import re

import fomc_calendar
import macro_board
import priced_in
import week_review
import week_risk

#: 預測市場表裡的三場會議:和「市場已經押多少」講同一件事
_FED = re.compile(r"^Fed \d{4}年\d{1,2}月決議$")
_REVIEW = "本週回顧與下週展望"


def without_fed(rows: list) -> list:
    return [r for r in rows or [] if not _FED.match(str(r.get("label") or ""))]


def has_fed(html: str) -> bool:
    """「市場已經押多少」有寫到聯準會,預測市場表才不重複列。"""
    return bool(re.search(r"<h2>市場已經押多少</h2>(?:(?!<h2).)*?聯準會</b>", html, re.S))


def _tsmc(upcoming: list) -> dt.date | None:
    return min((e["date"] for e in upcoming or [] if "台積電法說" in str(e.get("title"))), default=None)


def _step(name: str, make, default):
    try:
        return make()
    except Exception as exc:  # noqa: BLE001 - 少一段不可讓週日信斷
        print(f"::warning::week_outlook_{name}:{type(exc).__name__}", flush=True)
        return default


def add(html: str, yf, get, closes: dict, upcoming: list, now: dt.datetime, memory_dir, ledger) -> tuple[str, list | None]:
    """(加上三段的 HTML, 寄出後要存的風險帳本)。帳本是 None 時不要動原檔。"""
    today = now.date()
    spot = closes["TSM"][-1][1] if closes.get("TSM") else None
    priced = _step("priced", lambda: priced_in.render(priced_in.load(yf, get, spot, today, (fomc_calendar.LAST_2026, *fomc_calendar.MEETINGS_2027), _tsmc(upcoming))), "")
    archive = _step("archive", lambda: week_review.open_archive(memory_dir, now), None)
    risk, left = _step("risk", lambda: week_risk.section(get, closes, archive, upcoming, week_risk.load_open(ledger), today), ("", None))
    facets = _step("facets", lambda: macro_board.render(dict(closes) | macro_board.fetch(get, yf, today)), "") if today.day <= 7 else ""
    extra = priced + risk + facets
    at = html.rfind("<h2", 0, html.index(_REVIEW)) if _REVIEW in html else len(html)
    return html[:at] + extra + html[at:], left


def save(path, rows: list | None, write) -> None:
    """寄出之後才存:沒寄出的風險下週不必對答案。"""
    if rows is None:
        return
    _step("save", lambda: write(path, json.dumps(rows, ensure_ascii=False, indent=1) + "\n"), None)
