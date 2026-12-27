"""新聞名額:哪些算昨天寫過、同一件大事最多占幾格、每個來源收幾則(2026-12-27)。

12 月的實信問題:
* 「兩個相同的數字」就當成昨天寫過 —— 美國第三季 GDP 因為 1.5 與 4 撞上前一天寫的模型定價而被刪掉。
* 名額按則數算 —— 12/26 必讀前 10 則有 5 則是同一部法案,中國在東部海域執法因此沒寫到。
* 每個來源只看最前面 10 則 —— 中央社國際只回溯約 6 到 9 小時,台灣白天發生的事看不到。

只決定哪些新聞交給模型看,不動任何計分。不連網、不呼叫模型。
"""
from __future__ import annotations

import collections
import math
import re

import week_themes

#: 一個來源最多收幾則(仍受 30 小時截止時間限制);查詢型來源與沒有日期的項目維持前 10 則。
PER_FEED, PER_QUERY = 50, 10
#: 同一件事在一個名額層最多占幾格;兩則標題的字詞(罕見字詞權重高)重疊到三成算同一件事。
PER_EVENT, SAME_EVENT = 2, 0.3
_NUMBER = re.compile(r"(?<![\d.])(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?")


def numbers(text: str) -> set[str]:
    """文字裡的數字;年份與四位數的股票代號(沒有千分位逗號)不算。"""
    found = _NUMBER.findall(str(text or ""))
    return {n.replace(",", "") for n in found if not re.fullmatch(r"20\d\d|\d{4}", n) or "," in n}


def _rare(number: str) -> bool:
    return len(number.replace(".", "").strip("0")) >= 3 or len(number.split(".")[0]) >= 4


class Told:
    """前一封信寫過什麼。相同數字要加上相同的字詞,或兩個都夠特別的數字,才算同一件事。"""

    def __init__(self, paragraphs: list):
        self.seen = [(numbers(p), week_themes.tokens(p)) for p in paragraphs]

    def told(self, title: str, summary: str = "") -> bool:
        # 標題裡沒有千分位的四位數也可能是點數(2648):對照前一封寫成 2,648 的那個數字
        plain = {n.replace(",", "") for n in _NUMBER.findall(f"{title} {summary[:300]}")}
        words = week_themes.tokens(title)
        for theirs, vocabulary in self.seen:
            same = plain & theirs
            if len(same) < 2 or not any("." in n for n in same):
                continue
            rare, shared = [n for n in same if _rare(n)], len(words & vocabulary)
            if len(rare) >= 2 or shared >= 4 or (
                    shared >= 2 and any("." in n and len(n.replace(".", "")) >= 4 for n in rare)):
                return True
        return False


def spread(items: list, limit: int, per_event: int = PER_EVENT, refill: bool = True) -> list:
    """依原順序取 `limit` 則,同一件事超過 `per_event` 則的先讓位;位子有剩才補回來(`refill=False` 不補)。"""
    if refill and len(items) <= limit:
        return list(items)
    words = [week_themes.tokens(n.get("title")) for n in items]
    seen = collections.Counter(w for group in words for w in group)
    weight = {w: math.log(1 + len(items) / count) for w, count in seen.items()}

    def total(group) -> float:
        return sum(weight[w] for w in group)

    events: list[list[int]] = []
    taken, spare = [], []
    for i, mine in enumerate(words):
        event = next((e for e in events if any(
            len(mine & words[j]) >= 2 and total(mine & words[j]) >= SAME_EVENT * min(total(mine), total(words[j]))
            for j in e)), None)
        if event is None:
            events.append(event := [])
        event.append(i)
        (taken if len(event) <= per_event else spare).append(i)
    chosen = taken[:limit] + (spare[:max(0, limit - len(taken))] if refill else [])
    return [items[i] for i in sorted(chosen)]


def entries(feed_entries: list, published, is_query: bool) -> list:
    """這個來源要看的項目。`published(entry)` 回傳發布時間或 None;沒有日期的只看前 10 則。"""
    return [e for i, e in enumerate(feed_entries[:PER_QUERY if is_query else PER_FEED])
            if i < PER_QUERY or published(e) is not None]
