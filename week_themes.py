"""星期日回顧用的本週主題與事件日期(2026-12-27 實信)。

* 主題:同一件事在這一週連續幾天、由幾家媒體報導。原本以單篇標題的分數挑,挑到公司例行公告與單篇評論。
* 日期:回顧把「刊出日」當成「發生日」——12/17(上週四)的央行升息寫成「週五央行升息」,12/25 休市那天
  寫成「台股週五大漲」。這裡替每則標題找出本週以前的相同報導,並核對寫出來的星期。

只讀新聞存檔,不連網、不呼叫模型。
"""
from __future__ import annotations

import collections
import datetime as dt
import math
import re

import news_memory as memory
from news_display_quality import forum_post

TOP, RELATED_NOW, RELATED_BEFORE = 5, 4, 2
_SAME, _COMMON = 0.33, 0.03      # 兩則標題共用的字詞比重達三分之一算同一件事;太常見的詞不拿來找候選
_PUBLISHER = re.compile(r"\s*[-|｜–]\s*[^-|｜–]{1,24}$")
_LABEL = re.compile(r"^[〈【《\[][^〉】》\]]{1,14}[〉】》\]]")
#: 例行報價、排行與公關稿,天天有但不是「本週大事」。
_ROUTINE = re.compile(r"盤中速報|盤後|早盤|盤前|三大法人|買賣超|焦點股|熱門股|個股[：:]|新[高低]|[漲跌]停|運價指數|EPS|前\s*\d+\s*月"
                      r"|品牌價值|獲獎|大獎|獎項|蟬聯|入選|勇奪|路跑|公益|服務.{0,4}升級|升級.{0,8}服務|優惠|開跑|早安|懶人包|夜盤|ADR|信用卡|權益|阻詐", re.I)
_WEEKDAY = re.compile(r"(?:本週|這週)?(?:週|周|星期)([一二三四五六日])")
_CLAUSE = re.compile(r"([，；。：、！？\n])")
_TAIWAN, _MOVE = re.compile(r"台股|加權|大盤"), re.compile(r"[漲跌飆挫]|重返|站上|失守|收盤|開盤|收在")
#: 每週都會重複出現的數據與報價:上週有同樣的標題不代表是上週的事。
_RECURRING = re.compile(r"[漲跌飆挫]|新高|新低|公布|數據|失業金|CPI|PCE|財報|營收|法說|標售|庫存", re.I)
_NOT_YET = re.compile(r"恐|擬|將|可能|預期|預估|預計|估|料|傳|有望|是否|若|[？?]")


def tokens(title: str) -> set[str]:
    """標題的英文詞與中文雙字詞;媒體名與〈欄目〉不算。"""
    text = str(title or "")
    for _ in range(3):
        text = _PUBLISHER.sub("", text) or text
    text = _LABEL.sub("", text)
    out = set(re.findall(r"[a-z][a-z0-9.&]{2,}", text.lower()))
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        out |= {run[i:i + 2] for i in range(len(run) - 1)}
    return out


def _day(row: dict) -> dt.date:
    return memory.timestamp(row["published_at"]).astimezone(memory.TPE).date()


