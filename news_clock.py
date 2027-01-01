"""消息時鐘:這則消息什麼時候見報,之後哪個市場開過盤、累計動了多少(2026-12-31 使用者同意)。

12/29～12/31 的 9 則深度解讀,「市場反映了多少」只有 1 則依據站得住:其餘拿平常的漲跌、
早於消息的收盤或本報自己的預估當證據。時間先後與「算不算超出平常」由程式寫,模型只補市場隱含的數字。
只用已經抓好的收盤價與自己的新聞存檔,不連網、不進計分。查不準就不寫。
"""
from __future__ import annotations

import datetime as dt
import math
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import news_memory
import prior_chapters
import us_market_session

_TPE = dt.timezone(dt.timedelta(hours=8))
_NEW_YORK = ZoneInfo("America/New_York")
LABEL = "市場反映了多少"
RULE = ("1～2 句。消息何時見報、之後台股美股交易過幾天、漲跌多少、算不算超出平常,由程式寫在最前面,你不要重複。"
        "你只寫市場隱含的數字（升降息機率、預期值、殖利率、選擇權押的幅度）在消息前後有沒有變,或相關個股相對大盤、同類股差多少,並附 [媒體名][N編號]。"
        "找不到這種數字就只寫「沒有」兩個字。本報自己的開盤預估、外資買賣超、本報前一天寫的條件,都不能當依據")
_NONE = re.compile(r"^\**(?:目前)?(?:沒有|無|無法判斷)[。.]?\**$")
_BASE, _DAYS = 60, 14
#: 三則並排,開頭不要都一樣
_SEEN = ("相關報導最早 {} 見報。", "本報收到的第一則相關報導在 {}。", "最早看到的報導是 {}。")
#: 標題點名的公司另寫它自己的漲跌;收盤價由 `market_table` 一起抓,不顯示在行情表
COMPANIES = {"NVDA": ("輝達", "輝達|NVIDIA"), "GOOGL": ("Alphabet", "Alphabet|Google|Gemini"), "MSFT": ("微軟", "微軟|Microsoft"),
             "AAPL": ("蘋果", "蘋果公司|蘋果|Apple"), "AMZN": ("亞馬遜", "亞馬遜|Amazon"), "META": ("Meta", r"\bMeta\b"),
             "TSLA": ("特斯拉", "特斯拉|Tesla"), "AMD": ("超微", r"超微(?!電腦)|\bAMD\b"), "MU": ("美光", "美光|Micron"),
             "AVGO": ("博通", "博通|Broadcom"), "ORCL": ("甲骨文", "甲骨文|Oracle"), "INTC": ("英特爾", "英特爾|Intel"),
             "2330": ("台積電", "台積電|2330|TSMC")}
_CHIPS = re.compile(r"晶片|半導體|記憶體|晶圓|台積電|輝達|AI|HBM|DRAM")
#: 預告不是消息本身:「會議紀要週三揭曉」早兩天見報,不可算成紀要已經交易過
#: 定期公布的東西,同一個標題下一期又來一次:(寫法, 往前看多久, 內文提到算不算)。隔期至少一週的看 5 天;每天都有的看一天,內文常順帶提到所以只看標題
_EDITIONS = ((re.compile(r"三大法人|買超|賣超|買賣超|融資餘額|收盤|收漲|收跌|收黑|收紅|夜盤"), dt.timedelta(days=1), False),
             (re.compile(r"初領|續領|失業金|庫存|房貸申請|CPI|PCE|PPI|PMI|GDP|物價指數|非農|失業率|就業報告|零售銷售|消費者?信心|工業生產|外銷訂單|進出口|景氣(?:燈號|對策)|月營收|財報|會議紀[要錄]|利率決議"),
              dt.timedelta(days=5), True))
_PREVIEW = re.compile(r"即將|將公[布佈]|將於|公[布佈]在即|揭曉|前瞻|倒數|本週|下週|預覽")


#: 內文寫的公布日:「聯準會 12/30 公布…會議紀要」。前情、下一次的日子不算
_ISSUED = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?!\s*(?:[至到~～\-－—/]|的報導|會議))[^。；，,、\d/]{0,8}?(?:公[布佈]|發[布佈]|宣[布佈]|公告|發表)")


