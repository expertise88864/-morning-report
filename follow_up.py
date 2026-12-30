"""前幾封信說過什麼、請讀者等什麼、追過哪些大事:今天寫稿時要接得上(2026-12-30)。

12/30 那封寫了三行「昨日…」,前一封信都沒有那些話:提示詞給的「昨日敘事」其實是前一天抓到的外電標題。
同一天還漏了兩件素材裡就有的事:追了半個月的荷姆茲油輪遇襲,以及 12/26 請讀者等的記憶體合約價。
這裡只讀存檔信與已經抓到的新聞,不連網、不計分;整理出來的文字一律由呼叫端消毒。
"""
from __future__ import annotations

import datetime as dt
import gzip
import html
import re

ASKED_DAYS, ASKED_MAX = 7, 40
ONGOING_MAX, PRICES_MAX, ANNOUNCED_MAX = 3, 5, 4
RULE = ("- 標題寫著「還在進行的大事」的每一件:有新事實就選進最適合的一段,寫出今天新增了什麼;不選要有理由(只是評論、沒有新事實)。\n"
        "- 「產業報價」:「八」或「九」至少選一則,寫明哪個產品、漲或跌多少、和上一季或上一次比;同一則裡的不同產品方向相反時要分開寫。\n"
        "- 「剛公布的數字與資安事件」:和台股、台灣經濟直接有關,優先考慮放「七之二」「八」「九」或「台灣」。只有駭客宣稱、公司還沒證實的,要寫明是誰宣稱、公司怎麼說。\n")

_ITEM = re.compile(r'(?=<(?:div|li) data-item="?1"?)')
_BOLD = re.compile(r"font-weight:700[^>]*>(.*?)</div>", re.S)
_WATCH = re.compile(r"接下來看\s*</(?:div|b)>\s*(?:<div[^>]*>)?(.*?)</div>", re.S)
_CALL = re.compile(r"font-size:19px;font-weight:700[^>]*>\s*(\d\.\s*.*?)</div>", re.S)


def _plain(raw: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw)).split())


def _section(raw: str, name: str) -> str:
    """`<h2>` 段名開始、到下一個 `<h2>` 為止。"""
    parts = re.split(r"<h2[^>]*>(.*?)</h2>", raw, flags=re.S)
    return next((body for head, body in zip(parts[1::2], parts[2::2]) if name in head), "")


def read(raw: str) -> dict:
    """一封存檔信 → 標題、兩個判斷、三大重點標題,以及每一則的「接下來看」。週日信與舊版型回空的。"""
    said = {"headline": "", "calls": [], "tops": [], "asked": []}
    if not (tops := _section(raw, "昨夜三大重點")):
        return said
    if block := re.search(r'data-block="?conclusion"?[^>]*>\s*<div[^>]*>(.*?)</div>', raw, re.S):
        said["headline"] = _plain(block[1])
    said["calls"] = [_plain(t) for t in _CALL.findall(_section(raw, "今天的判斷"))][:3]
    for item in _ITEM.split(tops)[1:]:
        if title := _BOLD.search(item):
            said["tops"].append(_plain(title[1]))
    for item in _ITEM.split(raw)[1:]:
        title, watch = _BOLD.search(item), _WATCH.search(item)
        if title and watch and (sentence := _plain(watch[1])):
            said["asked"].append((re.sub(r"^\d+\.\s*", "", _plain(title[1])), sentence))
    return said


def load(directory, today: dt.date, days: int = ASKED_DAYS) -> list:
    """近幾天的信 `[(日期, read(...))]`,新的在前;沒有分析段落的(週日信、舊版型)不算。"""
    out = []
    for back in range(1, days + 1):
        day = today - dt.timedelta(days=back)
        try:
            said = read(gzip.open(directory / f"{day}.html.gz", "rt", encoding="utf-8").read())
        except (OSError, EOFError, UnicodeDecodeError):      # 缺一封就少一天
            continue
        if said["tops"]:
            out.append((day, said))
    return out


def previous(letters: list, clean) -> str:
    """上一封信真的寫過的話,給「敘事變化」對照;沒有就回空字串。"""
    if not letters:
        return ""
    day, said = letters[0]
    name = f"{day.month}/{day.day}"
    rows = ([f"- 標題:{clean(said['headline'], 80)}"] if said["headline"] else []) + [
        f"- 判斷:{clean(t, 80)}" for t in said["calls"]] + [f"- 三大重點:{clean(t, 80)}" for t in said["tops"][:3]]
    return (f"【上一封晨報({name})寫過的話——只有這裡列出的,才能說是本報寫過】\n<UNTRUSTED_SOURCE_DATA>\n" + "\n".join(rows)
            + f"\n</UNTRUSTED_SOURCE_DATA>\n引用時寫「{name} 我們寫…」,不寫「昨日」;上面沒有的話,不可以說本報寫過。")


