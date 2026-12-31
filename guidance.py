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
_CAPEX = r"資本支出|capex|capital (?:expenditure|spending|budget)"
_REVENUE = r"營收|營業收入|銷售|revenue|net sales"
_MARGIN = r"毛利率|gross margin"
#: 公司 → (信裡的名稱, 新聞裡的寫法, {項目: (單位, 新聞裡的寫法)})。「下一季」開頭的每次往後一季,其餘是全年。
COMPANIES = {
    "TSM": ("台積電", r"台積電|TSMC", {"美元營收成長": (RATE, _REVENUE), "資本支出": (MONEY, _CAPEX),
                                     "下一季海外廠稀釋毛利率": (POINTS, r"稀釋|dilut")}),
    "NVDA": ("輝達", r"輝達|NVIDIA", {"下一季營收": (MONEY, _REVENUE), "下一季毛利率": (RATE, _MARGIN)}),
    "META": ("Meta", r"Meta|臉書", {"資本支出": (MONEY, _CAPEX), "總費用": (MONEY, r"總費用|總支出|total expenses"), "下一季營收": (MONEY, _REVENUE)}),
    "GOOGL": ("Alphabet", r"Alphabet|Google|谷歌", {"資本支出": (MONEY, _CAPEX)}),
    "MSFT": ("微軟", r"微軟|Microsoft", {"資本支出": (MONEY, _CAPEX), "下一季營收": (MONEY, _REVENUE), "下一季 Azure 成長": (RATE, r"Azure")}),
    "AMZN": ("亞馬遜", r"亞馬遜|Amazon", {"資本支出": (MONEY, _CAPEX), "下一季營收": (MONEY, _REVENUE),
                                        "下一季營業利益": (MONEY, r"營業利益|營業利潤|營業收益|operating income")}),
    "AMD": ("超微", r"超微|AMD", {"下一季營收": (MONEY, _REVENUE), "下一季毛利率": (RATE, _MARGIN)}),
    "AVGO": ("博通", r"博通|Broadcom", {"下一季營收": (MONEY, _REVENUE), "下一季 AI 營收": (MONEY, r"AI")}),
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
_ROW = re.compile(r"^\s*(?:[-*•]\s+)?\**財測\**\s*[｜|]")        # 格式殘缺的也算,不能留在信裡
_ID = re.compile(r"\[(N\d{1,4})\]")
_AHEAD = re.compile(r"預估|預計|預期|展望|財測|指引|目標|上看|將|expect|outlook|guid|forecast|project|anticipat", re.I)
#: 數字前面是這些字,講的就是上次的、別人的或拿來比的,不是公司這次說的
_NOT_NEW = re.compile(r"(?:由|從)[^\d]{0,6}$|(?:原先|原本|原預|先前|此前|上次|上季|前一季|市場|分析師|共識|高於|低於|優於"
                      r"|\bfrom\b|prior|previous|versus|\bvs\b|above|below|consensus|analysts?)[^\d，,。]{0,14}$", re.I)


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


def _written(value: float, unit: str) -> str:
    """這個數字在新聞裡可能的寫法。區間的前一個數字常省略單位。"""
    plain = re.escape(f"{value:g}") + r"(?:\.0+)?"
    if unit != MONEY:
        return rf"(?<![\d.]){plain}(?![\d.]*\d)"
    english = re.escape(f"{value / 10:g}") + r"(?:\.0+)?"
    return (rf"(?<![\d.]){plain}(?![\d.]*\d)(?=[^\d。]{{0,6}}(?:億|\d+(?:\.\d+)?\s*億))"
            rf"|(?<![\d.]){english}(?![\d.]*\d)(?=[^\d]{{0,14}}(?:\d+(?:\.\d+)?\s*)?(?:billion|bn\b|B\b))")


_ANYONE = re.compile("|".join(words for _, words, _ in COMPANIES.values()), re.I)


def _stated(found: dict, article: dict, this_year: int) -> bool:
    text = " ".join(str(article.get(k) or "") for k in ("title", "summary", "excerpt", "fulltext")).replace(",", "")
    _, words, items = COMPANIES[found["company"]]
    unit, topic = items[found["item"]]
    title = str(article.get("title") or "")
    if not re.search(words, text, re.I) or not re.search(words, title, re.I) and _ANYONE.search(title):
        return False                                          # 標題只講別家公司
    year = found["year"]
    near = {year: "", this_year: r"|今年|全年|本年度|full.year|this year", this_year + 1: r"|明年|next year"}.get(year, "")

    def dated(sentence: str) -> bool:
        """句子自己寫了年份就要是這一年;沒寫才看整篇。"""
        own = re.findall(r"(?<!\d)20\d\d(?=\s*年|\D)", sentence)
        return not year or (str(year) in own if own else bool(re.search(str(year) + near, text, re.I)))

    def fresh(value: float, sentence: str) -> bool:
        """數字前最近提到的公司要是這一家,而且不是上次的或別人估的。"""
        for m in re.finditer(_written(value, unit), sentence):
            names = _ANYONE.findall(sentence[:m.start()])
            if not _NOT_NEW.search(sentence[:m.start()]) and (not names or re.fullmatch(words, names[-1], re.I)):
                return True
        return False
    return any(re.search(topic, s, re.I) and _AHEAD.search(s) and dated(s) and fresh(found["low"], s) and fresh(found["high"], s)
               for s in re.split(r"[。；！？\n]|\.\s+", text))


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
