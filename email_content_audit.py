"""直接檢查最後寄出的 HTML 內容是否齊全,不只看模型或 Markdown 階段的計數。"""
from html import unescape
import re
import sys

import email_inline
import email_mobile
import email_size

from reader_editorial import OUTLOOK_HEADING
#: 七之二:2026-10-27 起總經卡渲染在這段,遺失偵測要涵蓋(外審 PR #29)。
SECTIONS = ("七之二、世界大事速覽", "八、科技板塊脈動", "九、其他類股資訊", "十、台灣本地動態", OUTLOOK_HEADING)


def _estimated_email_kb(html: str) -> float:
    """估算 Gmail 是否會剪信用的大小(KB)。
    Gmail ~102KB 截斷量的是「解碼後的 HTML 內容」本身(Email on Acid 6000+ 封實測、
    Litmus、Mailchimp 一致),而非 base64 編碼後大小——base64 信反而更晚才剪(~110KB)。
    故直接量解碼後 UTF-8 大小即可,不可再 ×1.37(那會在離真正危險還有 ~30KB 餘裕時就誤判超標,
    把使用者要看的內容過早砍掉)。"""
    return len(html.encode("utf-8")) / 1024.0


def _sections(text: str, html: bool) -> dict[str, str]:
    if html:
        text = re.sub(r"<(style|script)\b[^>]*>.*?</\1>", "", text,
                      flags=re.I | re.S)
        text = re.sub(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]>",
                      lambda m: "\n## " + re.sub(r"<[^>]+>", "", m[1]) + "\n",
                      text, flags=re.I | re.S)
        text = re.sub(r'</(?:p|li|div)>', '\n', text, flags=re.I)
        text = unescape(re.sub(r"<[^>]+>", "", text))
    chunks = re.split(r"(?m)^#{1,6}\s+([^\n]+)\n?", text)
    return {chunks[i].strip(): chunks[i + 1] for i in range(1, len(chunks) - 1, 2)}


def audit(analysis: str, html: str) -> dict:
    """Only counts and fixed section labels leave this function; no news text.

    Chain markers are deterministic renderer output. Legacy prose need not
    contain them; absence in the input is never presented as a measured pass
    for individual cards. Heading checks still apply to either path.
    """
    before, after = _sections(analysis, False), _sections(html, True)
    expected = [s for s in SECTIONS if s in before]
    counts = {}
    for section in expected[:]:
        counts[section] = {
            "expected": _card_count(before[section], html=False),
            "html": _card_count(after.get(section, ""), html=True)}
    return {"expected_sections": expected,
            "missing_sections": [s for s in expected if s not in after],
            "chain_counts": counts,
            "lost_cards": sum(max(0, c["expected"] - c["html"]) for c in counts.values())}


def _card_count(text: str, *, html: bool) -> int:
    """Specialized cards: the Markdown label vs the invisible HTML mark (2026-10-19).

    Readers no longer see causal arrows or the label, so the audit counts the
    deterministic card marker instead; legacy prose has neither and counts zero.
    """
    from legacy_layout import CARD_LABEL, CARD_MARK
    return text.count(CARD_MARK) if html else text.count(CARD_LABEL)


def build(analysis: str, html: str, manifest: dict, first_pass) -> str:
    """樣式全部寫在行內,不留樣式表(2026-12-28:Gmail 有幾種情況會拿掉整個 `<style>`);整理不了才用舊的壓縮做法。"""
    from email_markup import compact
    if "data-brief" in html:
        try:
            return _finish(analysis, email_inline.apply(compact(html)), manifest, {"styles": "inline"})
        except Exception as exc:  # noqa: BLE001 - 少了行內樣式仍要寄得出去
            print(f"::warning::inline_styles_failed:{type(exc).__name__}", file=sys.stderr)
    return finalize(analysis, first_pass(html), manifest)


def finalize(analysis: str, html: str, manifest: dict) -> str:
    """Caller-owned degradation: an optional transformation must not lose mail."""
    record = {}
    from email_markup import compact
    original_bytes = len(html.encode("utf-8"))
    html = compact(html)
    record["markup_bytes_saved"] = original_bytes - len(html.encode("utf-8"))
    mobile_ready = True
    try:
        html = email_mobile.enhance(html)
        record["mobile"] = "enhanced" if 'id="morning-mobile"' in html else "inline_fallback"
    except Exception as exc:  # noqa: BLE001 - retain original HTML and visible warning
        mobile_ready = False
        record["mobile_error"] = type(exc).__name__
        print("::warning::Mobile email enhancement failed; original HTML retained", file=sys.stderr)
    if mobile_ready:
        try:
            from email_style_dictionary import compact as compact_styles
            before_styles = len(html.encode("utf-8"))
            html = compact_styles(html)
            record["style_bytes_saved"] = before_styles - len(html.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - optional pass must not block delivery
            record["style_error"] = type(exc).__name__
            print("::warning::Final email style compaction failed; original HTML retained",
                  file=sys.stderr)
        try:
            from email_syntax_compact import compact as compact_syntax
            before_syntax = len(html.encode("utf-8"))
            html = compact_syntax(html)
            record["syntax_bytes_saved"] = before_syntax - len(html.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - optional pass must not block delivery
            record["syntax_error"] = type(exc).__name__
            print("::warning::Final email syntax compaction failed; original HTML retained",
                  file=sys.stderr)
    return _finish(analysis, html, manifest, record)


def _finish(analysis: str, html: str, manifest: dict, record: dict) -> str:
    """寄出前核對段落齊全,並記下大小。"""
    try:
        record.update(audit(analysis, html))
        if record["missing_sections"] or record["lost_cards"]:
            print("::warning::Final email HTML lost analysis sections/cards", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - diagnostics never prevent delivery
        record["audit_error"] = type(exc).__name__
        print("::warning::Final email content audit unavailable", file=sys.stderr)
    record["stored_bytes"] = len(html.encode("utf-8"))       # 存檔與跨日回顧用的那份
    manifest.setdefault("llm", {})["email_html"] = record
    measure(manifest, html)
    return html


def measure(manifest: dict, html: str) -> None:
    """記下套完手機版型、真正寄出的那份有多大(剪信看這個)。圖的資料交出去之後要再量一次。"""
    record = manifest.setdefault("llm", {}).setdefault("email_html", {})
    record["html_bytes"] = email_size.sent_bytes(html)
    record["gmail_safety_margin_bytes"] = 95 * 1024 - record["html_bytes"]
    record["gmail_clipping_headroom_bytes"] = 102 * 1024 - record["html_bytes"]
    record["gmail_clipping_possible"] = record["html_bytes"] > 102 * 1024
