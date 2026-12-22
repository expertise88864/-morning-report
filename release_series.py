"""定期公布的數據附上前幾期(使用者 2026-12-22:「前後期比較」)。

12-22 實信:「證券商 11 月稅後淨利 14.02 億元……累計獲利維持高檔」,而單月是 274 → 188 → 75 → 14 億,
重點其實是急速萎縮。前幾期都在新聞存檔(`news_memory`)裡,只是沒有人排在一起給模型看。

做法:只認 `SERIES` 逐一宣告的指標,期別與數值都要在同一個句子裡寫明;今天的新聞有新的一期才列。
**寧可少列不可列錯**:預測值不收,同一期各家數字不一致就捨棄那一期,找不到前期就整條不列。
純函式,不做網路呼叫;任何錯誤都只是少這一段,晨報不可斷。
"""
from __future__ import annotations

import datetime as dt
import re
from typing import NamedTuple

import news_memory as memory

MAX_PRIOR = 4          # 最多列前幾期
MAX_LINES = 6          # 一封信最多幾個指標
_N = r"(\d[\d,]*(?:\.\d+)?)"
_M = r"(?P<m>1[0-2]|0?[1-9])\s*月(?:份)?"
#: 預估、展望、前值不是這一期的實績。
_FORECAST = re.compile(r"估|預期|預測|預料|料將|可望|恐|上看|目標|前值|有望|將公布|公布前")
#: 數字後面的子句直接說它是預測:「1,200 億美元，為市場預期」。
_FORECAST_NEXT = re.compile(r"[，,]\s*(?:為|是|屬)[^，,。；;\n]{0,8}(?:估|預期|預測)")
#: 「增加 1.5 萬人至 22.3 萬人」「年增 100 億」是變動量,不是水準值(水準指標才檢查)。
_CHANGE = re.compile(r"(?:增加|減少|上升|下降|攀升|下滑|成長|衰退|縮減|擴大|增|減|升|降|多|少|差)(?:了|約|近|逾|達|超過)?\s*$")
#: 月份前面寫明的年份:「去年11月」「114年11月」「2025年美國11月」「去年同期，10月」。
_YEAR = re.compile(r"(?:(去年|前年|今年)(?:同期)?|(\d{3,4})\s*年)[，,]?[^，,。；;\d]{0,6}$")


#: 「突破千億」「逾 1,000 億」不是確切數值。
_ROUGH = re.compile(r"(?:逾|超過|突破|飆破|衝破|破|近|約|上百|高達逾)\s*$")
#: 新的一期公布後,幾天內的報導還算「剛公布」;之後的回顧文章不再重列。
FRESH_DAYS = 2


#: 「1 至 10 月外銷訂單達 9,430 億」是累計,不是 10 月單月。
_CUMULATIVE = re.compile(r"(?:[至到前計~～\-−]|累計)\s*$")


class Series(NamedTuple):
    name: str            # 寫給模型看的指標名
    unit: str
    pattern: re.Pattern  # 具名群組 m(月份,週資料沒有)、v(數值)、可選 s(增減方向)、k(「千」人)
    need: re.Pattern     # 標題加內文必須出現
    ban: re.Pattern      # 標題與該句(週資料只看該子句)都不得出現
    key: re.Pattern      # 信裡的條目提到它時,前幾期的數字算有來源
    release: dt.timedelta = dt.timedelta(0)   # 週資料每週幾點公布(從台北週一零時起算):之前的報導算前一週


def _rx(text: str) -> re.Pattern:
    return re.compile(text.replace("{N}", _N.replace("(", "(?P<v>", 1)).replace("{M}", _M))


_NONE = re.compile(r"(?!)")
#: **只收重播三個月存檔(2026-09~12)逐期核對過的指標。** CPI、PCE、景氣燈號、失業率、工業生產試過後拿掉:
#: 核心值與總指數、月增與年增混寫,或期數接不起來(景氣燈號被讀成 40 分,實際 41 分)。
SERIES = (
    Series("全體證券商單月稅後淨利", "億元", _rx(r"全體證券商\s*\d{3}\s*年\s*{M}\s*稅後淨利\s*{N}\s*億"), _NONE, _NONE,
           re.compile(r"(?s)(?=.*證券商)(?=.*(?:淨利|獲利))")),
    Series("台灣外銷訂單", "億美元", _rx(r"{M}\s*外銷訂單[^。；;前累較]{0,24}?{N}\s*億美元"), _NONE, _NONE, re.compile(r"外銷訂單")),
    Series("外資集中市場單週買賣超", "億元", _rx(r"上週外資在集中市場(?P<s>買超|賣超)\s*{N}\s*億元"), _NONE, _NONE,
           re.compile(r"(?s)(?=.*外資)(?=.*(?:集中市場|[單上全當前][週周]))")),
    Series("美國初領失業金人數", "萬人", _rx(r"初領失業(?:救濟)?金[^，,。；;前續]{0,14}?{N}\s*萬"), re.compile(r"美國|美"), re.compile(r"續領|均"),
           re.compile(r"初領失業"), dt.timedelta(days=3, hours=20, minutes=30)),
    Series("美國非農新增就業", "萬人", _rx(r"{M}\s*(?:美國)?(?:新增)?(?:非農|就業)[^，,。；;前較修年]{0,10}?(?P<s>增加|新增|減少|增|減)(?:就業)?\s*{N}\s*(?P<k>[萬千])?\s*人"),
           re.compile(r"非農"), re.compile(r"小非農|ADP|民間|私部門|私人|製造業|服務業|政府|加拿大|澳洲|英國|歐元區|日本|台灣"), re.compile(r"非農")),
)

