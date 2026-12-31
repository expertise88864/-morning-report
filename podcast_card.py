"""每日信的 Podcast 卡:一句結論加三點(2026-12-25 使用者選定的閱讀樣張)。

結論與三點由摘要模型在整理逐字稿時一起寫(`headline`、`brief`);舊紀錄沒有這兩欄時,
用集名與前三點代替。星期日的長版仍由 render_utils 的原卡片負責。
"""
from __future__ import annotations

import html as htmllib
import re

from brief_theme import LINE, SUB

POINTS = 3
_SIDES = (("bullish", "看多"), ("bearish", "看空"))
_WHO = (("host", "主持人"), ("guest", "來賓"))


def _names(digest: dict, side: str, who: str = "host") -> str:
    from podcast_stance import direction
    return "、".join(dict.fromkeys(
        f"{t.get('name')}（{code}）" if (code := str(t.get("code") or "").strip()) and code not in str(t.get("name")) else str(t.get("name") or "")
        for t in digest.get("tickers") or [] if isinstance(t, dict) and t.get("name") and direction(t) == side
        and (t.get("speaker") or "host") == who))             # 2026-12-31 以前的紀錄沒有說話者


def _base_year(headline: str, points: list) -> str:
    """標題寫「今年 35 倍」,重點寫的是「2024 年的 35 倍」:以寫出年份的那一句為準(12-30 實信)。"""
    def fix(m: re.Match) -> str:
        years = {y for p in points for y in re.findall(rf"(20\d\d)\s?年的?\s?{re.escape(m[1])}\s?倍", str(p))}
        return f"{years.pop()} 年的 {m[1]} 倍" if len(years) == 1 else m[0]
    return re.sub(r"(?:今年|去年|目前)的?\s?(\d+(?:\.\d+)?)\s?倍", fix, headline)


def render(episode: dict, age: str, max_points: int = POINTS) -> str:
    """`age` 是呼叫端排好的發布日期(已跳脫)。"""
    import brief_blocks
    digest = episode.get("digest") or {}
    show, name = str(episode.get("show") or ""), str(episode.get("title") or "")
    headline = _base_year(str(digest.get("headline") or "").strip(), digest.get("summary_points") or [])
    small = htmllib.escape(show + (f"　{name}" if headline else "")) + age
    points = "".join(f"<li style='margin:0 0 8px;'>{brief_blocks.point(str(p))}</li>"
                     for p in (digest.get("summary_points") or [])[:min(max_points, POINTS)])
    sides = "　".join(f"<b>{name}{label}</b> {htmllib.escape(found)}" for who, name in _WHO for side, label in _SIDES
                    if (found := _names(digest, side, who)))
    return (f"<div style='margin:0 0 22px;padding:0 0 18px;border-bottom:1px solid {LINE};'>"
            f"<div style='font-size:13px;line-height:1.5;color:{SUB};'>{small}</div>"
            f"<div style='font-size:17px;font-weight:700;line-height:1.5;margin:2px 0 8px;'>{htmllib.escape(headline or name)}</div>"
            f"<ul style='margin:0;padding-left:20px;font-size:16px;line-height:1.7;'>{points}</ul>"
            + (f"<div style='font-size:15px;line-height:1.6;margin-top:8px;'>{sides}</div>" if sides else "") + "</div>")
