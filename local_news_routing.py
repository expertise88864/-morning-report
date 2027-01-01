"""在分類名額與全域去重之前,先把在地新聞分到正確主題。"""
import re

from news_display_quality import relevant
from weekend_quality import award_key


def strip_category(title: str) -> str:
    """`…發表- 社會新聞` → `…發表`(媒體名去掉後還留著的分類尾綴,2026-10-26 重複)。"""
    return re.sub(r"\s*-\s*\S{1,8}新聞\s*$", "", str(title or ""))


def one_source(title: str) -> str:
    """`標題:媒體名 - 媒體名` 的媒體名只留一次(2027-01-01「…應變機制:ShareLife 台灣旅行趣 - ShareLife 台灣旅行趣」)。"""
    return re.sub(r"\s*[:：|｜_\-–—]\s*(\S[^|｜]{1,30}?)\s*(?= - \1\s*$)", "", str(title or ""))


def core(title: str) -> str:
    """拿掉「- 日報 - 工商時報」這類尾綴,只留標題本身。"""
    return re.sub(r"\s+", "", re.split(r"\s*[-|｜]\s+|\s+[-|｜]\s*", str(title or ""))[0])


def region_relevant(title: str, tokens: tuple[str, ...]) -> bool:
    probe = re.sub(r"中科院|最大里|十大里", "", title)
    return any(token in probe for token in tokens)


def destination(label: str, title: str) -> str:
    """Narrow positive topic signals; keep specialist hospital/school coverage."""
    if label not in {"彰化重點追蹤", "建設", "房市", "建商動態", "產業/科技", "選情"}:
        return label
    if re.search(r"競總|造勢|後援會|民調|選情|選戰|競選|選舉|選前之夜|車掃|掃街|催票|拜票|謝票|勝選|敗選|(?<!公)開票(?!價)|得票率|披[綠藍白]袍|參選", title):
        return "選情"
    if label in {"建設", "產業/科技"} and re.search(r"推案|預售屋|房價|房市|住宅|建案", title):
        if not re.search(r"晶圓廠|半導體廠|廠房|產線", title):
            return "房市"
    return label


def select(candidates: list, queries: list, per_label: int, *, is_dup, seen_entry) -> dict:
    """Keep configured display order/caps; do not let a full bucket claim duplicates."""
    limits = {row[0]: row[2] if len(row) > 2 else per_label for row in queries}
    buckets: dict = {label: [] for label in limits}
    for label, item in candidates:
        full = one_source(item.get("raw") or item["title"])
        title = item["title"] = full if len(full) < len(item["title"]) else item["title"]   # full:截斷前的標題,分類與過濾都看它(PR #71)
        target = destination(label, full)
        if target not in buckets or not relevant(target, title) or not relevant(target, full):
            continue
        buckets[target].append({k: v for k, v in item.items() if k != "raw"})
    out, seen, awards, cores = {}, [], set(), set()
    for label, items in buckets.items():
        kept = []
        for item in items:
            if len(kept) >= limits[label]:
                break
            award = award_key(item["title"]) or ("代表字" if "代表字" in item["title"] else None)      # 12-31:同一個房市代表字兩家各寫一次
            own = core(item["title"])       # 同一篇掛在兩個版面(12-30「台中六建商新案單價站上8字頭」)
            if (len(own) >= 8 and own in cores) or is_dup(item["title"], seen) or (award is not None and award in awards):
                continue
            cores.add(own)
            kept.append(item)
            if award is not None:
                awards.add(award)
            seen.append(seen_entry(item["title"]))
        if kept:
            out[label] = kept
    return out
