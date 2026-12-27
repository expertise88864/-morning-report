"""給撰稿看的補充素材:國際、前沿科技、環境與疫情(2026-12-27 使用者同意加這些免費來源)。

不併進 `news`:重要性分級、事件抽取、計分與預測都看不到這些,只在提示詞多幾段、也能被引用。
每個來源各自失敗、各自略過;整段沒抓到,信的其他部分照舊。
"""
from __future__ import annotations

import datetime as dt
import html
import re
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import net_retry
import news_slots
import tech_desk
import world_desk

#: 台灣的環境新聞沒有固定來源,從 Google 新聞查;企業公關稿與投資新聞不要。
ENV_QUERY = "環境部 OR 空氣品質 OR 碳費 OR 氣候變遷 OR 聖嬰 OR 減碳"
CDC_URL = "https://www.cdc.gov.tw/RSS/RssXml/Hh094B49-DRwe2RR4eFfrQ?type=1"
_ENV = re.compile(r"環境部|空污|空氣品質|PM2\.?5|碳費|碳稅|碳權|減碳|碳排|氣候|聖嬰(?!像)|暖化|極端天氣|熱浪|乾旱|水庫|缺水|廢水|污染|生態|保育|淨零|COP\d\d|"
                  r"climate|El Ni|emission|pollution|heatwave|drought|biodivers", re.I)
_ENV_NOISE = re.compile(r"聯名|暖暖包|怎麼丟|還是回收|正確處理方式|生態系(?!統)|媒合會|踩線|永續獎|ESG獎|論壇|研討會|講座|志工|淨灘|概念股|漲停|ETF|基金|目標價|空氣品質指標.{0,6}(?:預報|即時)|IQAir|塑膠股|得獎|獲獎|招募|贊助|揭牌", re.I)
#: 疾管署新聞稿多是宣導;首例、本地縣市與公費資格改變才算新聞。
_CDC_NEWS = re.compile(r"首例|首度|首起|死亡|群聚|擴大|新增.{0,8}(?:例|對象)|公費.{0,10}(?:開打|開放|對象|資格)|境外移入|風險區|旅遊疫情")
_CDC_AREA = re.compile(r"台中|臺中|彰化|南投|雲林")
_CDC_NOISE = re.compile(r"買一送一|活動|闖關|抽獎|響應|海報|徵件|記者會邀請")
BODY = {"world": 12, "tech": 8, "env": 4}      # 每一段先替前幾則還原網址、抓內文


def _item(source: str, entry, when: dt.datetime) -> dict:
    origin = entry.get("source") or {}
    summary = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(entry.get("summary") or ""))).split())
    google = "news.google." in str(entry.get("link") or "")      # 其他來源的 source 欄放的是照片出處(法廣「REUTERS - 攝影者」)
    if google:
        summary = ""      # Google 的摘要只是同一件事的其他標題,不是內容
    return {"source": source, "title": " ".join(html.unescape(str(entry.get("title") or "")).split())[:240], "summary": summary[:600],
            "link": str(entry.get("link") or ""), "published": when.isoformat(), "published_dt": when.isoformat(),
            "source_name": str(origin.get("title") or "") if google and hasattr(origin, "get") else "", "date_missing": False, "extra": True}


def _head(content: bytes, items: int = 80) -> bytes:
    """只留前面幾十則:有的官方 RSS 一次給一千多則,全部解析要好幾秒。"""
    parts = content.split(b"</item>")
    return content if len(parts) <= items + 1 else b"</item>".join(parts[:items]) + b"</item></channel></rss>"


def _rows(tools, source: str, content: bytes, hours: int = 30) -> list:
    entries = tools.parse(_head(content)).entries
    now = dt.datetime.now(dt.timezone.utc)
    return [_item(source, e, tools.published(e)) for e in world_desk.recent(entries, tools.published, now, hours) if e.get("title")]


