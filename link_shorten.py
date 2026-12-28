"""寄信前把還留著的 Google 新聞轉址換成原文網址(2026-12-28)。

轉址一條平均 340 位元組,原文約 80;體育、在地與部分類股新聞不在全文抓取的名單上,一封信多出約 7KB,會逼近 Gmail 剪信的大小。
讀者點下去也少轉一次。還原不了的照用轉址,不影響寄信。
"""
from __future__ import annotations

import re

_GOOGLE = re.compile(r"https://news\.google\.com/(?:rss/)?articles/[A-Za-z0-9_\-]{20,}[^\s\"'<>)\]]*")
LIMIT = 45


def _listed(quotes: dict) -> list:
    """體育與在地新聞清單裡的連結(在 `quotes`,不在分析文字)。"""
    groups = [(quotes.get("SPORTS") or {}).get("news"), quotes.get("LOCAL_NEWS")]
    return [str(item.get("link") or "") for group in groups if isinstance(group, dict)
            for items in group.values() if isinstance(items, list) for item in items if isinstance(item, dict)]


def find(quotes: dict, analysis: str, news: list, resolve) -> dict:
    """{轉址: 原文網址}。已經還原過的直接用;`resolve(清單)` 就地補上 `resolved_url`。"""
    known = {str(n.get("link")): str(n["resolved_url"]) for n in news or [] if isinstance(n, dict) and n.get("resolved_url")}
    wanted = [u for u in dict.fromkeys(_GOOGLE.findall(str(analysis or "")) + _listed(quotes)) if _GOOGLE.fullmatch(u)]
    missing = [{"link": u} for u in wanted if u not in known]
    if missing:
        resolve(missing[:LIMIT])
    known.update({n["link"]: str(n["resolved_url"]) for n in missing if n.get("resolved_url")})
    return {u: v for u, v in known.items() if _GOOGLE.fullmatch(u) and re.fullmatch(r"https?://[^\s\"'<>]+", v) and "news.google.com" not in v}


def apply(html: str, links: dict | None) -> str:
    """整封信的轉址換成原文;標題與媒體名稱不變。"""
    if not links:
        return html
    return _GOOGLE.sub(lambda m: links[u].replace("&", "&amp;") if (u := m[0].replace("&amp;", "&")) in links else m[0], html)
