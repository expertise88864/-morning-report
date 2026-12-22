"""信件的統一版面:一套顏色、一套字級、一種標題(2026-12-22 使用者選定的新版樣張)。

各區塊的渲染函式分散在好幾個模組,原本各用各的配色(22 種字色、19 種底色、11 種字級)。
這裡在組信的最後一步把行內樣式換成同一套色票與字級,不碰文字、連結與區塊順序。
任何失敗都回原文 —— 晨報不可斷。
"""
from __future__ import annotations

import colorsys
import re

INK, SUB, LINE, NAVY = "#16202e", "#5b6675", "#dfe4ea", "#12305a"
UP, DOWN, PALE = "#b4232a", "#1c7a4a", "#f5f7fa"   # 台股慣例:紅漲綠跌
PALETTE = frozenset({INK, SUB, LINE, NAVY, UP, DOWN, PALE, "#ffffff"})
H2 = (f"margin:32px 0 12px;padding:12px 0 0;border-top:2px solid {NAVY};color:{NAVY};"
      "font-size:19px;font-weight:700;line-height:1.4;")
H3 = f"margin:20px 0 8px;color:{INK};font-size:16px;font-weight:700;line-height:1.5;"
#: 圖表靠深淺分辨最新一格,換色會看不出來;帶這個屬性的元素不改。
KEEP = "data-chart"

_INK_SET = frozenset({"#0f172a", "#1f2937", "#334155", "#111827", "#000000", "#000"})
_SUB_SET = frozenset({"#475569", "#64748b", "#94a3b8", "#cbd5e1", "#6b7280", "#9ca3af"})
_HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_TAG = re.compile(r"<[A-Za-z][^<>]*>")
_STYLE = re.compile(r"""(\sstyle=)(["'])(.*?)\2""", re.S)
_SIZE = re.compile(r"(\d+(?:\.\d+)?)px")
_DROP = frozenset({"border-radius", "box-shadow", "text-transform", "letter-spacing"})


def _hls(value: str) -> tuple[float, float, float]:
    raw = value.lstrip("#")
    raw = "".join(c * 2 for c in raw) if len(raw) == 3 else raw
    hue, light, sat = colorsys.rgb_to_hls(*(int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return hue * 360, light, sat


def _text(value: str) -> str:
    low = value.lower()
    if low in PALETTE:
        return low
    if low in _INK_SET:
        return INK
    if low in _SUB_SET:
        return SUB
    hue, light, sat = _hls(low)
    if light > 0.9:
        return "#ffffff"          # 深色底上的白字
    if sat < 0.2:
        return SUB if light > 0.3 else INK
    if hue < 19 or hue > 340:
        return UP
    if 85 <= hue <= 175:
        return DOWN
    return NAVY if 175 < hue <= 320 else SUB   # 琥珀色的提醒字改成次要灰


def _ground(value: str) -> str:
    low = value.lower()
    if low in PALETTE:
        return low
    _, light, _ = _hls(low)
    if light > 0.995:
        return "#ffffff"
    return PALE if light > 0.75 else NAVY


def _size(match: re.Match) -> str:
    size = float(match[1])
    if size < 10:
        return match[0]           # 收件匣預覽字刻意縮到看不見
    for limit, target in ((12.5, 12), (13.5, 13), (14.5, 14), (15.5, 15), (17.5, 16), (22, 19)):
        if size <= limit:
            return f"{target}px"
    return "24px"


def _style(css: str) -> str:
    out = []
    for part in css.split(";"):
        name, sep, value = part.partition(":")
        key = name.strip().lower()
        if not sep:
            continue
        value = value.strip()
        if key in _DROP or (key == "border-left" and "solid" in value):
            continue
        if key == "color":
            value = _HEX.sub(lambda m: _text(m[0]), value)
        elif key in ("background", "background-color"):
            first = _HEX.search(value)
            if "gradient" in value and first is None:
                continue
            value = _ground(first[0]) if first else value
        elif key.startswith("border"):
            value = _HEX.sub(lambda m: NAVY if m[0].lower() == NAVY else INK if m[0].lower() == INK else LINE, value)
        elif key == "font-size":
            value = _SIZE.sub(_size, value)
        out.append(f"{key}:{value}")
    return ";".join(dict.fromkeys(out)) + (";" if out else "")


def _retag(match: re.Match) -> str:
    tag = match[0]
    if KEEP in tag:
        return tag
    name = re.match(r"<([A-Za-z][A-Za-z0-9]*)", tag)[1].lower()
    fixed = {"h2": H2, "h3": H3}.get(name)
    if fixed:
        bare = _STYLE.sub("", tag)
        return f'{bare[:-1].rstrip()} style="{fixed}">'

    def swap(m: re.Match) -> str:
        css = _style(m[3])
        return f"{m[1]}{m[2]}{css}{m[2]}" if css else ""
    return _STYLE.sub(swap, tag)


def apply(html: str) -> str:
    """整封信換成同一套樣式;可重複套用,結果不變。"""
    try:
        return _TAG.sub(_retag, html)
    except Exception as exc:  # noqa: BLE001 - 版面不可讓晨報斷
        print(f"::warning::brief_theme_failed:{type(exc).__name__}", flush=True)
        return html
