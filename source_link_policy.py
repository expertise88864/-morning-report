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
    urls.update(str(row[key]) for row in rows + cited_items() for key in ("link", "url", "resolved_url") if row.get(key))
    return urls


def cited_items() -> list[dict]:
    """今天給過編號的素材:引用的編號只會換成這些素材自己的網址,所以一定是程式抓到的。"""
    import legacy_evidence
    return [row for row in legacy_evidence._REGISTRY.values() if isinstance(row, dict)]
