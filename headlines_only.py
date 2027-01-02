"""AI 寫不出分析的那一天,信裡改放什麼(2027-01-02:DeepSeek 餘額用完)。

原本放的是一段英文錯誤碼加前 20 則新聞,剛好都是 CNBC 的英文標題、不能點。現在先用一句話說明少了什麼、
怎麼恢復,再依主題列出新聞標題:中文優先,點標題看原文。純函式,不連網、不呼叫模型。
"""
from __future__ import annotations

import re

import news_rules
import news_slots
import source_registry
import tech_desk
import week_themes
import world_desk
from news_normalize import world_cat_of

TITLE = "今天沒有分析文字"
#: 放在信最前面的那一句;不存成「上次的標題」(那天沒有論點)
LEAD = "今天沒有分析文字，數字照常"
_LIST = "新聞標題："
TOP_UP = "https://platform.deepseek.com/top_up"
LIMIT, FEW = 8, 12
_ZH = re.compile(r"[\u4e00-\u9fff]")
_FORUM = re.compile(r"同學會|爆料")        # 論壇貼文不是新聞

#: 失敗原因 → (為什麼, 怎麼恢復, 要不要重跑)。餘額與金鑰重跑都沒有用,不能寫成「稍後再試」(2026-08-26 生產)。
_WHY = {
    "payment": ("寫分析的 DeepSeek 帳戶餘額不足",
                f"到 DeepSeek 儲值：{TOP_UP}", "儲值前重跑不會好；儲值後下一封會自動恢復，想補今天這封再手動重跑。"),
    "auth": ("寫分析的 DeepSeek 不接受目前的金鑰",
             "檢查 GitHub Secrets 的 DEEPSEEK_API_KEY 是否過期或被撤銷", "換好金鑰之前重跑不會好。"),
}
_OTHER = ("寫分析的 AI 服務今天沒有成功回應", "多半是暫時性故障，下一封晨報會自動再試", "急著要看，可以晚一點手動重跑。")


def _publisher(item: dict) -> str:
    name = str(item.get("source_name") or "") or source_registry.title_publisher(item)
    source = str(item.get("source") or "")
    return name or ("" if source.lower().startswith("google:") or source.startswith("世界-") or source in ("中文報導", "環境") else source)


def _shown(item: dict) -> dict:
    """英文事件有對應的中文報導就用中文那一則。"""
    other = item.get("zh")
    return other if isinstance(other, dict) and other.get("title") else item


def _line(item: dict, clean) -> str:
    title = re.sub(r"[\[\]]", "", clean(source_registry.bare_title(item), 160)).strip()
    title = re.sub(r"^標題\s*[:：]\s*", "", title)
    url = str(item.get("resolved_url") or item.get("link") or item.get("url") or "")
    name = re.sub(r"[\[\]()（）]", "", clean(_publisher(item), 24)).strip()
    if name and title.endswith(name):        # Google 新聞的標題尾巴已經帶媒體名,下面另外寫一次就好
        title = re.sub(r"\s*[-–—|]\s*$", "", title[:-len(name)]) or title
    return f"- {f'[{title}]({url})' if re.match(r'https?://[^ ()<>]+$', url) else title}" + (f"　{name}" if name else "")


def _same(mine: set, other: set) -> bool:
    shared = len(mine & other)
    return mine == other or shared >= 4 and shared * 2 >= min(len(mine), len(other))


def groups(news: list, extra: dict | None) -> list:
    """`[(主題, [新聞])]`;同一件事只列一次,中文夠多就不列英文。"""
    news, extra = [n for n in news or [] if isinstance(n, dict) and n.get("title")], extra if isinstance(extra, dict) else {}
    home = [n for n in news if not world_cat_of(n) and not _FORUM.search(str(n["title"])) and not news_rules._is_low_value_tech_headline(n)]
    grade = {"critical": 0, "high": 1}
    weighty = sorted((n for n in home if n.get("importance") in grade), key=lambda n: grade[n["importance"]])
    company = [n for n in weighty if n.get("company_label") or n.get("category") == "company_catalyst"]
    world = world_desk.pick([*(extra.get("world") or []), *(n for n in news if world_cat_of(n))], world_cat_of)
    told: list = []
    out = []

    def add(name: str, items: list, limit: int = LIMIT) -> None:
        rows = [_shown(n) for n in items]
        chinese = [n for n in rows if _ZH.search(str(n.get("title")))]
        kept = []
        for n in chinese if len(chinese) >= limit // 2 else chinese + [n for n in rows if n not in chinese]:
            words = week_themes.tokens(source_registry.bare_title(n))
            if len(kept) < limit and not any(_same(words, t) for t in told):
                kept.append(n)
                told.append(words)
        if kept:
            out.append((name, kept))

    add("世界", world)
    add("經濟與市場", news_slots.spread([n for n in weighty if n not in company], 40, 1, refill=False))
    add("科技", tech_desk.pick(extra.get("tech") or [], home, [], 24))
    add("公司", news_slots.spread(company, 40, 1, refill=False))
    add("環境", extra.get("env") or [], 5)
    if len(told) < FEW:                       # 分類或補充素材沒跑成的日子,直接照原本順序列
        add("其他", news, 20)
    return out


def text(news: list, reason: str | None, extra: dict | None, clean) -> str:
    """整段 Markdown。`reason`:`llm_telemetry.refusal_reason` 的結果;`clean`:外部字串的消毒。"""
    why, todo, rerun = _WHY.get(reason or "", _OTHER)
    parts = [f"## {TITLE}\n\n{why}。\n\n少了深度解讀、今天的判斷與逐則說明；開盤預估、市場數字、行事曆、體育與在地照常。\n\n**怎麼恢復**　{todo}\n\n{rerun}"]
    try:
        listed = groups(news, extra)
    except Exception as exc:  # noqa: BLE001 - 晨報不可斷:分不了類就照原本順序列
        print(f"::warning::headlines_only_failed:{type(exc).__name__}", flush=True)
        listed = [("其他", [n for n in news or [] if isinstance(n, dict) and n.get("title")][:20])]
    parts += [f"## {_LIST}{name}\n\n" + "\n".join(_line(n, clean) for n in rows) for name, rows in listed if rows]
    return "\n\n".join(parts) + "\n"


def is_it(analysis: str) -> bool:
    return f"## {TITLE}" in str(analysis or "")


def links(analysis: str) -> list:
    """`text` 列出的網址,給 `source_link_policy` 當可信來源;只在確定是備援文字時呼叫。"""
    return re.findall(r"(?m)^- \[[^\[\]\n]+\]\((https?://[^ ()<>\n]+)\)", str(analysis or ""))


def without(raw: str) -> str:
    """存檔信拿掉標題清單:只列過標題不算寫過,隔天要能好好寫(不然整批連結會被當成昨天寫過而略過)。"""
    return re.sub(rf"<h2\b[^>]*>\s*{_LIST}.*?(?=<h2\b|\Z)", "", raw, flags=re.S)