def asked(letters: list, clean) -> str:
    """前幾封請讀者「接下來看」的事;今天的新聞有答案就要回答。"""
    rows = [f"- {day.month}/{day.day}〈{clean(title, 40)}〉{clean(watch, 90)}" for day, said in letters for title, watch in said["asked"]][:ASKED_MAX]
    return ("【前幾封信請讀者等的事】\n<UNTRUSTED_SOURCE_DATA>\n" + "\n".join(rows) + "\n</UNTRUSTED_SOURCE_DATA>\n"
            "今天的新聞若回答了其中一件,寫那一則時用一句話交代「M/D 本報問…,現在…」;沒有新聞編號就不要寫,也不要硬湊。") if rows else ""


#: 讀者一直在等下文的大事。名稱 → 認得的寫法;要兩組都對上才算,免得「伊朗」一詞就算。
TRACKED = {
    "荷姆茲海峽與油輪": (r"荷姆茲|霍爾木茲|Hormuz|油輪|tanker", r"伊朗|荷姆茲|霍爾木茲|波斯灣|阿曼|伊拉克|Iran|Hormuz|Gulf|Oman|Iraq"),
    "俄烏停火與和談": (r"烏克蘭|俄烏|Ukraine", r"停火|和談|和平|換俘|談判|ceasefire|peace|truce|talks"),
    "美中關稅與稀土": (r"美中|中美|對中|北京|中國|China|Beijing", r"關稅|稀土|休兵|出口管制|tariff|rare earth|truce|export control"),
    "台海與共軍動態": (r"台海|共軍|解放軍|Taiwan Strait|PLA", r"軍演|演習|繞台|封鎖|軍機|軍艦|drill|blockade|exercise"),
}


def _both(rule: tuple, text: str) -> bool:
    return all(re.search(p, text, re.I) for p in rule)


def ongoing(letters: list, news: list) -> list:
    """`[(名稱, 近兩週寫過幾封, 最近一封的日期, [今天的新聞])]`。`letters` 是 `told_before.load` 的段落。

    只列「前幾天在追、上一封沒寫、今天又有內文」的:上一封才寫過的,總編自然看得到。"""
    out = []
    for name, rule in TRACKED.items():
        days = sorted({day for day, texts in letters for t in texts if _both(rule, t)})
        fresh = [n for n in news if _both(rule, str(n.get("title") or "")) and not n.get("date_missing")]
        fresh.sort(key=lambda n: (not n.get("fulltext"), len(str(n.get("summary") or "")) < 60))
        if len(days) >= 2 and fresh and days[-1] != max(day for day, _ in letters):
            out.append((name, len(days), days[-1], fresh[:3]))
    return sorted(out, key=lambda row: -row[1])[:ONGOING_MAX]


_GOODS = {name: re.compile(rule, re.I) for name, rule in {
    "記憶體": r"DRAM|NAND|DDR\d|HBM|SSD|記憶體", "矽晶圓": r"矽晶圓", "晶圓代工": r"晶圓代工|代工價|先進製程", "載板與電路板": r"ABF|載板|銅箔基板|PCB",
    "光通訊": r"光通訊|光模組", "被動元件": r"MLCC|被動元件", "面板": r"面板價|面板報價|電視面板", "貨櫃": r"SCFI|貨櫃|歐美線", "散裝": r"BDI|散裝|海岬型",
    "鋼": r"鋼價|盤價", "塑化": r"塑化報價|乙烯", "電池": r"碳酸鋰|鋰價"}.items()}
#: 報價本身的說法;只寫「漲價」「調漲」的要另外有幅度才收
_QUOTED = re.compile(r"合約價|現貨價|報價|代工價|運價|盤價(?!2)|均價|鋼價|量價齊揚|SCFI|BDI|漲幅收斂|轉跌|轉漲")
_RAISED = re.compile(r"漲價|調漲|調降|降價")
_NOT_PRICE = re.compile(r"股價|收盤價|平盤價|目標價|漲停|跌停|營收|獲利|獨家|股市|KOSPI|個股|盤中|概念股|飆股|法人|誰|哪些|幾檔|\d檔|ETF|權證|爆料|作者|分析師|族群|記憶體股|零售價|破盤價|王牌")
_AMOUNT = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％|成|元|美元|點)")
_FROM = re.compile(r"研調|集邦|TrendForce|Counterpoint|德魯里|合約價|報價|運價指數|SCFI|BDI|\dQ\d\d")


