"""公司這次說的和上次差在哪(2026-12-31 使用者看過樣張後同意)。

八家公司公布財報(台積電是法說)後的早上,把公司自己給的財測和上一次並排;沒變的併成一句。
模型只負責從新聞挑出「公司這次說的數字」,上次的數字、比較和版面都由程式處理:

- 觸發:每天記下行事曆上的財報時間(`due`),過了那個時間三天半內才出,不靠新聞猜。
- 核對:數字要在引用的新聞同一句裡和項目名稱、展望用語一起出現,前面不能是「由、先前、市場預期」。
- 比較:全年項目要同一年才寫調高調低;跨年只寫「比 2026 年高」。下一季的項目每次往後一季,只比高低。口徑改了不比。
- 只收公司自己說的,不收分析師預估。不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re

import state_store
from brief_theme import DOWN, SUB, UP
from market_table import table

_TPE = dt.timezone(dt.timedelta(hours=8))
WINDOW = dt.timedelta(days=3, hours=12)      # 週四盤後公布,最晚週一早上還會出現
MONEY, RATE, POINTS = " 億美元", "%", " 個百分點"
_SALES = r"(?:營收|營業收入|收入|銷售額?|revenues?|(?:net )?sales)"
#: 部門名稱和「營收」中間只准夾這些;「AI 需求帶動營收」講的是總營收
_FILL = r"(?:\s|-|的|下一季|第.季|本季|季度|晶片|半導體|相關|伺服器|事業|業務|部門|服務|chips?|semiconductors?|related|segment|services?|quarterly){0,5}"
#: 新聞裡的各種指標。數字算在最靠近它的那一個頭上;排前面的先認,「資料中心營收」「營收占比」不能當成總營收
_METRICS = re.compile("|".join(f"(?P<{key}>{words})" for key, words in (
    ("dilution", r"(?:稀釋|dilut\w*)(?:[^\d，。,]{0,10}(?:毛利率|gross margins?))?"),
    ("azure", rf"Azure(?:{_FILL}{_SALES})?"),
    ("ai", rf"(?<![A-Za-z])AI(?![A-Za-z]){_FILL}{_SALES}"),
    ("part", rf"(?:資料中心|data cent(?:er|re)|雲端|cloud|AWS|廣告|advertising|遊戲|gaming|網通|networking|軟體|software){_FILL}{_SALES}"
             rf"|占{_SALES}|{_SALES}(?:的)?(?:占比|比重)|(?:[%％]|percent) of (?:total )?{_SALES}"),
    ("capex", r"資本支出|capex|capital (?:expenditures?|spending|budget)"),
    ("costs", r"總費用|總支出|total expenses"),
    ("operating", r"營業(?:利益|利潤|收益)(?!率)|operating (?:income|profit)"),
    ("margin", r"(?<!營業)毛利率|gross margins?"),
    ("revenue", _SALES),
    ("other", r"(?:營業)?利益率|營益率|operating margin|淨利|獲利|每股|(?<![A-Za-z])EPS|net income|earnings per share|營業費用|operating expenses|折舊|depreciation"
              r"|稅率|tax rate|現金流|cash flow|庫藏股|回購|buyback|repurchase|股利|dividend|股價|市值|shares?\b|訂單|backlog|投資|invest\w*"),
)), re.I)
#: 公司 → (信裡的名稱, 新聞裡的寫法, {項目: (單位, 哪一種指標)})。「下一季」開頭的每次往後一季,其餘是全年。
COMPANIES = {
    "TSM": ("台積電", r"台積電|TSMC", {"美元營收成長": (RATE, "revenue"), "資本支出": (MONEY, "capex"),
                                     "下一季海外廠稀釋毛利率": (POINTS, "dilution")}),
    "NVDA": ("輝達", r"輝達|NVIDIA", {"下一季營收": (MONEY, "revenue"), "下一季毛利率": (RATE, "margin")}),
    "META": ("Meta", r"(?<![A-Za-z])Meta(?![A-Za-z])|臉書", {"資本支出": (MONEY, "capex"), "總費用": (MONEY, "costs"), "下一季營收": (MONEY, "revenue")}),
    "GOOGL": ("Alphabet", r"Alphabet|Google|谷歌", {"資本支出": (MONEY, "capex")}),
    "MSFT": ("微軟", r"微軟|Microsoft", {"資本支出": (MONEY, "capex"), "下一季營收": (MONEY, "revenue"), "下一季 Azure 成長": (RATE, "azure")}),
    "AMZN": ("亞馬遜", r"亞馬遜|Amazon", {"資本支出": (MONEY, "capex"), "下一季營收": (MONEY, "revenue"),
                                        "下一季營業利益": (MONEY, "operating")}),
    "AMD": ("超微", r"(?<!美)超微|(?<![A-Za-z])AMD(?![A-Za-z])", {"下一季營收": (MONEY, "revenue"), "下一季毛利率": (RATE, "margin")}),
    "AVGO": ("博通", r"博通|Broadcom", {"下一季營收": (MONEY, "revenue"), "下一季 AI 營收": (MONEY, "ai")}),
}
#: 「上次說了什麼」的底稿,2026-12-31 逐筆對過公司新聞稿、法說逐字稿(博通是當天報導);之後由每次財報接著往下記。
#: (公司, 項目, 年份, 下限, 上限, 公布日)
SEED = (
    ("TSM", "美元營收成長", 2026, 44, 44, "2026-10-15"), ("TSM", "資本支出", 2026, 600, 640, "2026-10-15"),
    ("TSM", "下一季海外廠稀釋毛利率", 0, 2, 2, "2026-10-15"),
    ("META", "資本支出", 2026, 1350, 1450, "2026-10-21"), ("META", "總費用", 2026, 1750, 1790, "2026-10-21"),
    ("META", "下一季營收", 0, 730, 760, "2026-10-21"),
    ("GOOGL", "資本支出", 2026, 1950, 2050, "2026-10-28"),
    ("MSFT", "資本支出", 2026, 1700, 1700, "2026-10-28"), ("MSFT", "下一季營收", 0, 960, 971, "2026-10-28"),
    ("MSFT", "下一季 Azure 成長", 0, 49, 50, "2026-10-28"),
    ("AMZN", "資本支出", 2026, 2200, 2200, "2026-10-29"), ("AMZN", "下一季營收", 0, 2400, 2470, "2026-10-29"),
    ("AMZN", "下一季營業利益", 0, 285, 335, "2026-10-29"),
    ("AMD", "下一季營收", 0, 170, 170, "2026-11-03"), ("AMD", "下一季毛利率", 0, 55, 55, "2026-11-03"),
    ("NVDA", "下一季營收", 0, 1300, 1300, "2026-11-17"), ("NVDA", "下一季毛利率", 0, 71, 72, "2026-11-17"),
    ("AVGO", "下一季營收", 0, 387, 387, "2026-12-09"), ("AVGO", "下一季 AI 營收", 0, 260, 260, "2026-12-09"),
)
_KEYS = ("company", "item", "year", "low", "high", "date")
_LINE = re.compile(r"^\s*(?:[-*•]\s+)?\**財測\**\s*[｜|]\s*([^｜|\n]+?)\s*[｜|]\s*([^｜|\n]+?)\s*[｜|]\s*([^｜|\n]+?)\s*(?:[｜|]\s*(.*))?$")
_ROW = re.compile(r"^\W*(?:\d+[.、)]\W*)?財測[^\w｜|]*[｜|]")        # 格式殘缺的也算,不能留在信裡
_ID = re.compile(r"\[(N\d{1,4})\]")
_AHEAD = re.compile(r"(?<![低高])估(?!值)|預計|預期|展望|財測|指引|目標|上看|將|expect|outlook|guid|forecast|project|anticipat", re.I)
#: 同一小句、數字前面有這些字,講的是上次的或拿來比的,不是公司這次說的
_NOT_NEW = re.compile(r"(?:由|從|\bfrom\b)[^\d]{0,6}$|原先|原本|原預|先前|此前|上次|上季|前一季|去年|曾|一度|過去|高於|低於|優於|超過|超越|超乎|勝過|符合|不及|擊敗"
                      r"|\bprior\b|previous|versus|\bvs\b|above|below|last (?:quarter|year)|exceed|\bbeat|\btopp|\bmiss", re.I)
#: 別人估的。後面要再出現「公司+預計」才算公司自己說的
_OTHERS = re.compile(r"市場(?=[^，。\d]{0,24}(?:預|估|共識|普遍|原|期待|看))|分析師|華爾街|外資|投行|券商|證券|證期|投顧|法人(?!說明)|機構|共識|策略師|消息人士|知情人士|據傳|傳出|外媒|sources|reportedly|people familiar|高盛|摩根|大摩|小摩"
                     r"|花旗|瑞銀|美銀|巴克萊|集邦|TrendForce|(?<![A-Za-z])IDC|Counterpoint|consensus|analysts?|Wall Street|the Street|LSEG|FactSet|Goldman|Morgan", re.I)
_SAYS = r"預估|預計|預期|展望|財測|指引|目標|給出|表示|宣布|上看|expect|outlook|guid|forecast|project|anticipat|said|sees"


# ── 狀態:財報時間與說過的數字 ──────────────────────────────────────────

def _due(quotes: dict, now: dt.datetime, meetings) -> dict:
    """行事曆上還沒到的財報時間 {公司: ISO 時間}。只寫「盤後」沒有時刻的,當成隔天 06:00。"""
    out = {}
    for event in quotes.get("EVENT_CALENDAR") or []:
        name = re.match(r"([A-Z]+) 財報", str(event.get("title") or "")) if isinstance(event, dict) else None
        if not name or name[1] not in COMPANIES:
            continue
        try:
            day = event["date"] if isinstance(event["date"], dt.date) else dt.date.fromisoformat(str(event["date"])[:10])
            clock = re.match(r"(\d{1,2}):(\d{2})$", str(event.get("time") or ""))
            at = (dt.datetime(day.year, day.month, day.day, int(clock[1]), int(clock[2]), tzinfo=_TPE) if clock
                  else dt.datetime(day.year, day.month, day.day, 6, tzinfo=_TPE) + dt.timedelta(days=1))
        except (KeyError, TypeError, ValueError):
            continue
        if at > now:
            out[name[1]] = at.isoformat(timespec="minutes")
    for day in sorted(meetings or (), reverse=True):
        at = dt.datetime.fromisoformat(f"{day}T14:00:00+08:00")
        if at > now:
            out["TSM"] = at.isoformat(timespec="minutes")
    return out


def load(path, quotes: dict, now: dt.datetime, meetings=()) -> dict:
    """{due, said, today:{公司: 財報時間}}。內容不對就整段不做(這一班也不存),不可讓晨報斷。"""
    try:
        return _load(path, quotes, now, meetings)
    except Exception as exc:   # noqa: BLE001 - 少一張表不可讓晨報斷
        print(f"::warning::guidance_load_failed:{type(exc).__name__}", flush=True)
        return {}


def _load(path, quotes: dict, now: dt.datetime, meetings) -> dict:
    """狀態檔讀不動就只用底稿;`save` 會再讀一次、照樣拒絕覆寫。"""
    try:
        state, _ = state_store.load_json_state(path, expected=dict)
    except state_store.StateCorrupt as exc:
        print(f"::warning::guidance_state_unreadable:{type(exc).__name__}", flush=True)
        state = {}
    said = [dict(zip(_KEYS, row)) for row in SEED] + [r for r in state.get("said") or [] if r["item"] in COMPANIES[r["company"]][2] and r["year"] >= 0 and 0 < r["low"] <= r["high"] and r["date"][:2] == "20"]
    before = {k: v for k, v in (state.get("due") or {}).items() if k in COMPANIES}
    # 先看已經過了的那一次,再換成下一次:公布當天行事曆就可能已經排到下一季
    today = {k: v for k, v in before.items() if dt.timedelta(0) < now - dt.datetime.fromisoformat(v) <= WINDOW}
    return {"due": before | {k: v for k, v in _due(quotes, now, meetings).items() if k not in today}, "said": said, "today": today}


def note(quotes: dict) -> dict:
    """跟著當天那一筆歷史交給寄信後的存檔步驟。"""
    known = quotes.get("GUIDANCE") or {}
    return {"guidance": {"due": known.get("due") or {}, "new": known.get("new") or []}} if known else {}


def save(path, entry: dict | None, write) -> str:
    """寄信之後跑:更新財報時間、接上這次的新數字。讀不動就不寫(拋 StateCorrupt 給呼叫端記錄)。"""
    fresh = (entry or {}).get("guidance") or {}
    if not fresh:
        return "沒有要記的"
    state, _ = state_store.load_json_state(path, expected=dict)
    said = list(state.get("said") or [])
    added = [r for r in fresh["new"] if r not in said]
    after = {"due": (state.get("due") or {}) | fresh["due"], "said": said + added}
    if after != state:
        rows = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in after["said"])
        write(path, f'{{"due": {json.dumps(after["due"], ensure_ascii=False)},\n "said": [\n{rows}\n]}}\n')
    return f"新增 {len(added)} 筆、共 {len(after['said'])} 筆"


# ── 模型那一行:要什麼、核對、取出 ────────────────────────────────────────

def rule(known: dict | None) -> str:
    """提示詞。只在八家公司剛公布財報時才有;故意不給上次的數字,免得被抄成這次的。"""
    today = (known or {}).get("today") or {}
    if not today:
        return ""
    wanted = "；".join(f"{COMPANIES[c][0]}（{'、'.join(COMPANIES[c][2])}）" for c in today)
    return (f"- 剛公布財報或開完法說：{wanted}。新聞裡有公司**這次自己說的**展望數字時，在「七之三」每項寫一行："
            "「- 財測｜輝達｜下一季毛利率｜71～72%｜[媒體名][N12]」；全年的項目前面寫年份，例如「2027 年資本支出」，金額一律換成億美元。"
            "項目名稱照括號裡的寫。不寫上次說的、已經做到的、分析師或市場預期的數字；公司說算法改了，數字後面加「（口徑改變）」；找不到就不寫。"
            "和上次比的表由程式排，內文不必再寫上次是多少。\n")


def _read(line: str) -> dict | None:
    """一行 → {company, item, year, low, high, basis};公司、項目、單位或數字不合就回 None。"""
    row = _LINE.match(line)
    if not row:
        return None
    company = next((c for c, (name, words, _) in COMPANIES.items() if name == row[1] or re.fullmatch(words, row[1], re.I)), None)
    named = re.match(r"(?:(20\d\d)\s*年)?\s*(?:全年)?\s*(.+)$", row[2])
    item = next((i for i in COMPANIES[company][2] if i.replace(" ", "") == named[2].replace(" ", "")), None) if company and named else None
    if not item or bool(named[1]) == item.startswith("下一季"):
        return None
    value = re.sub(r"[±＋+]\s*/?\s*[-−]?\s*[\d.]+\s*%|\[[^\]]*\]|,", "", row[3])
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", value)]
    unit = COMPANIES[company][2][item][0]
    if len(numbers) not in (1, 2) or unit.strip() not in value.replace("億美金", "億美元") or not 0 < numbers[0] <= numbers[-1]:
        return None
    return {"company": company, "item": item, "year": int(named[1] or 0), "low": numbers[0], "high": numbers[-1], "basis": "口徑改" in value}


_TO = r"\s*(?:～|~|-|–|—|至|到|to|and)\s*"


_START = r"(?<![\d.])(?<!NT\$)(?<!NT\$ )(?<!HK\$)(?<![¥€£₩])"      # 別的幣別不是美元


def _written(low: float, high: float, unit: str) -> re.Pattern:
    """這個數字(或區間)連同單位在新聞裡的寫法。區間的前一個數字常省略單位。"""
    def one(units: str, scale: int = 1, sign: str = "") -> str:
        first, last = (re.escape(f"{v / scale:g}") + r"(?:\.0+)?" for v in (low, high))
        if high != low:
            return rf"{_START}{first}\s*(?:{units})?{_TO}{sign}{last}\s*(?:{units})"
        return rf"{_START}{first}\s*(?:{units})(?!{_TO}{sign}\d)"
    if unit == MONEY:
        return re.compile(one("億(?:美元|美金)?(?!美|元|圓|[新台臺]|人民|日|韓|歐|港)") + "|" + one(r"billion|bn\b|B\b", 10, r"(?:US)?\$?\s*"), re.I)
    # 毛利率被稀釋「2%」就是 2 個百分點,兩種寫法都有;其餘項目的百分點是變動幅度,不是水準
    return re.compile(one(r"[%％]|percent\b" + (r"|個?百分點|percentage points?|ppts?\b" if unit == POINTS else "")), re.I)


_ANYONE = re.compile("|".join(words for _, words, _ in COMPANIES.values()), re.I)


_COUNTED = r"\s*(?:億|兆|萬|[%％]|billion|bn\b|B\b|million|trillion)"
#: 年份,不含「2,050 億」這種剛好落在 20xx 的數字
_YEAR = re.compile(rf"(?<![\d.$])(20\d\d)(?![\d.]|{_COUNTED}|{_TO}\$?[\d.]+{_COUNTED})|(今年|本年度|this year)|(明年|next year)|(去年|last year)", re.I)

_FIGURE = re.compile(rf"\d{_COUNTED}", re.I)
_THAN = r"(?:優於|高於|低於|超越|超過|超乎|勝過|符合|不及|擊敗|beat(?:s|ing)?|topp(?:ed|ing)|miss(?:ed|es|ing)?|above|below|exceed\w*)"
_BEAT = re.compile(rf"{_THAN}[^，,\d]{{0,12}}$", re.I)
#: 「優於市場預期」「市場預期」裡的預期不是公司的展望
_NOT_AHEAD = re.compile(rf"(?:{_THAN}|{_OTHERS.pattern})[^，,\d]{{0,16}}?(?:預期|預估|預測|財測|估計|expect\w*|estimat\w*|forecasts?|guidance)", re.I)


def _outlook(text: str) -> bool:
    return bool(_AHEAD.search(_NOT_AHEAD.sub("", text)))


#: 季別、年份、日期裡的數字不是金額。換成等長的中文數字,免得「撤回 Q4 營收…」「市場對 2027 年…」被它們切斷
_WHEN = re.compile(r"(?<=第)\s*[1-4](?=\s*季)|(?<=(?<![A-Za-z])Q)[1-4](?!\d)|(?<![\d.])[1-4](?=Q(?![A-Za-z]))|(?<=FY)\d{2,4}(?!\d)|(?<![\d.])\d{1,2}(?=\s*[月日])", re.I)


def _without_dates(text: str) -> str:
    plain = lambda m: m[0].translate(str.maketrans("0123456789", "〇一二三四五六七八九"))   # noqa: E731
    return _WHEN.sub(plain, _YEAR.sub(plain, text))


_GAP = r"[^\S\n]"                                            # 只收同一行的空白:換行是標題和內文的界線
_QUARTER_WORDS = r"下一?季|第\s*[一二三四]\s*季|(?<![A-Za-z])Q[一二三四]|[一二三四]Q|[本當該這]季|(?:first|second|third|fourth|this|the)[- ]quarter"
_QUARTER = re.compile(_QUARTER_WORDS, re.I)
_NOT_NEXT = re.compile(_QUARTER_WORDS.removeprefix("下一?季|"), re.I)      # 「下一季」本來就是展望
_NTH = (("一", "一|first"), ("二", "二|second"), ("三", "三|third"), ("四", "四|fourth"))
#: 只有括號並列才是同一季:「第一季（Q1）」「本季（第一季）」
_TWICE = re.compile(rf"({_QUARTER_WORDS})\s*[（(]\s*(?:FY[〇一二三四五六七八九]+\s*)?({_QUARTER_WORDS})\s*[)）]", re.I)


def _one_quarter(pair: re.Match) -> str:
    first, second = ({n for n, said_as in _NTH if re.search(said_as, q, re.I)} for q in pair.groups())
    return pair[1] if not first or not second or first == second else pair[0]


#: 小句界線;中文字之間、季別前面的空白也算(新聞標題常用空白斷句)
_BREAK = re.compile(r"[，,、：:]|(?<=[\u4e00-\u9fff])(?<![一二三四五六七八九])\s+(?=(?![一二三四五六七八九]{2})[\u4e00-\u9fff]|Q[一二三四])|\b(?:and|while|as|after|but)\b", re.I)
#: 緊接著逗號也還是在講這個數字:「輝達預估，下一季…」「展望第一季，營收…」
_HANDS_OVER = re.compile(r"(?:(?:預估|預計|預期|expects?|forecasts?)\s*|展望\s*(?:FY[〇一二三四五六七八九]+\s*)?(?:第\s*.\s*季|Q[一二三四]|[一二三四]Q|下一?季|明年|今年|二〇..\s*(?:會計年度|財年|年))[^，,]{0,6}|(?:財測|指引|展望|guidance|outlook)\s*)$", re.I)
#: 「公布財測，下一季營收為…」:有發布的動作,而且後面寫明是還沒到的那一期
_ISSUED = re.compile(r"(?:公布|公佈|發布|發佈|發表|釋出|提供|給出|開出|issu\w+|gave|giv\w+|provid\w+|releas\w+)[^，,\d]{0,10}(?:財測|指引|展望|guidance|outlook|forecast)\s*$", re.I)
_COMING = re.compile(r"下一?季|明年|將|可望|next (?:quarter|year)|will be", re.I)
#: 「未提供財測」「不再預估」「撤回展望」,以及「曾預計」「先前預估」
_DENIED = re.compile(r"(?:未(?!來)|沒|不(?!過|只|僅|斷|變)|無法|拒|撤|取消|暫停|暫緩|暫不|否認|避談|\bno\b|\bnot\b|n't\b|n’t\b|without|declin\w+|refus\w+|withdr\w+|suspend\w*|den(?:y|ied|ies)|曾|一度|先前|原先|原本|此前|上次|previously|earlier)"
                     r"[^，,；;\d]{0,24}$", re.I)
_CALLED = re.compile(r"\s*(?:的\s*(?:營收|毛利率|資本支出)?\s*(?:財測|展望|指引|目標)|(?:in |of )?[A-Za-z -]{0,24}?\b(?:is|are) (?:expected|forecast|projected))", re.I)


_PART_YEAR = re.compile(rf"{_QUARTER_WORDS}|[上下]半年|(?:first|second) half|單月|[〇一二三四五六七八九十]+\s*月(?!\s*[〇一二三四五六七八九十]+\s*日)", re.I)
_WHOLE_YEAR = re.compile(r"全年|整年|full.year|annual|(?<!of )(?<!fiscal )二〇..\s*(?:年|會計年度|財年)?|今年|明年|this year|next year", re.I)
_LOCAL = re.compile(r"新[台臺]幣|[台臺]幣|NT\$|NTD|TWD|New Taiwan|local currency", re.I)


def _covers_part_of_a_year(own: str, tail: str) -> bool:
    """整句到這個數字為止,最近講的期間是一季、半年或一個月,不是全年。「2027 年第一季」算一季,「第四季法說會說 2027 年…」算全年。"""
    part = list(_PART_YEAR.finditer(own))
    return bool(_PART_YEAR.search(tail)) or bool(part) and not _WHOLE_YEAR.search(re.sub(r"^\s*(?:of\s+)?(?:fiscal\s+)?二〇..", "", own[part[-1].end():]))


def _credited_to_others(rest: str) -> bool:
    """數字後面才說是誰估的:「…$145 billion according to analysts」「1,450 億美元，為市場共識」。別人自己的數字、拿來比的不算。"""
    for other in _OTHERS.finditer(rest):
        lead = rest[:other.start()]
        if re.search(r"(?:according to|based on|estimated by|\bper|\bby|根據|依據|引述|據)[^，,\d]{0,24}$", lead, re.I):
            return True
        if not _BEAT.search(lead) and not re.search(r"(?:versus|\bvs\b|than|compared (?:with|to)|相較|較|比)[^，,]{0,24}$", lead, re.I) and not _FIGURE.search(re.split(r"[，,；;]", rest[other.end():])[0]):
            return True
    return False


def _looks_ahead(before: str, tail: str, metric: str) -> bool:
    """這個數字是公司的展望:展望用語要直接帶出它。「財測亮眼，營收 1,158 億」只是附近有「財測」兩個字,不算。

    「預計」後面已經接過別的數字時,可以再帶到別的指標,不能帶到自己寫了季別、或重講同一指標的(那是實績)。
    """
    part = _NOT_AHEAD.sub("", re.split(r"[；;]", before)[-1])
    if _CALLED.match(tail):
        return not _DENIED.search(part)
    said = list(_AHEAD.finditer(part))
    if not said or _DENIED.search(part[:said[-1].start()]):
        return False
    word = said[-1]
    if len(_QUARTER.findall(_TWICE.sub(_one_quarter, part[word.end():]))) > 1:      # 「展望第四季，本季營收…」:後面那一季講的是實績
        return False
    figures = [m.end() for m in _FIGURE.finditer(part) if m.start() >= word.end()]
    if figures:
        own, earlier = part[figures[-1]:], part[:figures[-1]]
        again = all(any(m.lastgroup == metric for m in _METRICS.finditer(t)) for t in (own, earlier))
        return not again and not _NOT_NEXT.search(own)
    noun = re.fullmatch(r"財測|指引|目標|展望|guidance|outlook", word[0], re.I)
    after = word.end() if noun else word.end() + len(part[word.end():]) - len(part[word.end():].lstrip())      # 「預計 Q1 營收」的空白不是斷句
    breaks = list(_BREAK.finditer(part, after))
    if len(breaks) == 1 and _ISSUED.search(part[:breaks[0].start()]) and _COMING.search(part, breaks[0].end()):
        return True
    if breaks and word[0] == "展望" and _NOT_NEXT.search(part, breaks[0].end()):
        return False                                              # 「展望明年，本季營收…」
    if breaks:
        colon = breaks[0][0] in "：:"
        return len(breaks) == 1 and bool(_HANDS_OVER.search(part[:breaks[0].start()])) and (
            colon or not re.fullmatch(r"財測|指引|guidance|outlook", word[0], re.I))
    # 「財測亮眼 Q3 營收…」「財測創高第三季營收…」:名詞後面另起一季,講的是別的事
    return not (re.fullmatch(r"財測|指引|目標|guidance|outlook", word[0], re.I) and _NOT_NEXT.search(part, word.end()))


def _years(text: str, this_year: int) -> list[int]:
    return [int(m[1]) if m[1] else this_year + (1 if m[3] else -1 if m[4] else 0) for m in _YEAR.finditer(text)]


#: 不在八家裡、但常和它們寫在同一篇的公司;最近提到的是它們,數字就不是這一家的
_NEIGHBOURS = (r"美光|Micron|英特爾|(?<![A-Za-z])Intel(?![A-Za-z])|高通|Qualcomm|甲骨文|Oracle|蘋果|(?<![A-Za-z])Apple(?![A-Za-z])|特斯拉|Tesla|鴻海|廣達|緯創|緯穎|英業達|和碩|台達電|聯發科|聯電|日月光"
               r"|三星|Samsung|海力士|Hynix|戴爾|(?<![A-Za-z])Dell(?![A-Za-z])|美超微|Supermicro|Super Micro|艾司摩爾|ASML|(?<![A-Za-z])Arm(?![A-Za-z])|安謀|邁威爾|Marvell|CoreWeave|Anthropic|OpenAI"
               r"|SanDisk|鎧俠|Cisco|思科|Netflix|IBM|Palantir")
_COMPANY = re.compile(f"{_ANYONE.pattern}|{_NEIGHBOURS}", re.I)
_ALL_NAMES = re.compile(f"{_COMPANY.pattern}|供應商|客戶|對手|同業|夥伴|supplier|customer|rival", re.I)      # 同一句裡「輝達供應商預計」講的不是輝達
#: 法說固定會講的匯率基準。只認兩個位置:整句以它開頭、逗號後直接是「誰預計」;或整句以它收尾。夾在中間、後面還列別的條件都不算
_RATE = r"(?:an? (?:average )?exchange rate of (?:NT\$)?[\d.]*\d(?: NT dollars?)?(?: to (?:the|one|1) US dollar)?|(?:the |an? )?exchange rate assumption of (?:1|one) US dollar to [\d.]*\d NT dollars?)"
_FX_BASIS = re.compile(rf"^\s*(?:(?:在|以|依|按)?\s*(?:1\s*美元兌\s*(?:新[台臺]幣)?\s*[\d.]+\s*元(?:新[台臺]幣)?的?)?匯率假設(?:下|為基礎|為準)?|(?:[^\s，,]{{1,6}})?假設匯率為?\s*[\d.]+\s*元?|(?:assuming|based on) {_RATE})"
                       rf"\s*[，,]\s*(?=(?:{_ANYONE.pattern}|公司|we|the company|預計|預期|預估)\s*(?:預計|預期|預估|expects?|forecasts?|guides?|\d|[〇一二三四五六七八九十]))"
                       rf"|[，,]?\s*(?:assuming|based on) {_RATE}\s*\.?\s*$", re.I)
_IF = re.compile(r"若(?!干)|倘|如果|假如|假設|一旦|只要|除非|前提|\bif\b|不變的?(?:情況|情形|條件)?[之以]?下|(?:情況|情形|情境|條件)[之以]?下|barring|subject to|contingent|depend(?:s|ing) on|remains? unchanged|unless|assum(?:e|ing|es|ed|ptions?)\b|provided that|as long as|once ", re.I)
#: 變動的幅度或上下限,不是水準
_CHANGE = re.compile(r"(?:增加|減少|增|減|提高|提升|上調|下調|調高|調低|高出|多出|少了|縮減|擴大|成長|下滑|下降|\bby|rise|fall|drop)\s*了?\s*約?\s*(?:US)?\$?\s*$", re.I)
_BOUND = re.compile(r"(?:至少|逾|不到|不超過|不低於|最多|最高|at least|up to|more than|less than|no more than|over|under)\s*(?:US)?\$?\s*$", re.I)


def _stated(found: dict, article: dict, this_year: int) -> bool:
    """引用的新聞裡,有沒有公司自己這次說的這個數字。單位、指標、年份、是誰說的,四樣都要對上;分不清就當沒有。"""
    text = "\n".join(str(article.get(k) or "") for k in ("title", "summary", "excerpt", "fulltext"))
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    # 「第 1 季」「2027 年 第一季」先收成沒有空白的寫法,中文字間的空白才能當成標題的斷句
    text = re.sub(rf"第{_GAP}*([1-4一二三四]){_GAP}*季(?:{_GAP}+(?=(?!第)[\u4e00-\u9fff]))?", r"第\1季", re.sub(rf"(?<=\d){_GAP}+(?=[年月日])", "", text))
    text = re.sub(rf"(?<=[年度]){_GAP}+(?=第.季|\d)", "", text)
    _, words, items = COMPANIES[found["company"]]
    unit, metric = items[found["item"]]
    title, year, item = str(article.get("title") or ""), found["year"], found["item"]
    if not re.search(words, text, re.I) or not re.search(words, title, re.I) and _ANYONE.search(title):
        return False                                          # 標題只講別家公司

    own_words = re.compile(rf"(?:{words}|公司|管理層|the company)\s*(?:則|自己|本身|管理層)?\s*(?:{_SAYS})", re.I)
    outsider = any(not _BEAT.search(title[:m.start()]) for m in _OTHERS.finditer(title))      # 「外資：…」「小摩解密」整篇是別人的看法

    def dated(before: str, clause: str) -> bool:
        """數字前最近的年份要是這一年;前面沒寫看同一小句,再沒有才看整篇。"""
        own = _years(before, this_year)[-1:] or _years(clause, this_year)[:1]
        if own or not year:
            return not year or own == [year]
        return year in _years(text, this_year) or year == this_year and bool(re.search(r"全年|full.year", text, re.I))

    def said(before: str, after: str) -> bool:
        """最近提到的公司要是這一家;前面提過別人的估計,之後要有「公司+預計」。"""
        names = _ALL_NAMES.findall(before) or _COMPANY.findall(earlier)[-1:]      # 這句沒寫是誰,就看前面最近講到的那家
        if names and not re.fullmatch(words, names[-1], re.I):
            return False
        for other in _OTHERS.finditer(before):
            rest = re.split(r"[，,；;]", before[other.end():], maxsplit=1)
            if _BEAT.search(before[:other.start()]) and len(rest) == 2 and _outlook(rest[1] + after):
                continue                                      # 「優於市場預期，預計…」比完了,主詞還是公司
            # 「分析師表示，輝達…預計達」整句都是別人說的;「市場預期 1,400 億，輝達預計…」才換成公司說
            if len(rest) < 2 or not _FIGURE.search(rest[0]) or not own_words.search(rest[1]):
                return False
        return True

    def metric_of(before: str, start: int, after: str) -> re.Match | None:
        """數字講的是哪個指標:同一小句裡緊接在前的,再來是後面的;中間隔著別的數字就不沿用。"""
        ahead = list(_METRICS.finditer(before))[-1:]
        gap = _FIGURE.search(before[ahead[0].end():]) if ahead else None
        if ahead and ahead[0].start() >= start and not gap:
            return ahead[0]
        if behind := _METRICS.search(after):
            return behind
        if ahead and (not gap or ahead[0].start() >= start and re.search(r"(?:至|到|為|\bto)\s*約?\s*$", before)):
            return ahead[0]
        return None

    earlier = sentence = ""
    for written in re.split(r"([。！？\n]|\.\s+|\s[-|–]\s(?=[^-|–]*$))", text):
        earlier, sentence = earlier + sentence, _without_dates(written)                        # 等長,位置和原文對得上;只有比年份時才看原文
        if len(re.findall(r"[|｜\t]", sentence)) > 1 or _IF.search(_FX_BASIS.sub("", sentence)):
            continue                                          # 表格分不清哪一欄是誰、哪一季;有附帶條件的不是正式財測
        for m in _written(found["low"], found["high"], unit).finditer(sentence):
            before = sentence[:m.start()]
            start = max(before.rfind(c) for c in "，,；;") + 1
            ahead = re.search(r"[，,；;]", sentence[m.end():])
            clause = sentence[start:m.end() + ahead.start() if ahead else None]
            after = clause[m.end() - start:]
            tail = re.split(r"、|\b(?:and|while|as|after)\b", after)[0]
            tail = "" if _FIGURE.search(tail) else tail           # 後面又有別的數字,「財測」講的是那一個
            near = metric_of(before, start, after)
            led = near is not None and near.string is before
            if (not near or near.lastgroup != metric or not _looks_ahead(before, tail, metric) or outsider and not own_words.search(before)
                    or _NOT_NEW.search(before[start:]) or not dated(written[:m.start()], written[start:start + len(clause)]) or not said(before, tail)):
                continue
            if item.startswith("下一季") and re.search(r"全年|full.year|annual", clause, re.I):
                continue
            figures = [f.end() for f in _FIGURE.finditer(before)]
            own = before[figures[-1] if figures else 0:]
            if not item.startswith("下一季") and _covers_part_of_a_year(before, tail) or _credited_to_others(sentence[m.end():]):
                continue
            if found["low"] == found["high"] and re.search(rf"\d\s*(?:{'億(?:美元|美金)?|billion|bn' if unit == MONEY else '[%％]|percent'})?{_TO}(?:US)?\$?\s*$", before, re.I):
                continue                                      # 區間的上限,不是單一數字
            grows = item.endswith("成長")
            if not grows and _CHANGE.search(before) or _BOUND.search(before) or re.match(r"\s*(?:以上|以下|or more|or less)", tail, re.I):
                continue
            if item.startswith("下一季") and (years := list(_WHOLE_YEAR.finditer(before))) and not _QUARTER.search(before, years[-1].end()):
                continue                                      # 「預計 2027 年毛利率 73%」不是下一季
            if "美元" in item and _LOCAL.search(own + tail):
                continue
            grown = before[max(0, near.start() - 12):] if led else clause
            if grows and (not re.search(r"成長|年增|增長|grow|increase", grown, re.I) or re.search(r"季增|季成長|sequential", grown, re.I)):
                continue
            return True
    return False


def verify(text: str, lookup, this_year: int | None = None) -> str:
    """數字在引用的新聞裡對不上的「財測」行整行拿掉。編號換成連結之前做。"""
    out, this_year = [], this_year or dt.datetime.now(_TPE).year
    for line in str(text or "").split("\n"):
        if _ROW.match(line):
            found = _read(line)
            if not found or not any(isinstance(n, dict) and _stated(found, n, this_year) for n in map(lookup, _ID.findall(line))):
                print("[guidance] 引用的新聞裡對不上這個財測,略過 1 行", flush=True)
                continue
        out.append(line)
    return "\n".join(out)


def _last(said: list, new: dict, before: str) -> tuple[dict | None, int]:
    """(上次那一筆, 上次是哪一年的;同一年或下一季項目為 0)。"""
    past = [r for r in said if r["company"] == new["company"] and r["item"] == new["item"] and r["date"] < before]
    for year in (new["year"], new["year"] - 1 if new["year"] else None):
        hit = max((r for r in past if r["year"] == year), key=lambda r: r["date"], default=None)
        if hit:
            return hit, 0 if year == new["year"] else year
    return None, 0


def take(text: str, quotes: dict) -> str:
    """抽出「財測」各行放進 `quotes["GUIDANCE"]["new"]`,回其餘文字。離上次差太多(多半是單位錯)的不收。"""
    known, left, new = quotes.get("GUIDANCE") or {}, [], []
    for line in str(text or "").split("\n"):
        if not _ROW.match(line):
            left.append(line)
            continue
        found = _read(line)
        at = known.get("today", {}).get(found["company"]) if found else None
        if not at or any(r["company"] == found["company"] and r["item"] == found["item"] and r["year"] == found["year"]
                         and r["date"] >= at[:10] for r in [*known["said"], *new]):
            continue                                          # 不在財報後的那幾天,或這次財報已經記過
        old, _ = _last(known["said"], found, at[:10])
        if old and not 0.4 <= (found["low"] + found["high"]) / (old["low"] + old["high"]) <= 2.5:
            print(f"::warning::guidance_out_of_range:{found['company']}", flush=True)
            continue
        new.append({k: found[k] for k in _KEYS[:-1]} | {"date": at[:10]} | ({"basis": True} if found["basis"] else {}))
    if known:
        known["new"] = new
    return "\n".join(left)


# ── 比較與版面 ──────────────────────────────────────────────────────────

def verdict(old: dict, new: dict, other_year: int = 0) -> str:
    if new.get("basis"):
        return "口徑改了，不能直接比"
    low, high = new["low"] - old["low"], new["high"] - old["high"]
    if not low and not high:
        return f"和 {other_year} 年相同" if other_year else "沒變"
    up = low + high > 0
    if "稀釋" in new["item"]:                                   # 數字愈小愈好,不寫高低
        return "加重" if up else "減輕"
    if not low + high:
        return "區間縮小" if low > 0 else "區間放寬"
    if other_year:
        return f"比 {other_year} 年{'高' if up else '低'}"
    if new["item"].startswith("下一季"):
        return "比上次高" if up else "比上次低"
    if low * high < 0:
        return "區間縮小" if low > 0 else "區間放寬"
    return ("調" if low and high else ("下限" if low else "上限") + ("提" if up else "降")) + ("高" if up else "低")


def _figure(row: dict) -> str:
    low, high = (f"{row[k]:,g}" for k in ("low", "high"))
    unit = COMPANIES[row["company"]][2][row["item"]][0].replace(" 億美元", " 億").replace(" 個百分點", " 點")
    return (low if low == high else f"{low}～{high}") + unit


def _whole(row: dict) -> str:
    return f'<span style="white-space:nowrap;">{_figure(row)}</span>'      # 「億」不掉到下一行


def card(known: dict | None) -> tuple[str, str]:
    """(標題, 對照表);沒有可以比的就回空字串。"""
    moved, same, names, shown = [], [], [], []
    rows = (known or {}).get("new") or []
    many = len({r["company"] for r in rows}) > 1
    for new in sorted(rows, key=lambda r: list(COMPANIES).index(r["company"])):
        old, year = _last(known["said"], new, new["date"])
        if not old:
            continue
        name = COMPANIES[new["company"]][0]
        names += [] if name in names else [name]
        shown.append(new)
        label = (f"{new['year']} 年" if new["year"] else "") + new["item"].replace("下一季海外廠", "海外廠")
        said = verdict(old, new, year)
        if said == "沒變":
            same.append((f"{name} " if many else "") + f"{label}（{_figure(new)}）")
            continue
        colour = UP if said.endswith("高") else DOWN if said.endswith("低") else ""
        mark = f'<b style="color:{colour};">{said}</b>' if colour else f"<b>{said}</b>"
        if many and (name,) not in moved:
            moved.append((name,))
        moved.append((f"<b>{htmllib.escape(label)}</b><br>{mark}",
                      _whole(old) + (f'<div style="font-size:13px;color:{SUB};">{year} 年</div>' if year else ""), _whole(new)))
    if not names:
        return "", ""
    foot = "；".join(x for x in (
        f"沒變的：{'、'.join(same)}" if same else "",
        "金額是美元" if any(COMPANIES[r["company"]][2][r["item"]][0] == MONEY for r in shown) else "",
        "「下一季」每次往後一季，只比高低" if any(r["item"].startswith("下一季") and "稀釋" not in r["item"] for r in shown) else "") if x)
    title = f"{'、'.join(names)}：這次和上次的說法{'差在哪' if moved else '一樣'}"
    return title, (f'<div style="font-size:17px;font-weight:700;line-height:1.5;margin:0 0 8px;">{title}</div>'
                   + (table(("", "上次說", "這次說"), moved, "40%") if moved else "")
                   + (f'<div style="font-size:15px;line-height:1.6;margin:8px 0 0;">{htmllib.escape(foot)}。</div>' if foot else ""))


def others(lines: list | None, known: dict | None) -> list:
    """台積電專版「法說會上還說了」裡,對照表已經有的項目不再列一次。"""
    shown = [r["item"] for r in (known or {}).get("new") or [] if r["company"] == "TSM" and _last(known["said"], r, r["date"])[0]]
    return [row for row in lines or [] if not any(item in row[0] or item == "美元營收成長" and "營收" in row[0] for item in shown)]


def attach(items: list, known: dict | None) -> list:
    """放進提到這家公司的那則深度解讀;三則都沒提到就自己排在最後。原本的清單不改動。"""
    try:
        title, html = card(known)
    except Exception as exc:   # noqa: BLE001 - 少一張表不可讓晨報斷
        print(f"::warning::guidance_card_failed:{type(exc).__name__}", flush=True)
        return items
    if not html:
        return items
    block = f'<div style="margin:0 0 20px;">{html}</div>'
    words = "|".join(COMPANIES[c][1] for c in dict.fromkeys(r["company"] for r in known["new"]))
    at = next((i for i, item in enumerate(items) if re.search(words, item["title"], re.I)), None)
    if at is None:
        return [*items, {"title": title, "line": "", "rows": [], "links": {}, "grade": "", "card": block}]
    return [{**item, "card": item.get("card", "") + block} if i == at else item for i, item in enumerate(items)]
