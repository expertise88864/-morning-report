"""備援文字把買方與被收購方寫反時,依來源證據更正。

The old free-form report writer can head an investment article with the company
whose shares were bought.  Only an explicit linked source title and matching
sentence authorize a correction; otherwise the original prose is preserved.
"""

import re

import analysis_origin
import gnews_resolve
import legacy_evidence
import one_event
import source_depth
from gnews_resolve import page_html  # noqa: F401
from news_actor_roles import purchase_target_actor
from price_reaction_guard import neutralize
from source_depth import excerpt, shown  # noqa: F401

_LEGACY = (analysis_origin.LEGACY_PRIMARY, analysis_origin.LEGACY_AFTER_LUNA_FAILURE)


_LEAD = re.compile(r"^(?P<space>\s*)\*\*(?P<label>[^*\n：:]{2,100})\*\*(?P<colon>[：:])")
_LINK = re.compile(r"\[[^\]\n]*\]\((https?://[^\s)]+)\)")


def fresh_ids(news):
    """每次組提示詞:新聞編號與「內文給過了」的紀錄一起重來。"""
    source_depth.reset()
    return legacy_evidence.fresh_ids(news)


def tag(item) -> str:
    """新聞編號(2026-10-30 逐句證據核對),只有標題的再加「僅標題」(2026-12-22)。"""
    number = legacy_evidence.tag(item)
    return number + source_depth.badge(item) if number else ""


def resolve(items, seconds_left, floor: float, limit: int = gnews_resolve.LIMIT):
    """還原 Google 新聞的原文網址;回同一份清單。剩餘時間低於 `floor`(主分析與寄信要用的)就不做。"""
    import requests
    try:
        gnews_resolve.resolve(items, seconds_left, floor, requests.get, requests.post, limit)
    except Exception as exc:   # noqa: BLE001 - 還原不了就維持只有標題
        print(f"[gnews] 還原失敗: {type(exc).__name__}", flush=True)
    return items


def resolve_late(news, seconds_left, floor: float):
    """回傳分群抓完之後才併入的新聞(還沒有 `source_item_id`),重大與高權重的先還原連結。
    只看晚到的:從頭掃會把名額花在同一事件的重複報導上,候選股一篇都抓不到(外審 PR #95)。"""
    late = [n for n in news or [] if isinstance(n, dict) and not n.get("source_item_id")]
    resolve([n for n in late if n.get("importance") in ("critical", "high")], seconds_left, floor, 24)
    return late


def correct_investment_target_headings(text: str, news: list[dict], *,
                                       origin: str, manifest: dict) -> str:
    """Use the source's named buyer, never a guessed issuer or asset label."""
    if origin not in {analysis_origin.LEGACY_PRIMARY,
                      analysis_origin.LEGACY_AFTER_LUNA_FAILURE}:
        return text
    titles = {str(n.get("link") or n.get("url") or ""): str(n.get("title") or "")
              for n in news if isinstance(n, dict)}
    if not titles or not isinstance(text, str):
        return text
    parts = re.split(r"(\n\s*\n)", text)
    changed = 0
    for i, part in enumerate(parts):
        lead = _LEAD.match(part)
        if not lead:
            continue
        target = re.split(r"[（(]", lead.group("label"), maxsplit=1)[0].strip()
        if not target:
            continue
        body = part[lead.end():]
        for url in dict.fromkeys(_LINK.findall(body)):
            buyer, verb = purchase_target_actor(titles.get(url, ""), (target,))
            if not buyer or not re.search(re.escape(buyer) + r"[^。；\n]{0,55}" +
                                          r"(?:加碼|買進|購入|增持)", body[:110]):
                continue
            replacement = f"{lead.group('space')}**{buyer}{verb}{target}（非{target}營運新聞）**{lead.group('colon')}"
            parts[i] = replacement + body
            changed += 1
            break
    if changed:
        manifest.setdefault("llm", {})["investment_target_headings_corrected"] = changed
    return "".join(parts)


def correct_reader_claims(text: str, news: list[dict], *,
                          origin: str, manifest: dict, quotes=None) -> str:
    """Apply the narrow actor and price-causality safeguards before recap."""
    if origin == analysis_origin.EMERGENCY_FALLBACK:
        return text  # This path is a verbatim source-title list, not model prose.
    if origin in _LEGACY:
        import ahead
        import big_day
        import evidence_context
        import guidance
        import source_link_policy
        import report_tidy   # 要在核對前:孤立短句併回去才不會被算成沒有來源
        text = evidence_context.citations(text, legacy_evidence.known)   # 一個括號一個編號,後面才認得(12-25 實信)
        text = report_tidy.safe(text, quotes)
        text = guidance.verify(text, legacy_evidence._REGISTRY.get)
        text = ahead.verify(big_day.verify(text, legacy_evidence._REGISTRY.get), legacy_evidence._REGISTRY.get)   # 日期與法說數字要在引用的新聞裡找得到
        text = source_depth.label_top(text, legacy_evidence._REGISTRY.get, legacy_evidence._blocks, manifest)
        text = legacy_evidence.audit(text, quotes, manifest)   # 編號 → 原文連結;下面的守衛靠連結
        source_link_policy.note_cited(quotes, text, legacy_evidence._REGISTRY)
    corrected = correct_investment_target_headings(
        text, news, origin=origin, manifest=manifest)
    import figure_wording
    import prose_lint
    import report_polish   # 用語統一與段落順序(2026-11-04 使用者)
    import session_wording   # 週六、連假的「今日開盤」改成下一交易日(2026-11-07 實信)
    ordered = report_polish.order_sections(session_wording.rewrite(report_polish.normalize_terms(prose_lint.trim(figure_wording.apply(corrected, quotes))), quotes))
    return neutralize(one_event.apply(ordered, manifest) if origin in _LEGACY else ordered, manifest)
