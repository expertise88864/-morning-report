"""國際素材:Google 新聞「世界」主題英文版與法廣中文,依嚴重度排序,英文先找中文報導(2026-12-27 使用者同意)。

12 封信對照 50 件國際大事,33 件根本沒收到:查詢寫死、每條只看前 10 則。同一天實測 15 件大事,
原本的取材收到 8 件,加上這個主題 15 件都有。只給撰稿看,不進 `news`、不進計分。
排序看死傷、動武、政權更替、航道與制裁,再加和台灣的關聯;幾家媒體在報不加分。
"""
from __future__ import annotations

import datetime as dt
import re

import news_slots
import world_severity

FEEDS = {
    "世界-國際要聞": "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en",
    "世界-法廣中文": "https://www.rfi.fr/tw/rss",
}
LIMIT, OLD_CAP, LOOKUPS = 40, {"國際要聞": 16, "法廣中文": 6}, 6

#: 地區 → {英文: 中文}。英文事件靠它找中文報導,也用來確認每個地區都看過。
PLACES = {
    "歐洲與俄烏": {"Ukrain": "烏克蘭", "Russia": "俄羅斯", "Kyiv": "基輔", "Moscow": "莫斯科", "Poland": "波蘭", "Polish": "波蘭", "Finland": "芬蘭",
              "Finnish": "芬蘭", "German": "德國", "France": "法國", "French": "法國", "Brit": "英國", "U.K.": "英國", "Ital": "義大利", "Spain": "西班牙",
              "Serbia": "塞爾維亞", "Hungar": "匈牙利", "Romania": "羅馬尼亞", "Greece": "希臘", "Turk": "土耳其", "Sweden": "瑞典", "Norw": "挪威",
              "Denmark": "丹麥", "Greenland": "格陵蘭", "Belarus": "白俄羅斯", "Moldova": "摩爾多瓦", "NATO": "北約", "Vatican": "教宗", "Pope": "教宗"},
    "中東": {"Israel": "以色列", "Gaza": "加薩", "Iran": "伊朗", "Leban": "黎巴嫩", "Hezbollah": "真主黨", "Hamas": "哈瑪斯", "Syria": "敘利亞",
           "Yemen": "葉門", "Houthi": "胡塞", "Saudi": "沙烏地", "Riyadh": "利雅德", "Iraq": "伊拉克", "Qatar": "卡達", "Emirat": "阿聯", "Egypt": "埃及", "Hormuz": "荷姆茲"},
    "東亞": {"China": "中國", "Chinese": "中國", "Taiwan": "台灣", "Hong Kong": "香港", "Japan": "日本", "Tokyo": "東京", "South Korea": "南韓",
           "North Korea": "北韓", "Pyongyang": "北韓"},
    "東南亞與印度": {"India": "印度", "Pakistan": "巴基斯坦", "Afghan": "阿富汗", "Bangladesh": "孟加拉", "Sri Lanka": "斯里蘭卡", "Nepal": "尼泊爾",
               "Philippin": "菲律賓", "Manila": "菲律賓", "Vietnam": "越南", "Thai": "泰國", "Cambodia": "柬埔寨", "Myanmar": "緬甸", "Malaysia": "馬來西亞",
               "Indonesia": "印尼", "Singapore": "新加坡"},
    "其他": {"Sudan": "蘇丹", "Chad": "查德", "Nigeria": "奈及利亞", "Congo": "剛果", "Ethiopia": "衣索比亞", "Somalia": "索馬利亞", "Kenya": "肯亞",
           "South Africa": "南非", "Mali": "馬利", "Venezuela": "委內瑞拉", "Cuba": "古巴", "Mexic": "墨西哥", "Brazil": "巴西", "Colombia": "哥倫比亞",
           "Peru": "秘魯", "Ecuador": "厄瓜多", "Argentin": "阿根廷", "Chile": "智利", "Paraguay": "巴拉圭", "Haiti": "海地", "Canad": "加拿大", "Australia": "澳洲"},
}
#: 英文事件詞 → 中文查詢詞(查詢與核對共用)。順序就是優先序。
_EVENTS = tuple((re.compile(en, re.I), zh) for en, zh in (
    (r"earthquake|quake", "地震"), (r"flood", "洪水 OR 洪災 OR 水災"), (r"volcano|erupt", "火山"), (r"wildfire", "野火"), (r"typhoon|cyclone|hurricane", "颱風 OR 颶風"),
    (r"stampede|crush", "踩踏 OR 推擠"), (r"plane crash|jet crash|aircraft crash", "墜機"), (r"ferry|capsiz|shipwreck", "沉船 OR 翻覆"), (r"outbreak|virus|cholera|ebola|mers", "疫情"),
    (r"impeach|ouster|convict", "彈劾 OR 定罪"), (r"coup", "政變"), (r"ceasefire|truce|peace (?:deal|talks|plan)", "停火 OR 和平"), (r"nuclear", "核"), (r"sanction", "制裁"),
    (r"missile", "飛彈 OR 導彈"), (r"drone", "無人機"), (r"airstrike|air strike|strikes?\b|bomb", "空襲 OR 攻擊 OR 轟炸"), (r"election|vote|poll", "選舉 OR 大選"),
    (r"prime minister|cabinet|parliament", "總理 OR 首相 OR 國會"), (r"tariff|trade deal", "關稅 OR 貿易"), (r"hostage", "人質"), (r"protest", "抗議 OR 示威"),
    (r"kill|dead|deaths?\b|die[sd]?\b", "死亡 OR 罹難 OR 喪生 OR 身亡 OR 死"), (r"attack|gunmen|soldiers|troops|war\b", "攻擊 OR 襲擊 OR 軍")))