#: 先用標題篩一次:存檔有四萬多則,逐則套全部規則太慢。
_KEYWORDS = re.compile("證券商|外銷訂單|外資|初領失業|非農|就業")

_FACTS: dict[str, list[float]] = {}   # 本班列過的指標 → 數值(證據核對用)


def reset() -> None:
    _FACTS.clear()


def _stamp(item: dict) -> dt.datetime | None:
    stamp = memory.publication_time(item) if not item.get("published_at") else memory.timestamp(item["published_at"])
    return stamp.astimezone(memory.TPE) if stamp else None


def _published(item: dict) -> dt.date | None:
    stamp = _stamp(item)
    return stamp.date() if stamp else None


def _agreed(values: list[float], share: float) -> float | None:
    """占比超過 `share` 的那個數值;「1238」與「1238.2」(差 0.5% 內)算同一個,取位數較多的。"""
    best = max(values, key=lambda v: (sum(_same(v, w) for w in values), len(f"{v:g}")))
    return best if sum(_same(best, w) for w in values) > share * len(values) else None


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 0.005 * max(abs(a), abs(b))


def _week(stamp: dt.datetime, release: dt.timedelta) -> tuple:
    """這則報導屬於哪一個公布週。美國週四逢假日時(感恩節等)初領失業金提前一天公布。"""
    if release:
        thursday = stamp.date() + dt.timedelta(days=3 - stamp.weekday())
        if (thursday.month, thursday.day) in ((1, 1), (6, 19), (7, 4), (12, 25)) or (
                thursday.month == 11 and 22 <= thursday.day <= 28):
            release -= dt.timedelta(days=1)
    return tuple((stamp - release).isocalendar()[:2])


def _stated_year(before: str, day: dt.date) -> int | None:
    m = _YEAR.search(before)
    if not m:
        return None
    if m[1]:
        return day.year - {"今年": 0, "去年": 1, "前年": 2}[m[1]]
    return int(m[2]) + (1911 if len(m[2]) == 3 else 0)


def read(item: dict) -> list[tuple[str, tuple, float]]:
    """這則新聞寫明的 `(指標, 期別, 數值)`。月資料的期別是 (年, 月),週資料是 (ISO 年, 週)。"""
    title = str(item.get("title") or "")
    text = "\n".join([title] + [str(item.get(k) or "")[:600] for k in ("summary", "fulltext", "excerpt")])
    stamp = _stamp(item)
    if not stamp or not title:
        return []
    day = stamp.date()
    out = []
    for series in SERIES:
        if series.ban.search(title) or (series.need is not _NONE and not series.need.search(text)):
            continue
        found: dict[tuple, list[float]] = {}
        for m in series.pattern.finditer(text):
            left = max(text.rfind(c, 0, m.start()) for c in "。；;\n") + 1
            right = min(i for i in (*(text.find(c, m.end()) for c in "。；;，,\n"), len(text)) if i >= 0)
            stop = min(i for i in (*(text.find(c, m.end()) for c in "。；;\n"), len(text)) if i >= 0)
            if series.ban.search(text[left:stop if "m" in m.groupdict() else right]) or _FORECAST_NEXT.match(text, right) or \
                    "s" not in m.groupdict() and _CHANGE.search(text[left:m.start("v")]):
                continue
            if _FORECAST.search(text[left:right]) or _ROUGH.search(text[left:m.start("v")]) or \
                    _CUMULATIVE.search(text[left:m.start()]):
                continue
            groups = m.groupdict()
            value = float(groups["v"].replace(",", ""))
            if groups.get("k") == "千":
                value /= 10
            elif "k" in groups and not groups["k"]:
                value /= 10000
            if groups.get("s") in ("賣超", "減少", "減"):
                value = -value
            if groups.get("m"):
                month = int(groups["m"])
                period = (day.year if month <= day.month else day.year - 1, month)
                if not 1 <= (day.year - period[0]) * 12 + day.month - month <= 2 or \
                        _stated_year(text[left:m.start("m")], day) not in (None, period[0]):
                    continue   # 當月還沒結束不會有實績;回顧舊月份或寫明是別的年份的也不收
            else:
                period = _week(stamp, series.release)
            found.setdefault(period, []).append(round(value, 4))
        for period, values in found.items():
            value = _agreed(values, 0.999)   # 同一篇裡同一期寫了兩個不同數字:不用
            if value is not None:
                out.append((series.name, period, value))
    return out


