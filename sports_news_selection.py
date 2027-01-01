"""體育新聞在顯示上限之前的挑選;不推測比賽結果。"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Iterable, Mapping

from news_display_quality import unique
from sports_quality import about_tennis, news_allowed
from tennis_news_context import completed_preview


def stale_scorecard(title: str, today: dt.date) -> bool:
    """Only reject dated score-card titles, never general historical discussion."""
    if not re.search(r"\d+\s*[:：]\s*\d+", title):
        return False
    match = re.search(r"[（(](\d{1,2})/(\d{1,2})[）)]\s*(?:[|｜]|$)", title)
    if not match:
        return False
    dates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            dates.append(dt.date(year, int(match[1]), int(match[2])))
        except ValueError:
            continue
    if not dates:
        return False
    event = min(dates, key=lambda date: abs((date - today).days))
    return (today - event).days > 7


_DEAL = re.compile(r"交易|送走|換來|換回|換得|簽下|簽約|加盟|轉隊")
_TEAMS = re.compile("老鷹|塞爾提克|籃網|黃蜂|公牛|騎士|獨行俠|金塊|活塞|勇士|火箭|溜馬|快艇|湖人|灰熊|熱火|公鹿|灰狼|鵜鶘|尼克|雷霆|魔術|76人|太陽|拓荒者|國王|馬刺|暴龍|爵士|巫師"
                    "|道奇|洋基|大都會|紅襪|藍鳥|光芒|金鶯|守護者|老虎|皇家|雙城|白襪|太空人|水手|遊騎兵|運動家|天使|勇士|費城人|馬林魚|國民|釀酒人|小熊|紅雀|海盜|紅人|教士|巨人|響尾蛇|落磯")


_ONCE = re.compile(r"退休|引退|高掛球[鞋衣]|過世|辭世|病逝|禁賽|開刀|動手術|季後賽報銷|賽季報銷")
_COMMON = re.compile(r"中華職棒|職業棒球|大聯盟|小聯盟|明星賽|自由球員|總冠軍|職棒|球員|球星|球隊|球迷|生涯|元旦|宣布|確定|告別|台灣大賽|中信兄弟|樂天桃猿|統一7-ELEVEn獅|統一獅|富邦悍將|味全龍|台鋼雄鷹|" + _TEAMS.pattern)


def _people(title: str) -> set:
    """退休、受傷這類一個人只發生一次的事:標題裡可能是人名的連續三個中文字。"""
    if not _ONCE.search(title):
        return set()
    text = _COMMON.sub(" ", _ONCE.sub(" ", re.sub(r"\s+-\s+.*$", "", title)))
    return {run[i:i + 3] for run in re.findall(r"[\u4e00-\u9fff]{3,}", text) for i in range(len(run) - 2)}


def one_deal(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """同一隊的同一筆交易、同一個人的退休或受傷,只留寫得最完整的一則,其餘排到最後,別的消息不夠時才用(12-30:三則都是勇士換戴維斯;1-1:兩則都是吳明鴻退休)。"""
    told, spare = [], []
    for row in sorted(rows, key=lambda r: -len(re.sub(r"\s+-\s+.*$", "", r["title"]))):
        teams = (set(_TEAMS.findall(row["title"])) if _DEAL.search(row["title"]) else set()) | _people(row["title"])
        if any(teams & old for old in told):
            spare.append(row)
        else:                # 只記留下來的:備用那則順帶提到的球隊,不可擋掉別的交易(外審 PR #149)
            told.append(teams)
    return [r for r in rows if r not in spare] + [r for r in rows if r in spare]


def select(entries: Iterable[Mapping[str, Any]], now: dt.datetime,
           limit: int = 3, *, tennis_results=None, topic: str = "") -> tuple[list[dict[str, str]], dict[str, int]]:
    """挑選體育新聞:排除過期、重複與已有結果的預告;同時回傳各類排除的數量。"""
    if now.tzinfo is None:
        raise ValueError("sports selection requires timezone-aware report time")
    cutoff = now.astimezone(dt.timezone.utc) - dt.timedelta(hours=30)
    report = {"input": 0, "excluded": 0, "undated": 0, "duplicates": 0}
    candidates = []
    for entry in entries:
        report["input"] += 1
        title = re.sub(r"\s*_p\.?\d+(?=\s|$)", "", str(entry.get("title") or "")).strip()      # 「…10大事件 _p.4 - 中職」是同一篇的第幾頁
        if (not title or not news_allowed(entry) or (topic == "網球" and not about_tennis(title)) or stale_scorecard(title, now.date())
                or completed_preview(title, tennis_results, now)
                or re.match(r"^\s*[\[【]推薦[\]】]\s*(?:網球|MLB|NBA|中職|棒球)", title, re.I)):
            report["excluded"] += 1
            continue
        stamp = entry.get("published_parsed") or entry.get("updated_parsed")
        try:
            published = dt.datetime(stamp[0], stamp[1], stamp[2], stamp[3], stamp[4],
                                    stamp[5], tzinfo=dt.timezone.utc) if stamp else None
        except (ValueError, TypeError, OverflowError, IndexError, KeyError):
            published = None
        if published is not None and (published < cutoff or published > now + dt.timedelta(minutes=5)):
            report["excluded"] += 1
            continue
        if published is None:
            report["undated"] += 1
        candidates.append({"title": title, "link": str(entry.get("link") or ""),
                           "published_at": published.astimezone(dt.timezone(dt.timedelta(hours=8))).strftime('%m/%d %H:%M 台北') if published else ''})
    distinct = unique(candidates)
    report["duplicates"] = len(candidates) - len(distinct)
    chosen = one_deal(distinct)[:max(0, limit)]
    report["selected"] = len(chosen)
    return chosen, report
