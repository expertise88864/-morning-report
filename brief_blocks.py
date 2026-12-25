"""信件最前面的幾塊與新聞的手機排版(2026-12-22 使用者選定的新版樣張)。

模型照 `STANCE_LINES` / `NEWS_LAYOUT` 的格式寫,這裡解析成版面;模型沒照格式寫時,
內容仍以一般段落顯示,不會消失。純文字處理,不做網路呼叫。
"""
from __future__ import annotations

import html as htmllib
import re

import email_mobile
from brief_theme import DOWN, INK, LINE, NAVY, PALE, SUB, UP
from market_table import table

#: 立場段第 3 行起的格式指令(由 `_STANCE_FORMAT_BLOCK` 引用;只寫一份)。
STANCE_LINES = """**第 3 行 — 導言（2～3 句）**：昨天台股與美股發生什麼，哪幾項訊號互相確認、哪幾項矛盾。每句必附數據並以句號結束，不用分號串接，不重複下面的判斷。
**第 4 行起 — 三個判斷**：恰好三行，每行照這個格式，用全形直線分成四格，不換行；第一格固定寫「判斷」兩個字，不可換成主題名稱：
- 判斷｜結論｜理由｜看錯條件
結論 20 字內，要說得出位置、時間或動作，不可只寫「偏多」。理由 1～2 句，附數據並寫出「傳導機制」：把指標一路推到本報涵蓋的個股與 ETF，例：「VIX 16.2(低檔)→成長股估值折扣收斂→台股科技類股定價偏多」。看錯條件寫一個看得到的數字或事件（例：收盤站上某價位、某數據高於預期），不可寫「情況改變」。
三行依序回答：2330 或大盤今天的位置與區間；今明兩天最可能改變走勢的事件或數據；資金、籌碼或利率透露的風險。
**再一行 — 跨市場**：- 跨市場｜用 1～2 句解讀【跨市場表現】的 5 日與 1 個月變化，指出哪兩個市場互相矛盾或互相確認。期間漲跌只能抄那張表，不可自行計算。
"""

#: 放在整份指示的最後,蓋過前面各段的句式要求。
NEWS_LAYOUT = """
## 版面定案（2026-12-22 使用者；與上面各段的格式說明衝突時，以這裡為準）
- 七、七之二、八、九、十維持整段敘述，不加「事實／影響／觀察」之類的標籤；則數、取材範圍、排除規則與 A/B 級標示照舊。
- 讀者主要用手機看。每則第一句就寫發生什麼事與關鍵數字，第二句寫對誰有什麼影響；背景放後面。一句只講一件事，盡量在 45 字內以句號結束，不用分號或破折號把三件事串成一句。
- 「看不出量級」「資訊有限」「影響有限」這類句子整封信合計不超過兩次；缺金額或時程時，直接寫出缺的是哪個數字。
- 七之三只寫未來 48 小時最重要的一件事，沒有就整段省略。標題後第一行寫「時間｜事件｜預期｜前值」，接著恰好三行，每行寫「- 情境｜結果｜先動的市場｜台股可能反應」。不寫機率，結果門檻只能用清單裡的預期值與前值。
"""

