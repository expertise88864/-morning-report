"""前沿科技素材:一般新聞每天四五百則搶 30 格,AI、資安、晶片管制常排不進去(2026-12-27 使用者同意加來源)。

12 封信對照 58 件科技大事:17 件是「收到了但沒選」、19 件沒收到。這裡另開一塊給撰稿看,
不改任何重要性分級與計分關鍵字,也不進 `news`,所以不影響排名與預測。
"""
from __future__ import annotations

import collections
import re

import news_slots
import week_themes

LIMIT, PER_EVENT = 16, 2
FEEDS = {
    "Techmeme": "https://www.techmeme.com/feed.xml",
    "OpenAI": "https://openai.com/news/rss.xml",
    "Google AI": "https://blog.google/technology/ai/rss/",
    "iThome": "https://www.ithome.com.tw/rss",
    "SK hynix": "https://news.skhynix.com/feed/",
    "Samsung": "https://news.samsung.com/global/feed",
    "DIGITIMES": "https://www.digitimes.com/rss/daily.xml",
    "Korea Herald": "https://www.koreaherald.com/rss/newsAll",
    "Yonhap": "https://en.yna.co.kr/RSS/news.xml",
}
#: 前沿科技的主體。純股價、行銷與教學稿另外扣掉。
_TOPIC = re.compile(
    r"OpenAI|Anthropic|Claude|ChatGPT|GPT-|Gemini|DeepMind|DeepSeek|Qwen|千問|Kimi|月之暗面|Mistral|Grok|\bxAI\b|Llama|"
    r"人工智慧|生成式|大模型|語言模型|AI ?(?:模型|代理|安全|法案|晶片|監管|機構|泡沫)|機器人|量子|自駕|"
    r"輝達|NVIDIA|黃仁勳|超微|美超微|Super ?Micro|微軟|Microsoft|蘋果|Apple|iOS|Meta\b|亞馬遜|Amazon|Google|谷歌|特斯拉|Tesla|"
    r"資安|駭客|遭駭|駭入|勒索|漏洞|零時差|走私|晶片|半導體|曝光機|HBM|DRAM|NAND|稀土|星鏈|Starlink|資料中心|"
    r"\bAI\b|artificial intelligence|chip|semiconductor|foundry|data cent|robot|quantum|cyber|\bhack|malware|ransom|zero-day|smuggl|rare earth", re.I)
_RULES = tuple((points, re.compile(pattern, re.I)) for points, pattern in (
    (3, r"失控|外洩|遭駭|駭入|入侵|攻擊|漏洞|零時差|勒索|走私|起訴|調查|禁令|禁止|禁售|禁用|全面禁|法案|立法|監管|判決|反壟斷|違法|下架|延後上市|暫緩|"
        r"rogue|breach|\bhack|leak|vulnerab|zero-day|ransom|smuggl|indict|charge[sd]|lawsuit|\bsu(?:e|es|ed|ing)\b|probe|\bban|antitrust|regulat|\bbill\b|court|warn|halt|delay"),
    (2, r"發布|推出|亮相|開源|登場|上線|突破|首款|首度|首次|首個|自研|launch|unveil|releas|introduc|debut|open-source|first|breakthrough|benchmark"),
    (2, r"收購|併購|融資|上市|IPO|投資案|估值|募資|買廠|acqui|rais(?:e|es|ed|ing)|invest|merger|valuation|stake"),
    (2, r"量產|擴產|停產|售罄|缺貨|產能|設廠|蓋廠|mass production|sold out|capacity|shortage|supply deal|plant"),
    (2, r"OpenAI|Anthropic|DeepMind|DeepSeek|前沿模型|Kimi|frontier"),
))
_MINOR = re.compile(r"概念股|漲停|跌停|法人|目標價|外資|買超|賣超|盤中|開盤|收盤|股價|ETF|基金|教學|開箱|優惠|促銷|折扣|懶人包|直播|"
                    r"徵才|研討會|論壇|競賽|得獎|\b(?:tips|gift|holiday|recap|podcast|webinar|stocks? to buy|shares (?:rise|fall)|dividend)\b", re.I)
#: (上限, 主題或公司)。標題寫法差很多的同一件事,字詞重疊認不出來,靠這裡擋。
_CAPS = tuple((cap, re.compile(pattern, re.I)) for cap, pattern in (
    (2, r"走私|smuggl"), (2, r"管制法案|管制法|出口管制|export (?:control|curb)"), (2, r"稀土|rare earth"), (3, r"個資|外洩|breach|leak"),
    (3, r"OpenAI|ChatGPT|GPT-"), (3, r"Anthropic|Claude"), (3, r"Google|Gemini|DeepMind"), (3, r"輝達|NVIDIA|黃仁勳"), (2, r"蘋果|Apple|iOS"),
    (2, r"微軟|Microsoft"), (2, r"特斯拉|Tesla|馬斯克|Musk|SpaceX|星鏈|Starlink"), (3, r"三星|Samsung"), (3, r"SK ?海力士|SK hynix")))
_OFFICIAL = ("OpenAI", "Google AI", "SK hynix", "Samsung")


def on_topic(title) -> bool:
    return bool(_TOPIC.search(str(title or "")))


def score(item: dict, breadth: int = 1) -> int:
    """具體的事故、管制、新產品、交易與產能加分;股價與行銷稿扣分;多家在報加分(最多 3)。"""
    title, source = str(item.get("title") or ""), str(item.get("source") or "")
    points = sum(p for p, rule in _RULES if rule.search(title)) - (4 if _MINOR.search(title) else 0)
    return points + min(breadth - 1, 3) + (3 if source == "Techmeme" else 1 if source in _OFFICIAL else 0)


def pick(extra: list, news: list, shown: list, limit: int = LIMIT) -> list:
    """`extra` 是這裡的專用來源,`news` 是一般新聞;`shown` 是別段已經給過的,不重複給、講同一件事的也扣分。
    同一件事最多兩則,同一個主題(例如晶片走私)也最多兩則、同一家公司最多三則。"""
    given = {id(n) for n in shown or []}
    pool = [n for n in [*(extra or []), *(news or [])]
            if id(n) not in given and not n.get("date_missing") and on_topic(n.get("title"))]
    words = [week_themes.tokens(n.get("title")) for n in pool]
    told = [week_themes.tokens(n.get("title")) for n in shown or []]
    common = collections.Counter(w for group in words + told for w in group)

    def alike(mine: set, others: list) -> int:
        return sum(sum(common[w] <= 25 for w in mine & theirs) >= 4 for theirs in others)   # 到處都有的字詞(輝達、晶片)不算
    ranked = sorted(((score(n, alike(w, words)) - (3 if alike(w, told) else 0), i) for i, (n, w) in enumerate(zip(pool, words))),
                    key=lambda r: (-r[0], r[1]))
    seen, kept = collections.Counter(), []
    for points, i in ranked:
        title = str(pool[i].get("title") or "")
        keys = [(k, cap) for k, (cap, rule) in enumerate(_CAPS) if rule.search(title)]
        if points > 0 and all(seen[k] < cap for k, cap in keys):
            seen.update(k for k, _ in keys)
            kept.append(pool[i])
    return news_slots.spread(kept, limit, PER_EVENT, refill=False)