def _issued_before(happened: str, first: dt.datetime) -> bool:
    """內文說的公布日比第一則相關報導還早:本報收到得晚,不能拿報導時間說「還沒交易過」(2027-01-01:紀要 12/30 公布,寫成美股還沒交易)。

    內文的日期可能是美東日期,所以和報導的美東日期比。
    """
    seen = first.astimezone(_NEW_YORK).date()
    for month, day in _ISSUED.findall(happened.split("前情")[0]):
        late = [(seen - dt.timedelta(days=n)) for n in range(1, 8)]          # 更早的日期是背景,不是這則消息
        if (int(month), int(day)) in {(d.month, d.day) for d in late}:
            return True
    return False


def _sessions(days: list[str], first: dt.datetime, now: dt.datetime, us: bool) -> tuple[list[str], bool]:
    """(消息之後開盤而且已收盤的日子, 見報時是不是正在交易)。`days` 是有收盤價的日子,美股用美東日期。"""
    zone, opens = (_NEW_YORK, dt.time(9, 30)) if us else (_TPE, dt.time(9))
    after, during = [], False
    for day in days:
        date = dt.date.fromisoformat(day)
        start, end = (dt.datetime.combine(date, t, zone) for t in (opens, us_market_session.closes_at(date) if us else dt.time(13, 30)))
        if start >= first and end <= now:
            after.append(day)
        during |= start < first < end
    return after, during


def _fresh(days: list[str], now: dt.datetime, us: bool, last: str) -> bool:
    """最近一個應該有的收盤到了沒有;行情慢一天時,「還沒交易過」會是錯的。"""
    if not days:
        return False
    if not us:
        return bool(last) and days[-1] >= last[:10]
    here = now.astimezone(_NEW_YORK)
    day = here.date() - dt.timedelta(days=here.time() < us_market_session.closes_at(here.date()))
    return days[-1] >= us_market_session.session_on_or_before(day).isoformat()


def _whole(days: list[str], after: list[str], us: bool) -> list[str]:
    """算漲跌要用到的日子(消息前一個收盤 + 之後每一天);美股中間缺了一天就回空清單。"""
    used = days[days.index(after[0]) - 1:]
    if us and any(us_market_session.session_on_or_before(dt.date.fromisoformat(b) - dt.timedelta(days=1)).isoformat() != a for a, b in zip(used, used[1:])):
        return []
    return used


def _move(closes: list, after: list[str]) -> tuple[float, float]:
    """(累計漲跌 %, 是平常的幾倍)。平常 = 消息之前 60 個交易日的單日標準差,乘上天數的平方根。"""
    at = next(i for i, (day, _) in enumerate(closes) if day == after[0])
    end = next(i for i, (day, _) in enumerate(closes) if day == after[-1])
    total = (closes[end][1] / closes[at - 1][1] - 1) * 100
    moves = [(b / a - 1) * 100 for (_, a), (_, b) in zip(closes[:at], closes[1:at])][-_BASE:]
    mean = sum(moves) / len(moves)
    usual = math.sqrt(sum((m - mean) ** 2 for m in moves) / len(moves))
    return total, abs(total) / (usual * math.sqrt(len(after)))


def _size(times: float) -> str:
    return "在平常起伏之內" if times < 1 else "比平常大" if times < 2 else "明顯超出平常"


def _named(title: str) -> str:
    """標題最先點名的公司;沒有就回空字串。"""
    found = [(m.start(), key) for key, (_, names) in COMPANIES.items() if (m := re.search(names, title))]
    return min(found)[1] if found else ""