def _feed(tools, source: str, url: str, fetch=None) -> list:
    try:
        return _rows(tools, source, (fetch or tools.get)(url))
    except Exception as exc:   # noqa: BLE001 - 少一個來源,不中斷晨報
        print(f"[extra] {source} 抓取失敗: {type(exc).__name__}", flush=True)
        return []


def environment(items: list) -> list:
    """環境與氣候的新聞,最多 12 則、同一件事最多兩則、聖嬰最多三則。"""
    rows = [n for n in items if _ENV.search(n["title"]) and not _ENV_NOISE.search(n["title"])]
    nino = [id(n) for n in rows if "聖嬰" in n["title"]][3:]
    return news_slots.spread([n for n in rows if id(n) not in nino], 12, 2, refill=False)


def outbreaks(items: list) -> list:
    """疾管署新聞稿裡值得登的:本地四縣市、首例、死亡或公費資格改變。"""
    return [n for n in items if not _CDC_NOISE.search(n["title"])
            and (_CDC_NEWS.search(n["title"]) or _CDC_AREA.search(f"{n['title']} {n['summary'][:200]}"))]


def run(main, quotes: dict) -> None:
    """抓補充素材放進 `quotes`;`main` 是主程式模組(這裡不匯入它)。任何錯誤都只是少這幾段。"""
    # 自己送請求,不走 `_http_get`:它的同站熔斷會讓後面公司與類股的 Google 新聞一起停(外審 PR #129)
    def once(url: str, seconds: float = 12) -> bytes:
        response = main.requests.get(url, timeout=seconds, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        return response.content
    try:
        floor = main._core_tail_seconds() + 120
        got = collect(SimpleNamespace(
            get=lambda url: net_retry.retry_timeout(lambda seconds: once(url, seconds), (12, 12)), once=once, relaxed=main._http_get_relaxed_strict, parse=main.feedparser.parse, published=main._entry_published_dt, query=main._gnews_rss,
            resolve=lambda items: main._legacy_actor_guard.resolve(items, main._run_seconds_left, floor, 24),
            body=lambda n: main._fetch_one_fulltext(n, 8, 2000), seconds_left=main._run_seconds_left, floor=floor))
        quotes["EXTRA_NEWS"] = got
        if got["cdc"]:       # 疾管署的本地疫情與首例,放進在地快訊
            local = quotes["LOCAL_NEWS"] = dict(quotes.get("LOCAL_NEWS") or {})
            local["疫情"] = [{"title": n["title"], "link": n["link"]} for n in got["cdc"]] + (local.get("疫情") or [])[:1]
    except Exception as exc:   # noqa: BLE001 - 晨報不可斷
        print(f"::warning::extra_news_failed:{type(exc).__name__}", flush=True)


def collect(tools: SimpleNamespace) -> dict:
    """`{"world", "tech", "env", "cdc"}`,各自排好、挑好。"""
    jobs = [("world", s, u) for s, u in world_desk.FEEDS.items()] + [("tech", s, u) for s, u in tech_desk.FEEDS.items()] + [
        ("env", "環境", tools.query(ENV_QUERY)), ("cdc", "疾管署", CDC_URL)]
    out: dict = {"world": [], "tech": [], "env": [], "cdc": []}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for (kind, _, _), rows in zip(jobs, pool.map(lambda j: _feed(tools, j[1], j[2], fetch=tools.relaxed if j[0] == "cdc" else None), jobs)):
            out[kind] += rows
    for row in out["world"]:
        row["world_cat"] = row["source"].removeprefix("世界-")
    out["world"] = world_desk.pick(out["world"], lambda n: n["world_cat"])
    out["tech"] = tech_desk.pick(out["tech"], [], [], 24)
    out["env"], out["cdc"] = environment(out["env"]), outbreaks(out["cdc"])[:3]
    if tools.seconds_left() > tools.floor:
        world_desk.add_chinese(out["world"], lambda q: _rows(tools, "中文報導", tools.once(tools.query(q))), tools.seconds_left, tools.floor)
        _bodies(out, tools)
    print("[extra] " + "、".join(f"{k} {len(v)}" for k, v in out.items()), flush=True)
    return out


def _bodies(out: dict, tools) -> None:
    """只有標題寫不出內容:前幾則先還原 Google 轉址、抓內文。抓不到就維持只有標題。"""
    # 有中文報導的只抓中文那一則
    items = [n.get("zh") or n for kind, count in BODY.items() for n in out[kind][:count]]
    try:
        tools.resolve(items)
        with ThreadPoolExecutor(max_workers=6) as pool:
            got = sum(pool.map(lambda n: tools.seconds_left() > tools.floor and bool(tools.body(n)), items))
        print(f"[extra] 內文 {got}/{len(items)}", flush=True)
    except Exception as exc:   # noqa: BLE001 - 沒有內文就用標題
        print(f"[extra] 內文略過: {type(exc).__name__}", flush=True)


# ---------- 提示詞裡的段落 ----------

def blocks(extra: dict, news: list, shown: list, category, told, tag, clean, excerpt) -> str:
    """國際、科技、環境三段。編號(`tag`)、消毒(`clean`)、摘錄(`excerpt`)與已寫過的標記(`told`)由主程式給。"""
    def line(n: dict, label: str = "") -> str:
        summary = clean(n.get("summary"), 240) if n.get("extra") and not n.get("fulltext") and len(str(n.get("summary") or "")) > 60 else ""
        text = (f"- {tag(n)}[{str(n.get('published_dt') or n.get('published') or '')[:16]}]{label} {clean(n['title'])}{told(n) or (told(n['zh']) if n.get('zh') else '')}"
                + (f"（{summary}）" if summary else "") + excerpt(n, clean))
        zh = n.get("zh")
        return text + (f"\n  中文報導:{tag(zh)}{clean(zh['title'])}{excerpt(zh, clean)}" if zh else "")

    world = world_desk.pick([n for n in [*(extra.get("world") or []), *news] if category(n) and not n.get("date_missing")], category)
    tech = tech_desk.pick(extra.get("tech"), news, [*shown, *world])
    given = {id(n) for n in [*shown, *world, *tech]}
    env = environment([*(extra.get("env") or []), *(n for n in news if n.get("title") and not n.get("date_missing") and id(n) not in given)])
    out = ""
    for title, rows in (("昨日世界大事新聞(非市場導向;[類別] 標示,標題末為來源媒體)", [line(n, f"[{category(n)}]") for n in world]),
                        ("前沿科技(AI、資安、晶片管制與供應鏈;標題末為來源媒體)", [line(n) for n in tech]),
                        ("環境與氣候", [line(n) for n in env])):
        if rows:
            out += f"\n\n【{title}】\n" + "\n".join(rows)
    return out


AI_RULES = ("OpenRouter 的價格是目錄上**最低的轉售價**,不是原廠定價,引用時要寫「OpenRouter 最低價」。\n"
            "- Polymarket 那個盤只問「到期日誰在 Arena 文字榜排第一」(網友投票),和價格、整體能力無關:不可拿它證明低價模型有沒有威脅,"
            "也不可把盤沒動寫成市場不在意。單日變動 10 個百分點以上要寫出原因,素材裡查不到就寫「原因查不到」。\n"
            "- AI 模型競賽每天換角度(新能力、安全與治理、誰真的在用、價格與能力一起比),不要連續幾天只報價格;"
            "對台積電的影響有證據才寫,沒有就寫「目前看不出影響」。")
RULES = ("- 前沿科技 → 「八、科技板塊脈動」取材:模型發布、資安事故、管制與訴訟、產能與交易,和台股個股消息一起比重要性,不要只選有台股代號的。\n"
         "- 環境與氣候 → 每天從中挑 1～2 則真正重要的(政策生效、極端氣候、污染事故):國際的寫進「七之二」,台灣的寫進「十、台灣本地動態」。沒有夠重要的就不寫。\n"
         "- 世界大事裡英文標題的新聞,寫成中文時人名地名用台灣慣用譯名;下一行有「中文報導」而且確實是同一件事時,引用中文那一則。\n")
