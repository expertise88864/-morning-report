"""信件最前面的幾塊與新聞的三段寫法(2026-12-22 使用者選定的新版樣張)。

模型照 `STANCE_LINES` / `NEWS_LAYOUT` 的格式寫,這裡解析成版面;模型沒照格式寫時,
內容仍以一般段落顯示,不會消失。純文字處理,不做網路呼叫。
"""
from __future__ import annotations

import html as htmllib
import re

from brief_theme import DOWN, INK, LINE, NAVY, PALE, SUB, UP
from market_table import table

#: 立場段第 3 行起的格式指令(由 `_STANCE_FORMAT_BLOCK` 引用;只寫一份)。
STANCE_LINES = """**第 3 行 — 導言（2～3 句）**：昨天台股與美股發生什麼，哪幾項訊號互相確認、哪幾項矛盾。每句必附數據，不重複下面的判斷。
**第 4 行起 — 三個判斷**：恰好三行，每行照這個格式，用全形直線分成四格，不換行：
- 判斷｜結論｜理由｜看錯條件
結論 20 字內，要說得出位置、時間或動作，不可只寫「偏多」。理由 1～2 句，附數據並寫出「傳導機制」：把指標一路推到本報涵蓋的個股與 ETF，例：「VIX 16.2(低檔)→成長股估值折扣收斂→台股科技類股定價偏多」。看錯條件寫一個看得到的數字或事件（例：收盤站上某價位、某數據高於預期），不可寫「情況改變」。
三行依序回答：2330 或大盤今天的位置與區間；今明兩天最可能改變走勢的事件或數據；資金、籌碼或利率透露的風險。
**再一行 — 跨市場**：- 跨市場｜用 1～2 句解讀【跨市場表現】的 5 日與 1 個月變化，指出哪兩個市場互相矛盾或互相確認。期間漲跌只能抄那張表，不可自行計算。
"""

#: 放在整份指示的最後,蓋過前面各段的句式要求。
NEWS_LAYOUT = """
## 版面定案（2026-12-22 使用者；與上面各段的格式說明衝突時，以這裡為準）
七、七之二、八、九、十的每一則，正文固定依序寫三個標籤，寫在同一段、不換行：
**主體（簡介）**：事實：發生什麼＋關鍵數字＋來源。影響：影響誰、透過什麼、多久看得到。觀察：接下來要盯的具體訊號或缺少的數字。
- 三個標籤一個都不能少，也不可另加標籤。前情、與其他條目的關係寫在「影響」裡；A/B 級與信心照舊放在最後面。各段原本要求的則數、取材範圍與排除規則不變。
- 「影響」要先講結論。缺金額或時程時，把缺的那個數字寫進「觀察」；「看不出量級」「資訊有限」「影響有限」這類句子整封信合計不超過兩次。
- 七之三只寫未來 48 小時最重要的一件事，沒有就整段省略。標題後第一行寫「時間｜事件｜預期｜前值」，接著恰好三行，每行寫「- 情境｜結果｜先動的市場｜台股可能反應」。不寫機率，結果門檻只能用清單裡的預期值與前值。
"""