def collect(rows, first_seen: dict | None = None) -> dict[str, dict[tuple, float]]:
    """`指標 → 期別 → 數值`。同一期多家報導時要過半數相同,否則捨棄那一期。
    `first_seen` 收下 `(指標, 期別) → 最早的發布日`。"""
    votes: dict = {}
    for row in rows or []:
        if isinstance(row, dict) and _KEYWORDS.search(str(row.get("title") or "")):
            for name, period, value in read(row):
                votes.setdefault(name, {}).setdefault(period, []).append((value, _published(row)))
    out: dict = {}
    for name, periods in votes.items():
        for period, values in periods.items():
            top = _agreed([v for v, _ in values], 0.5)
            if top is not None:
                out.setdefault(name, {})[period] = top
                if first_seen is not None:   # 只看數值相符的報導:先前的錯誤報導不算已公布
                    first_seen[name, period] = min(d for v, d in values if _same(v, top))
    return out


def _show(series: Series, period: tuple, value: float) -> str:
    label = f"{period[1]}月" if "(?P<m>" in series.pattern.pattern else (
        dt.date.fromisocalendar(*period, 1).strftime("%m/%d") + " 當週公布")
    return f"{label} {value:+,g}" if "(?P<s>" in series.pattern.pattern else f"{label} {value:,g}"


def _consecutive(new: tuple, old: tuple, monthly: bool) -> bool:
    if monthly:
        return (new[0] - old[0]) * 12 + new[1] - old[1] == 1
    return dt.date.fromisocalendar(*new, 1) - dt.date.fromisocalendar(*old, 1) == dt.timedelta(days=7)


def lines(news, archive) -> list[str]:
    """今天公布的新一期,連同**連續的**前幾期(中間缺一期就停在那裡,不跳接)。"""
    reset()
    seen: dict = {}
    today, past = collect(news), collect(archive, seen)
    latest = max((d for d in map(_published, (n for n in news or [] if isinstance(n, dict))) if d), default=None)
    out = []
    for series in SERIES:
        if series.name not in today or len(out) >= MAX_LINES:
            continue
        period = max(today[series.name])
        known = past.get(series.name, {})
        if any(p > period for p in known) or not _same(
                known.get(period, today[series.name][period]), today[series.name][period]):
            continue   # 已有更新的一期,或同一期與先前收到的不同(修正值):不比
        first = seen.get((series.name, period))
        if first and latest and (latest - first).days > FRESH_DAYS:
            continue
        monthly, chain = "(?P<m>" in series.pattern.pattern, [(period, today[series.name][period])]
        for old in sorted((p for p in known if p < period), reverse=True)[:MAX_PRIOR]:
            if not _consecutive(chain[-1][0], old, monthly):
                break
            chain.append((old, known[old]))
        if len(chain) < 2:
            continue
        _FACTS[series.name] = [v for _, v in chain]
        out.append(f"- {series.name}({series.unit}):" + " → ".join(_show(series, p, v) for p, v in reversed(chain)))
    return out


def prompt_block(news, archive) -> str:
    try:
        rows = lines(news, archive)
    except Exception as exc:   # noqa: BLE001 - 少一段對照不可讓晨報斷
        reset()
        print(f"::warning::release_series_failed:{type(exc).__name__}", flush=True)
        return ""
    if not rows:
        return ""
    return ("\n## 定期數據的前後期對照(由先前各期的公布整理,最右邊是最新一期)\n" + "\n".join(rows) +
            "\n- 寫到上列指標時,**先講這一期相對前幾期的方向與幅度**,再談原因;走勢轉折或連續增減要寫出來。\n"
            "- 不得只用累計值或「維持高檔」帶過單月的明顯下滑或上升。前幾期只用來比較,不是今天的新聞。\n")


def facts(block: str) -> str:
    """這一條提到的指標的各期數值,寫成一段文字(交給證據核對的數字解析)。"""
    return " ".join(f"{abs(v):g} {s.unit}" for s in SERIES if s.name in _FACTS and s.key.search(str(block or ""))
                    for v in _FACTS[s.name])