_CALL = re.compile(r"^[\s>*\-•]*判斷\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
_CROSS = re.compile(r"^[\s>*\-•]*跨市場\s*\**\s*[｜|:：]\s*(.+)$")
_SCENE = re.compile(r"^[\s>*\-•]*情境\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
#: 模型常把「判斷」換成自己的主題(2026-12-23 實信:「- 加權與 2330 今日位置｜…」),照樣要認得。
_ROW = re.compile(r"^[\s>]*([-*•]\s+|\d+(?:[、)]\s*|\.(?!\d)\s*))?\**([^|｜\s][^|｜]*[｜|].+)$")
_LABEL_PREFIX = re.compile(r"^(?:結論|理由|看錯條件|什麼情況代表看錯)\s*[:：]\s*")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_TAIL_LINKS = re.compile(r"(?:\s*\[[^\]\n]+\]\(https?://[^)\s]+\))+\s*$")


_ECHO = ["結論", "理由", "看錯條件"]


def _cells(text: str) -> list[str]:
    parts = [_LABEL_PREFIX.sub("", p.strip().strip("*").strip()) for p in re.split(r"[｜|]", text)]
    return [p for p in parts if p]


def _call_cells(line: str) -> list[str]:
    """一行判斷的各格;第一格是主題時併進結論,不讓主題或直線漏在信上。不是判斷就回空。"""
    call = _CALL.match(line)
    if call:
        return _cells(call[1])
    row = _ROW.match(line)
    cells = _cells(row[2]) if row else []
    if len(cells) >= 4 and (row[1] or len(cells[0]) <= 16):   # 有項目符號的四格一定是「主題｜結論｜理由｜條件」
        topic = cells[0].rstrip("：:")
        return cells[1:] if cells[1:4] == _ECHO else [f"{topic}：{cells[1]}", *cells[2:]]
    return cells if row and row[1] and len(cells) >= 2 else []


def _cut_sources(text: str) -> tuple[str, list[str]]:
    """段尾的來源連結與正文分開(實信:結論段末突然接著「自由財經」)。"""
    tail = _TAIL_LINKS.search(text)
    return (text[:tail.start()], [name for name, _ in _LINK.findall(tail[0])]) if tail else (text, [])


def _source_line(names: list[str]) -> str:
    return (f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin:0 0 10px;">來源：{htmllib.escape("、".join(dict.fromkeys(names)))}</div>'
            if names else "")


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
        wide = _CROSS.match(line)
        cells = [] if wide else _call_cells(line)
        if cells[:3] == _ECHO:
            continue                    # 模型把格式說明抄回來
        if len(cells) >= 3 and len(calls) < 3:
            calls.append((cells[0], cells[1], "；".join(cells[2:])))
        elif wide and not cross:
            cross = _cut_sources(wide[1])[0].strip().strip("*").strip()
        elif cells:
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
    return f'<div style="font-size:15px;color:{color};">{"0.0%" if color == SUB else shown}</div>'


def header(report_date: str, weekday: str, clock: str, note: str = "") -> str:
    """白底信頭:日期、產出時間與報名;平日休市時多一行說明。"""
    when = "　".join(x for x in (str(report_date), weekday, f"產出 {clock}" if clock else "") if x)
    return (f'<div style="padding:0 0 12px;border-bottom:3px solid {NAVY};margin-bottom:14px;">'
            f'<div style="font-size:13px;color:{SUB};" data-brief="1">{htmllib.escape(when)}</div>'
            f'<h1 style="margin:2px 0 0;font-size:26px;color:{NAVY};">台股晨報</h1>'
            + (f'<div style="font-size:15px;line-height:1.6;margin-top:6px;font-weight:700;color:{INK};">{htmllib.escape(note)}</div>' if note else "") + "</div>")


def lead(summary: str, rest: str, tiles: list) -> str:
    """今日結論:一句標題、導言,以及立場與開盤預估三格。`tiles`:[(名稱, 值, 漲跌%)]。"""
    head = (f'<div style="font-size:21px;font-weight:700;line-height:1.45;margin:22px 0 10px;">{_inline(summary)}</div>'
            if summary else "")
    lines, sources = [], []
    for line in str(rest or "").split("\n"):
        line, names = _cut_sources(re.sub(r"^[\s>]*(?:[-*•]\s+)?", "", line))
        lines, sources = lines + [line.strip()], sources + names
    body = "".join(f'<div style="font-size:17px;line-height:1.7;margin-bottom:18px;">{ln}</div>'
                   for line in lines if line for ln in paragraphs(_inline(line))) + _source_line(sources)
    cells = "".join(f'<td style="padding:10px 0 10px 10px;vertical-align:top;font-size:13px;color:{SUB};">{htmllib.escape(name)}'
                    f'<div style="font-size:17px;font-weight:700;color:{INK};">{htmllib.escape(value)}{_tone(pct)}</div></td>'
                    for name, value, pct in tiles if value)
    strip = (f'<table role="presentation" class="mail-kpi" style="width:100%;table-layout:fixed;border-collapse:collapse;background:{PALE};margin:12px 0 4px;">'
             f'<tr>{cells}</tr></table>' if cells else "")
    return f'<div data-block="conclusion">{head}{body}{strip}</div>' if head or body or strip else ""


def calls(items: list) -> str:
    if not items:
        return ""
    rows = ""
    for i, (title, why, wrong) in enumerate(items, 1):
        cut = [_cut_sources(x) for x in (title, why, wrong)]
        title, why, wrong = (_inline(text.strip()) for text, _ in cut)
        why += "。" if re.search(r"[\u4e00-\u9fff\w%）]$", why) else ""
        reason = "".join(f'<div style="font-size:17px;line-height:1.7;margin-top:12px;">{p}</div>' for p in paragraphs(why))
        rows += (f'<div style="border-bottom:1px solid {LINE};padding:16px 0 20px;"><div style="font-size:13px;color:{SUB};">判斷 {i}</div>'
                 f'<div style="font-size:17px;font-weight:700;line-height:1.5;color:{NAVY};">{title}</div>{reason}'
                 f'<div style="font-size:15px;line-height:1.6;margin:14px 0 8px;padding:8px 12px;background:{PALE};color:{INK};">'
                 f'<b>什麼情況代表看錯</b><br>{wrong}</div>{_source_line([n for _, names in cut for n in names])}</div>')
    title = "三個" if len(items) == 3 else "兩個" if len(items) == 2 else ""
    return f"<h2>今天的{title}判斷</h2>{rows}"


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


_ITEM = re.compile(r"<(p|li)\b[^>]*>(.*?)</\1>", re.S)
_LEAD = re.compile(r"\s*<strong\b[^>]*>(.*?)</strong>\s*[：:，,。]?\s*", re.S)
_ABOUT = re.compile(r"（((?:\d{4,6}[A-Z]?|[A-Z][A-Z.]{0,5}))，([^（）<>]{4,}(?:（[^（）<>]*）[^（）<>]*)*)）")
_GRADE = re.compile(r"(?:<strong\b[^>]*>\s*)?\[([A-D] ?級[^<\]]*)\]\s*(?:</strong>|\*\*)?")   # 粗體沒配對時也收得起來
_SOURCES = re.compile(r"　((?:<a\b[^>]*>[^<]*</a>|[^<。，：；　]{1,16}|\s)+)$")
_TOKEN = re.compile(r"</?[a-zA-Z][^>]*>|[^<]+|<")   # 單獨的「<」(VIX < 15)是文字,不可丟掉
#: 手機一行約 20 個中文字;一段最多約 5 行(國際財經電子報多為 2～6 行)。單句超過 _LONG 才在分號處斷。
_PARA_MAX, _PARA_MIN, _LONG = 96, 24, 130


def _visible(html: str) -> int:
    return len(re.sub(r"<[^>]+>", "", html).strip())


def _cut(html: str, stops: str) -> list[str]:
    """在 `stops` 之後切開;標籤(粗體、連結)與括號、引號裡面不切。"""
    plain = re.sub(r"<[^>]+>", "", html)
    paired = sum(map(plain.count, "（「『")) == sum(map(plain.count, "）」』"))
    pieces, current, tag, quote, last = [], "", 0, 0, ""
    for token in _TOKEN.findall(html):
        if token.startswith("<") and token != "<":
            tag += 0 if token.startswith("<br") else -1 if token.startswith("</") else 1
            current += token
            continue
        for char in token:
            current += char
            closing = char in "）」』"
            if paired:
                quote = max(0, quote + (char in "（「『") - closing)
            if tag == quote == 0 and (char in stops or (closing and last == "。")):
                pieces.append(current)
                current = ""
            last = char
    return pieces + [current] if current.strip() else pieces


def paragraphs(html: str) -> list[str]:
    """長段落在句尾分成短段,文字不變;只有過長的單句才在分號處斷,那個分號改成句號
    (2026-12-23 實信:段落停在「同向；」,看起來像話沒說完)。"""
    out: list[str] = []
    for sentence in _cut(html, "。！？"):
        for part in (_cut(sentence, "；") if _visible(sentence) > _LONG else [sentence]):
            size, held = _visible(part), _visible(out[-1]) if out else 0
            if out and (held + size <= _PARA_MAX + (_PARA_MIN if size < _PARA_MIN else 0) or held < _PARA_MIN):
                out[-1] += part
            else:
                out.append(part)
    out = [p.strip() for p in out if p.strip()]
    return [p[:-1] + "。" if p.endswith("；") else p for p in out[:-1]] + out[-1:]


def point(text: str) -> str:
    """Podcast 的一點:長句在句號或分號處斷行,開頭的短主題(「AI 眼鏡：」)加粗。"""
    parts = paragraphs(htmllib.escape(text))
    if parts:
        parts[0] = re.sub(r"^([^：。，；]{2,14}：)", r"<b>\1</b>", parts[0])
    return parts[0] + "".join(f'<div style="margin-top:12px;">{p}</div>' for p in parts[1:]) if parts else ""


def _item(body: str) -> str:
    """一則新聞:標題獨立一行、公司簡介小字、短段落、最後一行放把握程度與來源。"""
    grade = _GRADE.search(body)
    if grade:
        body, sources = body[:grade.start()], body[grade.end():].strip(" 　。\n")
        if body.count("<strong") > body.count("</strong>"):   # 整條在粗體裡:拿掉沒關的那個,標題照樣加粗
            i = body.rfind("<strong")
            body = body[:i] + body[body.index(">", i) + 1:]
            body = body if i or "<strong" in body else re.sub(r"^\s*([^<：。]{2,60})：", r"<strong>\1</strong>：", body)
    else:
        tail = _SOURCES.search(body)
        sources = tail[1].strip() if tail else ""
        body = body[:tail.start()] if tail else body
    lead, out = _LEAD.match(body), ""
    if lead:
        title, body = lead[1].strip().rstrip("：:"), body[lead.end():]
        about = _ABOUT.search(title)
        if about:
            title = f"{title[:about.start()]}（{about[1]}）{title[about.end():]}"
        out = f'<div style="font-weight:700;line-height:1.5;color:{NAVY};">{title}</div>'
        if about:
            out += f'<div style="font-size:13px;line-height:1.5;color:{SUB};">{about[2]}</div>'
    out += "".join(f'<div style="margin-top:14px;">{p}</div>'
                   for p in paragraphs(body))
    meta = "　".join(x for x in (grade[1] if grade else "", f"來源：{sources}" if sources else "") if x)
    return out + (f'<div style="font-size:13px;line-height:1.6;margin-top:12px;color:{SUB};">{meta}</div>' if meta else "")


def reading(html: str) -> str:
    """分析段落改成適合手機讀的樣子;文字、連結與則數不變,失敗回原文。"""
    css = (f"margin:0 0 26px;padding:0 0 24px;border-bottom:1px solid {LINE};"
           f"font-size:17px;line-height:1.7;color:{INK};")

    def swap(match: re.Match) -> str:
        if _visible(match[2]) < 60:         # 短句(清單、說明)照原樣
            return match[0].replace("font-size:14px", "font-size:17px")
        kind = "li" if match[1] == "li" else "div"
        plain = "list-style:none;" if kind == "li" else ""
        return f'<{kind} data-item="1" style="{plain}{css}">{_item(match[2])}</{kind}>'

    def whole_list(match: re.Match) -> str:
        inner = match[2]
        items = _ITEM.findall(inner)
        return ('<ul style="margin:0;padding:0;list-style:none;">' if items and all(_visible(i[1]) >= 60 for i in items)
                else match[1]) + inner + "</ul>"
    try:
        return _ITEM.sub(swap, re.sub(r"(<ul\b[^>]*>)(.*?)</ul>", whole_list, html, flags=re.S))
    except Exception as exc:  # noqa: BLE001 - 版面不可讓晨報斷
        print(f"::warning::brief_reading_failed:{type(exc).__name__}", flush=True)
        return html


_NUMBERED = re.compile(r"(<h2\b[^>]*>\s*)[一二三四五六七八九十]+(?:之[一二三四五六七八九十]+)?、")


#: 標題尾巴的括號說明另起一行小字,手機上標題才不會折成兩行。
_ASIDE = re.compile(r"(<h2\b[^>]*>[^<（]{2,}?)\s*（([^<]*)）\s*(</h2>)")


def plain_headings(html: str) -> str:
    """標題不編號:隱藏過的段落讓編號跳號,讀者也用不到。只用在寄出去的那一份。"""
    html = email_mobile.full_width(_NUMBERED.sub(r"\1", html).replace("昨夜三大重點", "昨夜重點"))
    return _ASIDE.sub(rf'\1<span style="display:block;font-size:13px;font-weight:400;color:{SUB};">\2</span>\3', html) if "data-brief" in html else html
