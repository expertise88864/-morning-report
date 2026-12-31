"""這一段的數字是不是前兩週就寫過了:先只記錄,不改信(2026-12-31 使用者同意)。

12/31 的信有 5 段和前幾封是同一件事、同樣的數字,讀者等於重讀一次。要縮成一句之前先量準不準:
每天把判斷記在歷史檔,累積到 30 段、逐段看過有九成正確,才會真的縮短。
同一件事 = 相同的數字(連同單位),加上三個以上少見的共同字詞;有新數字、新日期,或從計畫變成發生,都不算重複。
純函式,不連網、不影響信件內容。
"""
from __future__ import annotations

import collections
import datetime as dt
import re
import sys
import unicodedata

import week_themes

_TIMES = {"兆": 1e12, "億": 1e8, "萬": 1e4, "千": 1e3}
_UNIT = r"%|個百分點|個基點|基點|碼|成|倍|美元|台幣|人民幣|日圓|歐元|元|人|名|家|戶|張|股|檔|件|台(?!灣|股|廠|積|北|中|南)|輛|架|艘|噸|桶|座|票|顆|片|奈米|GW|MW|歲"
_NUMBER = re.compile(rf"(?<![A-Za-z0-9.,/])(\d[\d,]*(?:\.\d+)?)\s*([兆億萬千]*)\s*(?:多|餘)?\s*({_UNIT})")
_DATE = re.compile(r"(?<!\d)(1[0-2]|0?[1-9])\s*(?:月|/)\s*(3[01]|[12]\d|0?[1-9])(?![\d%])|(20\d\d)\s*年")
#: 行情與本報自己的回顧每天都有同樣的數字,不是舊聞
_MARKET = re.compile(r"收盤|夜盤|加權|費半|昨收|買超|賣超|殖利率|美元指數|台指期|道瓊|標普|那斯達克|ADR\s*[跌漲]|機率|本報問|我們寫|前情：")
_DONE = re.compile(r"通過|簽署|生效|上路|完成|公布|證實|否認|駁斥|取消|撤回|改口|推翻|判決|判定|出席|開工|量產|停產")
_CITE = re.compile(r"\[[^\]\n]*\](?:\([^)\n]*\))?")
MOST = 12


def _facts(text: str) -> tuple[set, set]:
    """(數字連同單位, 日期)。"""
    text = unicodedata.normalize("NFKC", text)
    numbers = set()
    for value, times, unit in _NUMBER.findall(text):
        amount = float(value.replace(",", ""))
        for ch in times:
            amount *= _TIMES[ch]
        numbers.add((float(f"{amount:.6g}"), unit.removeprefix("個")))
    return numbers, {m[1] + "/" + m[2] if m[1] else m[3] for m in _DATE.finditer(text)}


def _telling(number: tuple) -> bool:
    """有三位以上有效數字的,一個相同就夠;「2 成」「3 家」到處都有。"""
    return len(f"{number[0]:g}".split("e")[0].replace(".", "").strip("0")) >= 3


def paragraphs(text: str) -> list[str]:
    rows = [re.sub(r"\s+", " ", re.sub(r"[*#`>]", "", _CITE.sub("", row))).strip(" -•") for row in re.split(r"\n+", str(text or ""))]
    return [row for row in rows if len(row) >= 30 and not _MARKET.search(row)]


def find(letters: list, today: list[str]) -> list[dict]:
    """`letters`:`[(日期, [段落])]`;回 `[{"text", "day", "old", "same", "new"}]`,`new` 是空的才是純重複。"""
    past = [(day, p, *_facts(p), week_themes.tokens(p)) for day, texts in letters for p in texts if len(p) >= 25 and not _MARKET.search(p)]
    common, out = collections.Counter(w for row in past for w in row[4]), []
    for text in today:
        numbers, dates = _facts(text)
        words = {w for w in week_themes.tokens(text) if common[w] <= max(3, .03 * len(past))}
        hits = []
        for day, old, theirs, their_dates, their_words in past if numbers else ():
            same = numbers & theirs
            if (len(same) >= 2 or any(map(_telling, same))) and len(words & their_words) >= 3:
                hits.append((len(same), day, old, same, theirs, their_dates))
        if not hits:
            continue
        said = " ".join(h[2] for h in hits)
        new = {f"{v:g}{u}" for v, u in numbers - set().union(*(h[4] for h in hits))} | (dates - set().union(*(h[5] for h in hits)))
        new |= set(_DONE.findall(text)) - set(_DONE.findall(said))
        best = max(hits, key=lambda h: (h[0], h[1]))
        out.append({"text": text[:90], "day": best[1].isoformat() if isinstance(best[1], dt.date) else str(best[1]), "old": best[2][:90],
                    "same": sorted(f"{v:g}{u}" for v, u in best[3])[:4], "new": sorted(new)[:4]})
    return out[:MOST]


def note(letters: list | None, *texts: str) -> dict:
    """存進當天歷史的紀錄;任何失敗都不影響晨報。"""
    try:
        rows = find(letters or [], [p for text in texts for p in paragraphs(text)])
        print(f"[same-facts] 和前兩週同樣數字 {len(rows)} 段,其中沒有新內容 {sum(not r['new'] for r in rows)} 段(只記錄)", flush=True)
        return {"repeats": rows} if rows else {}
    except Exception as exc:  # noqa: BLE001 - 紀錄壞掉不可讓晨報斷,但要留痕
        print(f"::warning title=same-facts::{type(exc).__name__}: {exc}", file=sys.stderr)
        return {}