_WORDS = dict(zip("three four five six seven eight nine ten eleven twelve dozens scores hundreds thousands".split(), (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 24, 40, 200, 2000)))
_N = r"(\d{1,3}(?:,\d{3})+|\d+|" + "|".join(_WORDS) + ")"
_DEATHS = re.compile(rf"\b{_N}\s+(?:[a-z'-]+\s+){{0,3}}(?:killed|dead|deaths?|die[sd]?)\b|\b(?:kill(?:s|ed|ing)?|deaths?|dead)\s+(?:at least\s+|more than\s+|over\s+)?{_N}\b(?!\s*(?:injur|wound|hurt))|"
                     r"(\d{1,3}(?:,\d{3})+|\d+)\s*(?:多|餘|幾)?\s*[人名](?:[^傷\d]{0,4})(?:死|罹難|喪生|遇害|身亡)|(?:死|罹難|喪生|遇害|身亡)[^傷\d]{0,4}?(\d{1,3}(?:,\d{3})+|\d+)|(\d+)死", re.I)
_DEAD = re.compile(r"死|罹難|喪生|遇害|身亡|\bkill|\bdead\b|\bdeath|\bdie[sd]?\b", re.I)
_RULES = tuple((points, re.compile(pattern, re.I)) for points, pattern in (
    (3, r"政變|下台|辭職|罷免|彈劾|定罪|倒閣|斷交|戒嚴|coup|impeach|ousted|resign|convict|sever(?:s|ed)? ties|martial law|(?:president|leader|minister).{0,12}(?:dies|killed|arrested)"),
    (3, r"declaration of war|declares? war|開戰|宣戰|入侵|空襲|飛彈|導彈|擊落|領空|越境|轟炸|執法|海警|airstrike|air strike|missile|shot down|shoots? down|airspace|invad|incursion|warship|wave of strikes|strikes? on"),
    (3, r"荷姆茲|紅海|海峽|水雷|油輪|油田|煉油|管線|電廠|Hormuz|Red Sea|\bstrait|tanker|pipeline|refiner|power (?:plant|grid)|oil field"),
    (2, r"停火|和平|協議|條約|制裁|禁運|管制|ceasefire|truce|treaty|peace deal|sanction|embargo|export ban"),
    (2, r"疫情|病毒|首例|駭客|暗殺|間諜|核武|核子|outbreak|virus|assassinat|\bhack|espionage|\bspy|nuclear"),
    (1, r"大選|選舉|國會|最高法院|峰會|election|parliament|supreme court|summit"),
    (1, r"地震|洪|颱風|颶風|野火|火山|空難|墜機|沉船|earthquake|flood|typhoon|hurricane|wildfire|volcano|crash|capsiz")))
_MINOR = re.compile(r"槍擊|搶劫|車禍|名人|王室|婚|藝人|明星|足球|球員|旅遊|美食|celebrity|royal|wedding|soccer|football|recipe|tourist|travel tips|opinion|"
                    r"\bwatch:|photos?:|what to know|explained|how to|king charles|prince|christmas message|roasted|humiliat|movie|電影|裝扮|設計師", re.I)
