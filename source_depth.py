"""新聞素材的深度:內文摘錄、「僅標題」標示(2026-12-22 使用者定案)。

有內文的新聞,不論排在哪一段都把摘錄給模型(先前只有重大與高權重兩段有,重點公司、類股、
世界大事三段抓到內文也只列標題)。抓不到內文的標「僅標題」:提示詞規定不得當三大重點,
模型仍然用了就在那一條後面標明,不刪(信件區塊不裁)。純函式,不做網路呼叫。
"""
from __future__ import annotations

import re

import gnews_resolve

BADGE = "〔僅標題〕"
NOTE = "（僅見標題，內文未取得）"
TOP = "七、"
EXCERPT = 450
_ID = re.compile(r"\[(N\d{1,4})\]")
_SHOWN: set[int] = set()

RULES = ("- 標「" + BADGE + "」的新聞抓不到內文:**不得**寫進「七、昨夜三大重點」,除非同一事件另有一則有內文的新聞可引用;"
         "其他段落引用時只轉述標題寫明的事,不推論標題沒交代的時間、對象與條件。\n"
         "- [內文摘錄] 與標題說法不同時以內文為準。長期目標、財測、上限或下限要寫清楚是哪一種、適用期間,"
         "**不得**寫成這一季的實績或新的利多;與官方累計毛利率不同時尤其要分清楚。\n")


def reset() -> None:
    _SHOWN.clear()


def _plain(text) -> str:
    return re.sub(r"[\W_]+", "", re.sub(r"<[^>]+>", "", str(text or ""))).lower()


def title_only(item) -> bool:
    """Google 新聞轉址、沒有內文、摘要也只是把標題重複一次。"""
    if not isinstance(item, dict) or item.get("fulltext") or not gnews_resolve.article_id(item):
        return False
    title, body = _plain(item.get("title")), _plain(item.get("summary") or item.get("excerpt"))
    return len(body) < len(title) + 20


def badge(item) -> str:
    return BADGE if title_only(item) else ""


def shown(item) -> bool:
    """記下這則的內文已經整段給過模型(同一份提示詞不重複給)。恆回 True。"""
    _SHOWN.add(id(item))
    return True


def excerpt(item, clean, limit: int = EXCERPT) -> str:
    """接在標題行後面的內文摘錄;沒有內文、或同一份提示詞已經給過就回空字串。"""
    if not isinstance(item, dict) or not item.get("fulltext") or id(item) in _SHOWN:
        return ""
    shown(item)
    return "\n  [內文摘錄]：" + " ".join(clean(item["fulltext"]).split())[:limit]


def label_top(text: str, lookup, blocks, manifest=None) -> str:
    """三大重點裡引用的新聞全部只有標題 → 該條後面標明。要在編號換成連結之前做。"""
    marked = 0
    out = []
    for section in re.split(r"(?m)^(?=#{2,3} )", str(text or "")):
        head, nl, body = section.partition("\n")
        if not head.lstrip("# ").startswith(TOP):
            out.append(section)
            continue
        parts = blocks(body)
        for i, block in enumerate(parts):
            cited = [lookup(x) for x in _ID.findall(block)]
            if cited and all(title_only(n) for n in cited) and NOTE not in block:
                body_text = block.rstrip()
                parts[i] = body_text + NOTE + block[len(body_text):]
                marked += 1
        out.append(head + nl + "".join(parts))
    if isinstance(manifest, dict):
        manifest.setdefault("llm", {})["top_title_only"] = marked
    return "".join(out)