def line(first: dt.datetime, now: dt.datetime, history: dict, last_tw: str, title: str = "", chips: bool = True, nth: int = 0) -> str:
    """一到兩句話;價格不齊時回空字串。"""
    parts, sizes, company = [], [], ""
    named = _named(title)
    index, name = ("SOX", "費半") if chips else ("GSPC", "標普 500")
    for us, market, key, called in ((False, "台股", "TAIEX", "加權"), (True, "美股", index, name)):
        closes = [(str(d)[:10], float(v)) for d, v in history.get(key) or [] if v and float(v) > 0]
        days = [d for d, _ in closes]
        if len(closes) < 40 or not _fresh(days, now, us, last_tw):
            if us:
                continue
            return ""
        after, during = _sessions(days, first, now, us)
        if not after:
            parts.append(f"{market}在交易途中見報，還沒有完整交易過一天" if during else f"{market}還沒交易過")
            continue
        used = _whole(days, after, us)
        if not used:
            continue
        total, times = _move(closes, after)
        sizes.append(_size(times))
        parts.append(f"{market}交易過 {len(after)} 天，{called}{'累計' if len(after) > 1 else ''} {total:+.1f}%")
        own = [(str(d)[:10], float(v)) for d, v in history.get(named) or [] if v and float(v) > 0] if (named != "2330") == us else []
        if len(own) >= 40 and set(used) <= {d for d, _ in own}:
            total, times = _move(own, after)
            company = f"同一段時間{COMPANIES[named][0]} {total:+.1f}%，{_size(times)}。"
    when = first.astimezone(_TPE)
    clock = _SEEN[nth % len(_SEEN)].format(f"{when.month}/{when.day} {when:%H:%M}")
    if not sizes:
        same = [p.removeprefix(m) for p, m in zip(parts, ("台股", "美股"))]
        return clock + ("台股和美股都" + same[0] if len(set(same)) == 1 and len(parts) == 2 else "，".join(parts)) + "。"
    if len(sizes) == 2:
        body = ("；".join(parts) + f"，都{sizes[0]}") if sizes[0] == sizes[1] else "；".join(f"{p}，{s}" for p, s in zip(parts, sizes))
    else:
        body = "；".join(p + (f"，{sizes[0]}" if "交易過 " in p else "") for p in parts)
    return clock + "之後" + body + "。" + company


def attach(items: list[dict], quotes: dict, now: dt.datetime) -> list[dict]:
    """把程式寫的那一句放到「市場反映了多少」最前面;模型寫「沒有」就只留程式的句子。"""
    try:
        lines = _lines(items, quotes, now)
    except Exception as exc:  # noqa: BLE001 - 少一句不可讓整封信失敗,但要留痕
        print(f"::warning title=news-clock::消息時鐘這一班沒有寫:{type(exc).__name__}: {exc}", file=sys.stderr)
        lines = [""] * len(items)
    out = []
    for item, said in zip(items, lines):
        rows = []
        for name, text in item["rows"]:
            if name == LABEL:
                text = said + ("" if _NONE.match(text.strip()) else text) or "無法判斷，沒有可靠的價格依據。"
            rows.append((name, text))
        out.append({**item, "rows": rows})
    return prior_chapters.attach(out)


def _same_edition(item: dict, excerpt: str, hits: list, now: dt.datetime) -> list:
    """定期公布的數據:上一期的報導不是這則消息。舊報導的主要結果要和這次一樣才算同一期(前值、預期值不算);分不清就不寫。"""
    for pattern, back, inside in _EDITIONS:
        titled = pattern.search(item["title"])
        if titled or inside and pattern.search(excerpt):
            main = prior_chapters.result(item["title"], excerpt)
            recent = [hit for hit in hits if now - hit[1] <= back]
            if not titled and len(recent) < len(hits):
                return []                                     # 只在內文提到,又有更早的報導
            return [hit for hit in recent if main and main == prior_chapters.result(hit[2].get("title"), hit[2].get("excerpt") or hit[2].get("summary"))]
    return hits


def _lines(items: list[dict], quotes: dict, now: dt.datetime) -> list[str]:
    folder = quotes.get("NEWS_ARCHIVE")
    if not items or not folder:
        return [""] * len(items)
    lost: list[str] = []
    archive = [row for row in news_memory.load(Path(folder), now.isoformat(), _DAYS, on_unreadable=prior_chapters.unreadable("消息時鐘", lost))
               if not _PREVIEW.search(str(row.get("title") or ""))]
    asked = [{"title": item["title"], "excerpt": dict(item["rows"]).get("發生什麼", "")} for item in items]
    index = prior_chapters.Index(archive, asked)
    out = []
    for at, item in enumerate(items):
        found = _same_edition(item, asked[at]["excerpt"], index.nearest(at), now)
        if found and any(day <= f"{found[0][1].astimezone(_TPE):%Y-%m-%d}" for day in lost):
            found = []                                       # 讀不到的那天可能有更早的報導,不能說「最早」
        if found and _issued_before(asked[at]["excerpt"], found[0][1]):
            found = []
        chips = bool(_CHIPS.search(item["title"] + asked[at]["excerpt"]))
        out.append(line(found[0][1], now, quotes.get("MARKET_HISTORY") or {}, str(quotes.get("LAST_TRADING_SESSION") or ""), item["title"], chips, at)
                   if found else "")
    return out