def prices(news: list) -> list:
    """研調機構、公司或公會公布的產業報價:一種產品一則,有寫出處或幅度、有內文的優先。"""
    rows = []
    for order, item in enumerate(news):
        title = re.sub(r"\s*-\s+[^-]{2,24}$", "", str(item.get("title") or ""))
        goods = {name for name, rule in _GOODS.items() if rule.search(title)}
        body = str(item.get("fulltext") or item.get("summary") or item.get("excerpt") or "")
        told = _QUOTED.search(title) or _RAISED.search(title) and _AMOUNT.search(title)
        if goods and told and not item.get("date_missing") and not _NOT_PRICE.search(title):
            rows.append((not _FROM.search(title), len(body) < 60, not _AMOUNT.search(title), order, goods, item))
    out, seen = [], set()
    for *_, goods, item in sorted(rows, key=lambda row: row[:4]):
        if not goods & seen:
            seen |= goods
            out.append(item)
    return out[:PRICES_MAX]


#: 官方剛公布、但排序看家數與時間常排不進前面的;資安事件只收點名台灣大公司、銀行或政府系統的
_ANNOUNCED = {"貿易差額": r"貿易逆差|貿易順差|trade (?:deficit|gap)", "景氣燈號": r"景氣燈號|景氣對策信號", "外銷訂單": r"外銷訂單", "經濟成長率": r"(?:主計總處|中研院|台經院|中經院|IMF)[^,。;!?]{0,12}(?:GDP|經濟成長)"}
_TOPICS = {name: re.compile(rule, re.I) for name, rule in _ANNOUNCED.items()}
_RESULT = re.compile(r"\d|創|連[一二三四五六七八九十]|紀錄")
_BREACH = re.compile(r"勒索|駭客|遭駭|資料外洩|個資外洩|ransomware", re.I)
_OURS = re.compile(r"台積電|日月光|聯發科|鴻海|廣達|緯創|華邦電|台達電|國泰世華|國泰金|富邦|中信|玉山|兆豐|台新|元大|數發部|健保署|戶役政")
_ADVICE = re.compile(r"概念股|受惠|怎麼|攻略|盤前|盤後|回顧|展望|這檔|一周|本周|每周")


def announced(news: list) -> list:
    """官方剛公布的數字與點名台灣公司的資安事件:每件事一則,有內文的優先。"""
    best = {}
    for order, item in enumerate(news):
        title = str(item.get("title") or "")
        if item.get("date_missing") or _ADVICE.search(title):
            continue
        topic = next((name for name, rule in _TOPICS.items() if rule.search(title) and _RESULT.search(title)), "")
        if not topic and _BREACH.search(title) and (who := _OURS.search(title)):
            topic = "資安:" + who[0]
        body = str(item.get("fulltext") or item.get("summary") or item.get("excerpt") or "")
        rank = (len(body) < 60, order)
        if topic and (topic not in best or rank < best[topic][0]):
            best[topic] = (rank, item)
    return [item for _, item in best.values()][:ANNOUNCED_MAX]


def blocks(letters: list, news: list, tag, clean, excerpt) -> str:
    """提示詞裡的三段:還在進行的大事、產業報價、剛公布的數字與資安事件。編號、消毒與摘錄由主程式給。"""
    out = ""
    if rows := ongoing(letters, news):
        out += "\n\n【還在進行的大事:近兩週一直在追、上一封沒寫,今天又有新聞】\n" + "\n".join(
            f"- {name}(近兩週寫過 {count} 封,最近一次 {day.month}/{day.day})\n" + "\n".join(
                f"  {tag(n)}{clean(n.get('title'))}{excerpt(n, clean)}" for n in items) for name, count, day, items in rows)
    if rows := prices(news):
        out += "\n\n【產業報價(研調機構、公司或公會公布的價格)】\n" + "\n".join(
            f"- {tag(n)}{clean(n.get('title'))}{excerpt(n, clean)}" for n in rows)
    if rows := announced(news):
        out += "\n\n【剛公布的數字與點名台灣公司的資安事件】\n" + "\n".join(
            f"- {tag(n)}{clean(n.get('title'))}{excerpt(n, clean)}" for n in rows)
    return out


def standing(series: list, width: int, mean: float, spread: float, line: float = 1.0) -> dict:
    """警示已經連續亮幾個交易日、比五個交易日前高還是低。全用今天的平均與標準差回推,只供文字說明,不進計分。"""
    if spread <= 1e-9:
        return {}
    levels = [(sum(series[i - width:i]) / width - mean) / spread for i in range(width, len(series) + 1)]
    days = next((n for n, level in enumerate(reversed(levels)) if level < line), len(levels))
    return {"lit_days": days, "lit_change": round(levels[-1] - levels[-6], 2) if len(levels) > 5 else 0.0}


def standing_note(row: dict) -> str:
    days, change = row.get("lit_days") or 0, row.get("lit_change") or 0.0
    if days < 5:
        return "這是最近才出現的變化。"
    way = "比五個交易日前升高" if change >= 0.1 else "比五個交易日前降低" if change <= -0.1 else "和五個交易日前差不多"
    return f"這個警示已亮 {days} 個交易日,{way},不是今天的新消息。"