_TAIWAN = re.compile(r"台灣|臺灣|台海|共機|共艦|Taiwan", re.I)
_NEAR = re.compile(r"中國|美國|日本|南韓|北韓|菲律賓|晶片|荷姆茲|川普|China|Chinese|Japan|Korea|Philippin|chip|Hormuz|Trump", re.I)


def score(title) -> int:
    """嚴重度(死傷、動武、政權、航道、制裁)加上和台灣的關聯。"""
    text = str(title or "")
    points = sum(p for p, rule in _RULES if rule.search(text))
    if _DEAD.search(text):
        toll = max([_WORDS.get(n.lower()) or int(n.replace(",", "")) for found in _DEATHS.findall(text) for n in found if n] or [1])
        points += 3 if toll >= 50 else 2 if toll >= 10 else 1 if toll >= 3 else 0
    points += {0: -2, 2: 1}.get(world_severity.rank(text), 0)      # 無災損的有感地震、地方治安往後;戰事與軍方表態往前
    return points + (2 if _TAIWAN.search(text) else 1 if _NEAR.search(text) else 0) - (3 if _MINOR.search(text) else 0)


def region(title) -> str:
    text = str(title or "")
    return next((name for name, places in PLACES.items() if any(en in text or zh in text for en, zh in places.items())), "")


def pick(items: list, category, limit: int = LIMIT) -> list:
    """`items` 依嚴重度排好、同一件事最多兩則;每個來源類別有上限。有新聞的地區至少留一則。"""
    ranked = sorted(items, key=lambda n: -score(n.get("title")))
    counts: dict = {}
    kept = []
    for n in news_slots.spread(ranked, len(ranked), 2, refill=False):
        name = category(n)
        counts[name] = counts.get(name, 0) + 1
        if counts[name] <= OLD_CAP.get(name, 4):
            kept.append(n)
    head, tail = kept[:limit], kept[limit:]
    for name in PLACES:
        if not any(region(n.get("title")) == name for n in head):
            head += [n for n in tail if region(n.get("title")) == name][:1]
    return head


def chinese_query(title) -> tuple[str, list, list] | None:
    """英文標題 → (查詢字串, 地名, 事件詞);認不出地名或事件就不查。"""
    text = str(title or "")
    if re.search(r"[\u4e00-\u9fff]", text):
        return None
    places = list(dict.fromkeys(zh for group in PLACES.values() for en, zh in group.items() if en in text))[:2]
    event = next((zh for rule, zh in _EVENTS if rule.search(text)), "")
    return (f"{' '.join(places)} {event}" if " OR " not in event else f"{' '.join(places)} ({event})", places, event.split(" OR ")) if places and event else None


def add_chinese(items: list, search, seconds_left, floor: float, limit: int = LOOKUPS) -> int:
    """前幾名英文事件各查一次中文報導,放進 `item["zh"]`。`search(查詢)` 回新聞清單。

    標題要同時有地名與事件詞、數字不衝突才收;是不是同一件事由撰稿再判斷。查詢少量依序做,失敗就停(Google 會限流)。
    """
    found = tried = 0
    for item in items:
        query = chinese_query(item.get("title"))
        if not query:
            continue
        if tried >= limit or seconds_left() < floor:
            break
        tried += 1
        try:
            rows = search(query[0])
        except Exception as exc:   # noqa: BLE001 - 找不到中文就用英文
            print(f"[world] 中文報導查詢停止: {type(exc).__name__}", flush=True)
            break
        numbers = news_slots.numbers(item.get("title"))
        for row in rows:
            title = str(row.get("title") or "")
            theirs = news_slots.numbers(title)
            if all(p in title for p in query[1]) and any(e in title for e in query[2]) and not (numbers and theirs and not numbers & theirs):
                item["zh"], found = row, found + 1
                break
    print(f"[world] 英文事件找中文報導:{found}/{tried}", flush=True)
    return found


def recent(entries: list, published, now: dt.datetime, hours: int = 30) -> list:
    """有日期而且在 `hours` 小時內的項目(沒有日期不收)。"""
    return [e for e in entries if (when := published(e)) is not None and now - when < dt.timedelta(hours=hours)]
