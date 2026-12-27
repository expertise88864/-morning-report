"""大日子專版:Fed 決議、CPI、台積電法說當天,把同主題那則深度解讀換成有對照表的版本(2026-12-27 使用者同意)。

一天最多一張,不另外加長:表格放進同主題那則裡,由程式填數字,模型只寫白話解讀。
優先順序:Fed 決議 → 台積電法說回顧 → CPI → 台積電法說前瞻。任何一步失敗都只少這張表。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re

import ahead
import cpi_day
import fed_day
import fomc_calendar
import tsmc_day

_TOPIC = {"fed": r"(?<![A-Za-z])Fed(?![A-Za-z])|FOMC|聯準會|聯邦準備", "cpi": r"CPI|消費者物價|通膨", "tsmc_preview": r"(?=.*(?:台積電|2330))(?=.*(?:法說|財報|財測|資本支出|毛利率))"}
_TOPIC["tsmc_review"] = _TOPIC["tsmc_preview"]
_NAME = {"fed": "Fed 決議", "cpi": "美國 CPI", "tsmc_preview": "台積電法說前瞻", "tsmc_review": "台積電法說回顧"}
_LINE = re.compile(r"^\s*(?:[-*•]\s+)?\**法說\**\s*[｜|]\s*([^｜|\n]{2,16}?)\s*[｜|]\s*([^｜|\n]+?)\s*(?:[｜|]\s*(.*))?$")
_ID = re.compile(r"\[(N\d{1,4})\]")
MAX_LINES = 3


def load(get, quotes: dict, now: dt.datetime, meetings: list, confirmed: set, fomc: tuple = ()) -> dict:
    yesterday = (now.date() - dt.timedelta(days=1)).isoformat()
    steps = [lambda: tsmc_day.load(get, quotes, now.date(), meetings, confirmed), lambda: cpi_day.load(get, quotes, now)]
    steps = [lambda: fed_day.load(get, quotes, now, (*fomc, *fomc_calendar.MEETINGS_2027)), *(steps if yesterday in meetings else steps[::-1])]
    for step in steps:
        try:
            card = step()
        except Exception as exc:   # noqa: BLE001 - 少一張表不可讓晨報斷
            print(f"::warning::big_day_failed:{type(exc).__name__}", flush=True)
            continue
        if card:
            print(f"[big-day] {card['kind']}", flush=True)
            return card
    return {}


def rule(card: dict | None, clean=None) -> str:
    """提示詞:今天的重點第一則寫這件事,數字已經排好。平日回空字串,提示詞不變。

    Fed 聲明改動的原文(經 `clean` 消毒)自成一段外部素材圍欄,放在新聞清單外面:分工寫稿時各組只拿得到
    自己的新聞,放在清單裡的話寫深度解讀的那一組就看不到(外審 PR #132)。"""
    if not card:
        return ""
    extra = ("另外在「七之三」寫最多 3 行公司在法說會上說的其他重點(全年資本支出、全年美元營收成長、產能或海外擴廠優先),每行一件:"
             "「- 法說｜項目(8 字內)｜公司怎麼說(30 字內,要有數字)｜[媒體名][N12]」,數字要和引用的新聞一樣。"
             if card["kind"] == "tsmc_review" else
             "素材裡有「Fed 決議聲明和上次不同的句子」時,用白話講最重要的一處改動代表什麼。" if card["kind"] == "fed" else "")
    return (f"- 今天是大日子:「七、昨夜三大重點」第一則請寫{_NAME[card['kind']]},標題要寫出主體。對照表由程式排在那一則裡,"
            f"數字照下列程式讀出的官方值,不必逐項重寫;「發生什麼」只寫最重要的一個變化和原因,「為什麼重要」寫到台股與 2330。{extra}\n"
            f"  官方數字:{card['facts']}\n" + (fed_day.material(card, clean) if clean else ""))


def verify(text: str, lookup) -> str:
    """「法說」各行的數字要在引用的新聞裡找得到,找不到就拿掉。編號換成連結之前做。"""
    out = []
    for line in str(text or "").split("\n"):
        row = _LINE.match(line)
        if row:
            sources = [lookup(i) or {} for i in _ID.findall(line)]
            corpus = " ".join(str(n.get(k) or "") for n in sources if isinstance(n, dict) for k in ("title", "summary", "excerpt", "fulltext")).replace(",", "")
            numbers = re.findall(r"\d+(?:\.\d+)?", re.sub(r"\[[^\]]*\]", "", row[2]).replace(",", ""))
            if not numbers or any(not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.]*\d)", corpus) for n in numbers):
                print("[big-day] 引用的新聞裡找不到這個數字,略過 1 行", flush=True)
                continue
        out.append(line)
    return "\n".join(out)


def take(text: str) -> tuple[str, list]:
    """抽出「法說」各行,回 (其餘文字, [(項目, 說法)])。"""
    left, rows = [], []
    for line in str(text or "").split("\n"):
        row = _LINE.match(line)
        if row:
            rows.append((row[1].strip(), re.sub(r"\[[^\]]*\](?:\([^)]*\))?|\*", "", row[2]).strip()))
        else:
            left.append(line)
    return "\n".join(left), rows[:MAX_LINES]


def split(text: str) -> tuple[str, list, list]:
    """(其餘文字, 「日子」各行, 「法說」各行)。"""
    left, lines = take(text)
    left, dated = ahead.take(left)
    return left, dated, lines


def attach(items: list, card: dict | None, lines: list | None = None) -> list:
    """把對照表放進同主題那則;沒有同主題的就自己排在第一則。原本的清單不改動。"""
    if not card:
        return items
    said = "".join(f"<br><b>{htmllib.escape(name)}</b>：{htmllib.escape(text)}" for name, text in lines or []) if card["kind"] == "tsmc_review" else ""
    block = (f'<div style="margin:0 0 20px;">{card["html"]}'
             + (f'<div style="font-size:17px;line-height:1.7;margin:12px 0 0;">法說會上還說了：{said}</div>' if said else "") + "</div>")
    at = next((i for i, item in enumerate(items) if re.search(_TOPIC[card["kind"]], item["title"], re.I)), None)
    if at is None:
        return [{"title": card["title"], "line": "", "rows": [], "links": {}, "grade": "", "card": block}, *items]
    return [{**item, "card": block} if i == at else item for i, item in enumerate(items)]


def others(quotes: dict) -> list:
    """「數據公布的結果」裡,專版已經列過的 CPI 不再重複。"""
    rows = quotes.get("DATA_RESULTS") or []
    shown = (quotes.get("BIG_DAY") or {}).get("kind") == "cpi"
    return [e for e in rows if not (shown and e.get("found") and str(e.get("c") or "").endswith(("CPI m/m", "CPI y/y")))]


def backing(block: str, quotes) -> str:
    """數字核對用:同主題的條目可以引用專版裡的官方數字。"""
    card = quotes.get("BIG_DAY") if isinstance(quotes, dict) else None
    return card["facts"] if card and re.search(_TOPIC[card["kind"]], str(block).replace("\n", " "), re.I) else ""