_CALL = re.compile(r"^[\s>*\-•]*判斷\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
_CROSS = re.compile(r"^[\s>*\-•]*跨市場\s*\**\s*[｜|:：]\s*(.+)$")
_SCENE = re.compile(r"^[\s>*\-•]*情境\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
_LABEL_PREFIX = re.compile(r"^(?:結論|理由|看錯條件|什麼情況代表看錯)\s*[:：]\s*")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")


def _cells(text: str) -> list[str]:
    parts = [_LABEL_PREFIX.sub("", p.strip().strip("*").strip()) for p in re.split(r"[｜|]", text)]
    return [p for p in parts if p]


def _drop_repeat(detail: str) -> str:
    """程式寫的大波動首句只在導言沒提到同一個漲跌幅時才需要。"""
    first, _, others = detail.partition("\n")
    moved = re.search(r"台股大幅波動:加權 [+-](\d+\.\d+%)", first)
    return others if moved and moved[1] in others else detail


def split_stance(detail: str) -> dict:
    """結論段 → {"calls": [(結論, 理由, 看錯條件)], "cross": str, "rest": str}。

    格式不完整的判斷留在 `rest` 照原文顯示:寧可樸素也不丟內容。
    """
    calls, rest, cross = [], [], ""
    detail = _drop_repeat(str(detail or ""))
    for line in detail.split("\n"):
        call, wide = _CALL.match(line), _CROSS.match(line)
        cells = _cells(call[1]) if call else []
        if cells[:3] == ["結論", "理由", "看錯條件"]:
            continue                    # 模型把格式說明抄回來
        if len(cells) >= 3 and len(calls) < 3:
            calls.append((cells[0], cells[1], "；".join(cells[2:])))
        elif wide and not cross:
            cross = wide[1].strip().strip("*").strip()
        elif call:
            rest.append("。".join(c.rstrip("。") for c in cells) + "。")
        else:
            rest.append(line)
    return {"calls": calls, "cross": cross, "rest": "\n".join(rest).strip("\n")}


def _inline(text: str) -> str:
    safe = htmllib.escape(_LINK.sub(r"\1", text), quote=False)
    return re.sub(r"\*\*([^*\n]+?)\*\*", r"<b>\1</b>", safe)


def _tone(pct: float | None) -> str:
    if pct is None:
        return ""
    shown = f"{pct:+.1f}%"
    color = SUB if float(shown[:-1]) == 0 else UP if pct > 0 else DOWN
    return f' <span style="font-size:14px;color:{color};">{"0.0%" if color == SUB else shown}</span>'


def header(report_date: str, weekday: str, clock: str) -> str:
    """白底信頭:日期、產出時間與報名。"""
    when = "　".join(x for x in (str(report_date), weekday, f"產出 {clock}" if clock else "") if x)
    return (f'<div style="padding:0 0 12px;border-bottom:3px solid {NAVY};margin-bottom:14px;">'
            f'<div style="font-size:13px;color:{SUB};">{htmllib.escape(when)}</div>'
            f'<h1 style="margin:2px 0 0;font-size:24px;color:{NAVY};">台股晨報</h1></div>')


def lead(summary: str, rest: str, tiles: list) -> str:
    """今日結論:一句標題、導言,以及立場與開盤預估三格。`tiles`:[(名稱, 值, 漲跌%)]。"""
    head = (f'<div style="font-size:19px;font-weight:700;line-height:1.5;margin:18px 0 8px;">{_inline(summary)}</div>'
            if summary else "")
    lines = [ln.strip().lstrip(">").strip() for ln in str(rest or "").split("\n")]
    body = "".join(f'<div style="font-size:15px;line-height:1.75;margin-bottom:6px;">{_inline(ln)}</div>'
                   for ln in lines if ln)
    cells = "".join(f'<td style="padding:10px 12px;font-size:12px;color:{SUB};">{htmllib.escape(name)}'
                    f'<div style="font-size:16px;font-weight:700;color:{INK};">{htmllib.escape(value)}{_tone(pct)}</div></td>'
                    for name, value, pct in tiles if value)
    strip = (f'<table role="presentation" class="mail-kpi" style="width:100%;border-collapse:collapse;background:{PALE};margin:12px 0 4px;">'
             f'<tr>{cells}</tr></table>' if cells else "")
    return f'<div data-block="conclusion">{head}{body}{strip}</div>' if head or body or strip else ""


def calls(items: list) -> str:
    if not items:
        return ""
    rows = "".join(
        f'<tr><td style="width:24px;vertical-align:top;font-size:16px;font-weight:700;color:{NAVY};">{i}</td>'
        f'<td style="padding-bottom:14px;"><div style="font-size:16px;font-weight:700;line-height:1.5;">{_inline(title)}</div>'
        f'<div style="font-size:15px;line-height:1.7;">{_inline(why)}</div>'
        f'<div style="font-size:14px;line-height:1.6;color:{SUB};"><b>什麼情況代表看錯</b>　{_inline(wrong)}</div></td></tr>'
        for i, (title, why, wrong) in enumerate(items, 1))
    title = "三個" if len(items) == 3 else "兩個" if len(items) == 2 else ""
    return (f"<h2>今天的{title}判斷</h2>"
            f'<table role="presentation" style="width:100%;border-collapse:collapse;">{rows}</table>')


_SCENE_SECTION = re.compile(r"(?ms)^#{1,3}\s*七之三、[^\n]*\n(.*?)(?=^#{1,3}\s|\Z)")


def take_scenarios(text: str) -> tuple[str, str]:
    """把七之三抽成三種情況的表,回 (分析文字, 表格)。格式不合就整段不顯示。

    這一段原本對讀者隱藏(10/16);新版只放得進表格的那一件事,長篇情境照舊不顯示。
    """
    match = _SCENE_SECTION.search(str(text or ""))
    if not match:
        return text, ""
    left = text[:match.start()] + text[match.end():]
    rows, event = [], []
    for line in match[1].split("\n"):
        scene = _SCENE.match(line)
        if scene:
            cells = _cells(scene[1])
            if len(cells) == 3 and len(rows) < 3:
                rows.append(tuple(_inline(c) for c in cells))
        elif not rows and not event and len(_cells(line)) >= 2:
            event = _cells(line.lstrip("#>*- "))
    if len(rows) != 3 or not event:
        return left, ""
    body = table(("結果", "先動的市場", "台股可能反應"), rows, "26%").replace("align=right", "align=left")
    return left, ("<h2>關鍵數據的三種情況</h2>"
                  f'<div style="font-size:13px;color:{SUB};margin:-6px 0 6px;">{_inline("　".join(event))}</div>' + body)


_BLOCK = re.compile(r"(<(p|li)\b[^>]*>)(.*?)(</\2>)", re.S)
_LABEL = re.compile(r"\s*(?:<strong[^>]*>\s*)?(事實|影響|觀察)\s*[:：]\s*(?:</strong>\s*[:：]?)?\s*")

_GRADE = re.compile(r"<strong[^>]*>\s*(\[[AB] ?級[^<\]]*\])\s*</strong>")


def label_rows(html: str) -> str:
    """「事實：…影響：…觀察：…」排成三段。三個標籤依序各出現一次才動,其餘段落原樣。
    A／B 級與信心是註記,改成灰色小字。"""
    def split(match: re.Match) -> str:
        body = match[3]
        found = list(_LABEL.finditer(body))
        if [m[1] for m in found] != ["事實", "影響", "觀察"]:
            return match[0]
        # 標籤前只能是句尾、標題或開頭,句中的「對毛利的影響：」不算
        if any(body[:m.start()].rstrip() and not re.search(r"[。！？!?；;：:）)\]>」』]$", body[:m.start()].rstrip())
               for m in found):
            return match[0]
        title = re.sub(r"\s*[:：]\s*((?:</strong>)?)\s*$", r"\1", body[:found[0].start()].rstrip())
        out = title
        for i, m in enumerate(found):
            end = found[i + 1].start() if i < 2 else len(body)
            out += (("<br>" if out else "") + f'<b style="color:{NAVY};">{m[1]}</b>　' + body[m.end():end].strip())
        return match[1] + out + match[4]
    return _GRADE.sub(rf'<span style="font-size:12px;color:{SUB};">\1</span>', _BLOCK.sub(split, html))


_NUMBERED = re.compile(r"(<h2\b[^>]*>\s*)[一二三四五六七八九十]+(?:之[一二三四五六七八九十]+)?、")


def plain_headings(html: str) -> str:
    """標題不編號:隱藏過的段落讓編號跳號,讀者也用不到。只用在寄出去的那一份。"""
    return _NUMBERED.sub(r"\1", html).replace("昨夜三大重點", "昨夜重點")


def divider() -> str:
    return f'<div style="margin:36px 0 0;border-top:1px solid {LINE};"></div>'