class Archive:
    """近 30 天新聞標題的索引;同一天的相同標題只算一次。"""

    def __init__(self, rows: list, today: dt.date):
        self.monday = today - dt.timedelta(days=today.weekday())
        self.rows, seen = [], set()
        for row in rows:
            title, day = str(row.get("title") or ""), _day(row)
            key = (re.sub(r"\W", "", _PUBLISHER.sub("", title)), day)
            words = tokens(title)
            if row.get("source") == "MOPS" or forum_post(title) or key in seen or not words or day > today:
                continue
            seen.add(key)
            self.rows.append({"row": row, "words": words, "day": day, "title": title})
        count = collections.Counter(w for r in self.rows for w in r["words"])
        self._weight = {w: math.log(1 + len(self.rows) / n) for w, n in count.items()}
        self._where: dict[str, list[int]] = collections.defaultdict(list)
        for i, r in enumerate(self.rows):
            r["size"] = self._sum(r["words"])
            for w in r["words"]:
                self._where[w].append(i)

    def _sum(self, words) -> float:
        return sum(self._weight.get(w, 1.0) for w in words)

    def same(self, words: set[str], least: float = _SAME) -> list[tuple[float, int]]:
        """[(相似度, 位置)],最像的在前。"""
        size, limit = self._sum(words), max(20, len(self.rows) * _COMMON)
        known = [w for w in words if w in self._where]
        # 太常見的詞只是不拿來找候選;算分時兩則共有的詞全部要算,完全相同才會是 1(外審 PR #118)
        near = {i for w in ([w for w in known if len(self._where[w]) <= limit] or known) for i in self._where[w]}
        shared = ((i, words & self.rows[i]["words"]) for i in near)
        found = [(self._sum(both) / max(0.01, min(size, self.rows[i]["size"])), i) for i, both in shared if len(both) >= 3]
        return sorted((x for x in found if x[0] >= least), key=lambda x: (-x[0], x[1]))

    def before(self, title: str) -> list[dict]:
        """這件事在本週以前最像的報導(最多兩則,不同天)。"""
        out: list[dict] = []
        for _, i in self.same(tokens(title), 0.6):
            row = self.rows[i]
            if row["day"] < self.monday and all(row["day"] != o["day"] for o in out):
                out.append(row)
            if len(out) == RELATED_BEFORE:
                break
        return sorted(out, key=lambda r: r["day"])

    def themes(self) -> tuple[list, dict, dict]:
        """(每個主題的代表報導, {代表: 相關報導編號}, {編號: 報導}),格式同 `week_review.bounded_themes`。"""
        week = [i for i, r in enumerate(self.rows) if self.monday <= r["day"] < self.monday + dt.timedelta(days=6)]
        ranked = []
        for i in [i for i in week if not _ROUTINE.search(self.rows[i]["title"])] or week:
            near = [j for _, j in self.same(self.rows[i]["words"]) if j != i]
            now = [j for j in near if self.rows[j]["day"] >= self.monday and not _ROUTINE.search(self.rows[j]["title"])]
            group = [*now, i]
            days, media = len({self.rows[j]["day"] for j in group}), len({self.rows[j]["row"].get("source") for j in group})
            ranked.append((days * math.log(1 + media), i, now, [j for j in near if self.rows[j]["day"] < self.monday]))
        ranked.sort(key=lambda x: (-x[0], -x[1]))
        selected, matches, refs, used = [], {}, {}, set()
        for _, i, now, old in ranked:
            if i in used or len(used.intersection(now)) > 0.3 * max(1, len(now)):
                continue
            used.update([*now, i])
            pick, days = [], {self.rows[i]["day"]}
            for j in now:                     # 每天取最像的一則,看得出這一週怎麼發展
                if self.rows[j]["day"] not in days and len(pick) < RELATED_NOW:
                    days.add(self.rows[j]["day"])
                    pick.append(j)
            rows = [self.rows[j]["row"] for j in sorted(pick, key=lambda j: self.rows[j]["day"])]
            rows += [self.rows[j]["row"] for j in old[:RELATED_BEFORE]]
            row = self.rows[i]["row"]
            selected.append(row)
            refs.update({r["evidence_id"]: r for r in rows})
            matches["n" + row["evidence_id"][-15:]] = {"evidence_ids": [r["evidence_id"] for r in rows],
                                                       "omitted_observations": len(now) + len(old) - len(rows)}
            if len(selected) == TOP:
                break
        return selected, matches, refs


def label(day: dt.date) -> str:
    return f"{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"


def sessions(monday: dt.date, names: dict, us_closed=lambda day: False) -> str:
    """本週台股與美股的交易日與休市日,由行事曆算。"""
    days = [monday + dt.timedelta(days=n) for n in range(5)]
    def line(market: str, closed) -> str:
        off = [d for d in days if closed(d)]
        return f"{market}本週交易日：{'、'.join(label(d) for d in days if d not in off)}" + (
            f"；休市：{'、'.join(label(d) for d in off)}" if off else "") + "。"
    return line("台股", lambda d: d.isoformat() in names) + line("美股", us_closed)


def repair(text: str, today: dt.date, closed, archive: Archive | None = None) -> str:
    """改正寫錯的星期:休市那天沒有台股漲跌;上週就發生的事不可寫成本週某一天。其餘文字不動。"""
    monday = today - dt.timedelta(days=today.weekday())
    parts = _CLAUSE.split(str(text or ""))
    for n in range(0, len(parts), 2):
        found = _WEEKDAY.search(parts[n])
        if not found or parts[n][max(0, found.start() - 1):found.start()] in ("上", "下"):
            continue
        day = monday + dt.timedelta(days="一二三四五六日".index(found[1]))
        new = ""
        if day < today and _TAIWAN.search(parts[n]) and _MOVE.search(parts[n]) and "休市" not in parts[n]:
            real = day
            while real.weekday() >= 5 or real.isoformat() in closed:
                real -= dt.timedelta(days=1)
            if real != day:
                new = ("上週" if real < monday else "週") + "一二三四五六日"[real.weekday()]
        elif archive is not None and not _RECURRING.search(parts[n]):
            words = tokens(parts[n].replace(found[0], "，"))
            old = [archive.rows[i] for score, i in archive.same(words, 0.95) if words <= archive.rows[i]["words"]] if len(words) >= 5 else []
            old = [r for r in old if r["day"] < monday and not _NOT_YET.search(r["title"])]
            if old:
                new = "上週" if max(r["day"] for r in old) >= monday - dt.timedelta(days=7) else "先前"
        if new:
            print(f"[weekend] 回顧日期改正:{found[0]}→{new}", flush=True)
            parts[n] = parts[n][:found.start()] + new + parts[n][found.end():]
    return "".join(parts)
