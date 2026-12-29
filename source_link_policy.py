"""只有系統實際收集到的來源網址才能變成信中的連結。"""
from __future__ import annotations


def collected_urls(quotes: dict) -> set[str]:
    """Read source-owned fields, never generated analysis or arbitrary prose."""
    urls = set()
    for key, fields in (
        ("NEWS_LINK_INDEX", ("u",)),
        ("NEWS_MEMORY", ("url",)),
        ("NEWS_RESEARCH_BACKGROUND", ("url",)),
        ("NEWS_RESEARCH_SOURCES", ("url", "link")),
        ("TW_MOPS", ("url", "link")),
    ):
        rows = quotes.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict):
                urls.update(row[field] for field in fields
                            if isinstance(row.get(field), str) and row[field])
    # 12-29 實信:世界大事 7 則的來源全部不能點,因為 12/27 加的補充素材沒有列在上面那幾份清單裡
    extra = quotes.get("EXTRA_NEWS")
    rows = [row for part in (extra.values() if isinstance(extra, dict) else ()) if isinstance(part, list) for row in part if isinstance(row, dict)]
    rows += [row["zh"] for row in rows if isinstance(row.get("zh"), dict)]
    urls.update(row[key] for row in rows for key in ("link", "url", "resolved_url") if isinstance(row.get(key), str) and row[key])
    cited = quotes.get("CITED_URLS")
    urls.update(u for u in (cited if isinstance(cited, list) else ()) if isinstance(u, str) and u)
    return urls


def note_cited(quotes, text: str, registry: dict) -> None:
    """引用編號只會換成當天素材自己的網址;把信裡用到的記下來,排版時才認得(AI 模型目錄這類不在新聞清單裡的)。"""
    if isinstance(quotes, dict):
        found = {str(row.get("link") or row.get("url") or "") for row in registry.values() if isinstance(row, dict)}
        quotes["CITED_URLS"] = sorted(u for u in found if u and f"]({u})" in text)
