"""信件最前面的幾塊與新聞的手機排版(2026-12-22 使用者選定的新版樣張)。

模型照 `STANCE_LINES` / `NEWS_LAYOUT` 的格式寫,這裡解析成版面;模型沒照格式寫時,
內容仍以一般段落顯示,不會消失。純文字處理,不做網路呼叫。
"""
from __future__ import annotations

import html as htmllib
import re

import ahead
import deep_read
import email_mobile
import reading_guide
from brief_theme import INK, LINE, NAVY, SUB
from market_table import table

#: 立場段第 3 行起的格式指令(由 `_STANCE_FORMAT_BLOCK` 引用;只寫一份)。
STANCE_LINES = """**第 3 行 — 導言（2～3 句，合計 120 字內）**：昨天台股與美股發生什麼，哪幾項訊號互相確認、哪幾項矛盾。每句必附數據並以句號結束，不用分號串接，不重複下面的判斷。
**第 4 行起 — 兩個判斷**：恰好兩行，每行照這個格式，用全形直線分成五格，不換行；第一格固定寫「判斷」兩個字，不可換成主題名稱：
- 判斷｜結論｜根據｜反面證據｜看錯條件
結論 20 字內，要說得出位置或時間，不可只寫「偏多」，也不可只重複開盤預估的數字。根據 1～2 句，附數據，並說明這個數字為什麼會影響本報涵蓋的個股與 ETF，例：「VIX 16.2，市場不太緊張，投資人比較願意替未來獲利付高價，台股科技股受惠」。反面證據 1～2 句，寫今天資料裡與結論相反的訊號；真的沒有才寫「目前沒有相反的訊號」。看錯條件優先寫價位，照這個句型：「加權指數收盤跌破 37,250 點（12/31 收盤前）」，一格只寫一個；市場限加權指數、台積電（2330）、0050、費半、台積電 ADR、標普 500、那斯達克100、美債10年期殖利率、VIX，價位從【看錯條件可用的價位】的範圍內挑。只有判斷本身繫於某個事件時才改寫事件，並寫明日期。隔天的信會用收盤價回頭對答案。
兩行依序回答：大盤或 2330 接下來一兩個交易日的方向與理由；資金、籌碼或利率透露的風險，並說明這對未來幾天與未來幾個月各代表什麼（0050 與 2330 看半導體，00662 看那斯達克；幾個月的前提沒有改變就直說）。只談資訊，結論與根據都不寫買賣、加減碼、追不追價或降槓桿。
**再一行 — 跨市場**：- 跨市場｜用 2 句解讀【跨市場表現】的 5 日與今年變化，先講結論，再指出哪兩個市場互相矛盾或互相確認。期間漲跌只能抄那張表，不可自行計算。
"""

#: 放在整份指示的最後,蓋過前面各段的句式要求。
NEWS_LAYOUT = f"""
## 版面定案（2026-12-25 使用者選定的閱讀樣張；與上面各段的格式、長度、句數說明衝突時，一律以這裡為準）
讀者主要用手機看。整封信分三層：一分鐘版、三件最重要的事講完整、其他新聞各用兩三句。寫得短，但要有判斷。
- **七、昨夜三大重點**：{deep_read.FORMAT}
- **七之二、八、九、十**：每則寫成一段「**標題**：內文」，內文 2～3 句、合計 70～130 字，最後一句以「接下來看：」開頭寫一個具體訊號（日期、數字或事件；沒有就省略這句），再接來源與 A/B 級標示。標題 25 字內，直接寫出發生什麼變化，不可只寫公司名；公司第一次出現才在括號裡附代號與簡介。九段的標題前照舊放【類股｜地區】。
- 內文第一句寫事實與關鍵數字，第二句寫對誰有什麼影響、為什麼，第三句才寫限制或相反的訊號。沒有直接關係就不寫，不必說明「與某某無關」。
- **同一件事全信只寫一次**：寫進七段的事件，後面各段整則不再出現，也不寫「詳見某段」。例外只有七之四（講變化）與結論段（引用結論）。
- 則數照各段規定；取材範圍、排除規則與 A/B 級標示照舊。七之四最多 3 行，每行 60 字內，只寫「昨天怎麼說、今天的新證據、所以強化或降溫」。
- 一句只講一件事，盡量在 40 字內以句號結束，不用分號或破折號把三件事串成一句。「看不出量級」「資訊有限」「影響有限」這類句子整封信合計不超過兩次；缺金額或時程時，直接寫出缺的是哪個數字。統計名詞（主成分、標準差、百分位）改用白話，不要寫小數四位的指標。
- **七之三**可以有兩種內容，都沒有就整段省略：
  1. 未來 48 小時最重要的一件事：標題後第一行寫「時間｜事件｜預期｜前值」，接著恰好三行，每行寫「- 情境｜結果｜先動的市場｜台股可能反應」。不寫機率，結果門檻只能用清單裡的預期值與前值。
  2. {ahead.FORMAT.removeprefix("- ")}
"""

_CALL = re.compile(r"^[\s>*\-•]*判斷\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
_CROSS = re.compile(r"^[\s>*\-•]*跨市場\s*\**\s*[｜|:：]\s*(.+)$")
_SCENE = re.compile(r"^[\s>*\-•]*情境\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
#: 模型常把「判斷」換成自己的主題(2026-12-23 實信:「- 加權與 2330 今日位置｜…」),照樣要認得。
_ROW = re.compile(r"^[\s>]*([-*•]\s+|\d+(?:[、)]\s*|\.(?!\d)\s*))?\**([^|｜\s][^|｜]*[｜|].+)$")
_LABELS, _BAR = r"(?:結論|理由|根據|反面證據|看錯的?條件|什麼情況代表看錯)", r"\s*[:：｜|]\s*"
#: 粗體要成對拿掉:「**理由**：」「**理由：**」「理由：」;整句粗體的「**理由｜…**」只拿掉標籤
_LABEL_PREFIX = re.compile(rf"^(?:\*\*{_LABELS}\*\*{_BAR}|\*\*{_LABELS}{_BAR}\*\*\s*|{_LABELS}{_BAR})|(?<=^\*\*){_LABELS}{_BAR}")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
#: 標題與判斷不寫操作指令(2026-12-27 使用者:「不再寫『降槓桿』這類動作」)。
ACTION = re.compile(r"槓桿|[加減]碼|不追|追價|追高|觀望|逢[低高]|停[損利]|布局|進場|出場|抱緊|[買賣]進|賣出")
_TAIL_LINKS = re.compile(r"(?:\s*\[[^\]\n]+\]\(https?://[^)\s]+\))+\s*$")


_ECHO = (["結論", "理由", "看錯條件"], ["結論", "根據", "反面證據", "看錯條件"])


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
        if cells[1:] in _ECHO:
            return cells[1:]
        if len(cells) == 4 and len(cells[1]) > 30:   # 漏寫「判斷」兩個字:第二格已經是根據,不是結論
            return cells
        return [f"{topic}：{cells[1]}", *cells[2:]]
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
    """結論段 → {"calls": [(結論, 根據, 反面證據, 看錯條件)], "cross": str, "rest": str}。沒寫反面證據時該格是空字串。

    格式不完整的判斷留在 `rest` 照原文顯示:寧可樸素也不丟內容。
    """
    calls, rest, cross = [], [], ""
    detail = _drop_repeat(str(detail or ""))
    for line in detail.split("\n"):
        wide = _CROSS.match(line)
        cells = [] if wide else _call_cells(line)
        if cells in _ECHO:
            continue                    # 模型把格式說明抄回來
        if len(cells) >= 3 and len(calls) < 3:
            calls.append((cells[0], cells[1], cells[2] if len(cells) > 3 else "", "；".join(cells[3:] or cells[2:])))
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


def header(report_date: str, weekday: str, clock: str, note: str = "", title: str = "台股晨報") -> str:
    """白底信頭:日期、產出時間與報名;平日休市時多一行說明。"""
    when = "　".join(x for x in (str(report_date), weekday, f"產出 {clock}" if clock else "") if x)
    return (f'<div style="padding:0 0 12px;border-bottom:3px solid {NAVY};margin-bottom:14px;">'
            f'<div style="font-size:13px;color:{SUB};" data-brief="1">{htmllib.escape(when)}</div>'
            f'<h1 style="margin:2px 0 0;font-size:26px;color:{NAVY};">{htmllib.escape(title)}</h1>'
            + (f'<div style="font-size:15px;line-height:1.6;margin-top:6px;font-weight:700;color:{INK};">{htmllib.escape(note)}</div>' if note else "") + "</div>")


_STANCE_HEAD = re.compile(r"^(?:今日系統立場\s*[:：]\s*)?(?:立場)?\s*[:：]?\s*(?:偏多|偏空|中性|資料不足)\s*[，,：:。、]\s*")


def headline(summary: str, instead: str = "") -> str:
    """標題寫今天的論點(2026-12-27 使用者):拿掉開頭的立場詞與「降槓桿」這類動作;剩不下一句話時用第一則重點的標題。"""
    text = _STANCE_HEAD.sub("", str(summary or "").strip())
    if str(summary or "").startswith("今日系統立場"):      # 立場不一致時的替代句,沒有論點也不是操作指令
        return str(instead) or text
    parts = re.split(r"(?<=[，；。：;])|(?<=,)(?!\d)", text)      # 「2,042 元」的逗號不是斷句(12/24)
    left = "".join(p for p in parts if not ACTION.search(p)).strip().rstrip("，；。：,;")
    # 只剩「等外資現貨連買再動作」這種半句(12/26),也不算論點
    return str(instead) if instead and (_visible(left) < 8 or re.match(r"[等若再]", left)) else left or text


def lead(summary: str, rest: str, label: str = "", forecast: str = "") -> str:
    """先看這裡的開頭:開盤預估表、標題一句(今天的論點)、開盤氣氛與波動、導言兩三句(2026-12-27 使用者:預估表往前)。"""
    head = f'<div style="font-size:22px;font-weight:700;line-height:1.5;margin:0 0 6px;">{_inline(summary)}</div>' if summary else ""
    head += f'<div style="font-size:15px;line-height:1.6;color:{SUB};margin:0 0 14px;">{htmllib.escape(label)}</div>' if label else ""
    lines, sources = [], []
    for line in str(rest or "").split("\n"):
        line, names = _cut_sources(re.sub(r"^[\s>]*(?:[-*•]\s+)?", "", line))
        lines, sources = lines + [_LABEL_PREFIX.sub("", line.strip())], sources + names      # 12-29:導言出現「理由｜」
    body = "".join(f'<div style="font-size:17px;line-height:1.7;margin-bottom:16px;">{ln}</div>'
                   for line in lines if line for ln in paragraphs(_inline(line))) + _source_line(sources)
    if forecast and (head or body):
        forecast = f'<div style="margin:0 0 24px;">{forecast}</div>'
    return f'<h2>先看這裡</h2>{forecast}<div data-block="conclusion">{head}{body}</div>' if head or body else forecast


def calls(items: list, history: str = "", before: str = "") -> str:
    """兩個判斷:根據、反面證據、看錯的條件。`history` 是程式算的歷史對照,放在第一個判斷;`before` 是上次判斷的結果。"""
    rows = ""
    for i, item in enumerate(items, 1):
        cut = [_cut_sources(x) for x in item]
        title, why, against, wrong = (_inline(text.strip()) for text, _ in cut)
        rows += (f'<div style="margin:0 0 28px;">{deep_read.title(f"{i}. {title}")}'
                 + deep_read.labelled([(name, text + ("。" if re.search(r"[\u4e00-\u9fff\w%）]$", text) else "")) for name, text in (
                     ("根據", why), ("反面證據", against), ("歷史對照", _inline(history) if i == 1 else ""), ("看錯的條件", wrong)) if text])
                 + _source_line([n for _, names in cut for n in names]) + "</div>")
    if before and not rows:      # 沒有新判斷的日子,段名就是「上次的判斷」,不再重複小標
        return "<h2>上次的判斷</h2>" + re.sub(r"<div\b[^>]*>上次的判斷</div>", "", before, count=1)
    return f"<h2>今天的判斷</h2>{before}{rows}" if rows else ""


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
    return left, scene_table(event, rows)


def scene_table(event: list, rows: list) -> str:
    """關鍵數據的三種情況;模型寫的與程式補的(data_watch)共用。`rows` 是已跳脫的 HTML。"""
    body = table(("結果", "先動的市場", "台股可能反應"), rows, "26%").replace("align=right", "align=left")
    return ("<h2>關鍵數據的三種情況</h2>"
            f'<div style="font-size:13px;color:{SUB};margin:-6px 0 6px;">{_inline("　".join(event))}</div>' + body)


_ITEM = re.compile(r"<(p|li)\b[^>]*>(.*?)</\1>", re.S)
_LEAD = re.compile(r"\s*<strong\b[^>]*>(.*?)</strong>\s*[：:，,。]?\s*", re.S)
_ABOUT = re.compile(r"（((?:\d{4,6}[A-Z]?|[A-Z][A-Z.]{0,5}))，([^（）<>]{4,}(?:（[^（）<>]*）[^（）<>]*)*)）")
_GRADE = re.compile(r"(?:<strong\b[^>]*>\s*)?\[([A-D] ?級[^<\]]*)\]\s*(?:</strong>|\*\*)?")   # 粗體沒配對時也收得起來
_SOURCES = re.compile(r"　((?:<a\b[^>]*>[^<]*</a>|[^<。，：；])+)$")   # 一次一個字:「1～16 個字」再重複會比對到停不下來(2027-01-02)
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


def number_repeats(sources: str) -> str:
    """同一家媒體的好幾則連結依序編號:「自由財經 自由財經」→「自由財經 自由財經 2」(12-26 實信,看不出是不同篇)。"""
    seen: dict[str, int] = {}

    def label(m):
        seen[m[2]] = seen.get(m[2], 0) + 1
        return m[0] if seen[m[2]] == 1 else f"{m[1]}{m[2]} {seen[m[2]]}</a>"
    return re.sub(r"(<a\b[^>]*>)([^<]+)</a>", label, sources)


#: 出現這些字就算寫出了變化;只有名稱的標題(「台積電（2330）」)一個都沒有。
_HAPPENS = re.compile(r"[0-9０-９]|[漲跌升降增減擬將獲遭被破創開關併購賣買簽審查罰延停撤退轉擴縮衝墜穩持續首重啟推出取消宣布公布通過批准否決上下稱責鬆綁擊落調整誓]")
_NAME_ONLY_MAX, _MOVED_MAX = 24, 46


def name_only(title: str) -> bool:
    """標題只寫了公司或族群名稱,沒說發生什麼事(12/23～12/26 的科技與類股標題多半如此)。"""
    bare = re.sub(r"【[^】]*】|（[^）]*）|\([^)]*\)", "", re.sub(r"<[^>]+>|\*\*", "", str(title or ""))).strip(" ：:")
    if "，" in bare and len(bare) >= 10:      # 「日本教育大臣因募款爭議請辭，替高市內閣拆彈」是一句話,不是名稱(12-29)
        return False
    return bool(bare) and not bare.startswith("AI 模型競賽") and len(bare) <= _NAME_ONLY_MAX and not _HAPPENS.search(bare)


def _event_title(title: str, body: str) -> tuple[str, str]:
    """標題只有名稱時,把內文第一句移上來當標題;第一句太長或只有這一句就不動,一個字都不刪。"""
    first, *others = _cut(body, "。！？") or [""]
    if name_only(title) and others and "<" not in first and 8 <= _visible(first) <= _MOVED_MAX:
        return first.strip().rstrip("。"), "".join(others)
    return "", body


def _item(body: str) -> str:
    """一則新聞:標題獨立一行、公司簡介小字、短段落、最後一行放把握程度與來源。"""
    body = re.sub(r"^(\s*)(【[^】<]{2,20}】)\s*(<strong\b[^>]*>)", r"\1\3\2", body)   # 類股標籤寫在粗體外面也認得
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
    sources = number_repeats(sources)
    lead, out = _LEAD.match(body), ""
    # 先拿走「接下來看」:只剩它時不算還有內文,標題不可把唯一的內文搬走
    body, watch = _split_watch(body[lead.end():] if lead else body)
    if lead:
        title = lead[1].strip().rstrip("：:")
        about = _ABOUT.search(title)
        if about:
            title = f"{title[:about.start()]}（{about[1]}）{title[about.end():]}"
        tag = re.match(r"\s*【([^】<]{2,20})】\s*(?=\S)", title)
        if tag:
            out, title = f'<div style="font-size:13px;line-height:1.5;color:{SUB};">{tag[1]}</div>', title[tag.end():]
        event, body = _event_title(title, body)
        if event:                        # 名稱與簡介放在標題上方的小字
            out += f'<div style="font-size:13px;line-height:1.5;color:{SUB};">{title}{f"　{about[2]}" if about else ""}</div>'
            title, about = event, None
        out += f'<div style="font-weight:700;line-height:1.5;color:{INK};">{title}</div>'
        if about:
            out += f'<div style="font-size:13px;line-height:1.5;color:{SUB};">{about[2]}</div>'
    out += "".join(f'<div style="margin-top:{14 if i else 4}px;">{p}</div>' for i, p in enumerate(paragraphs(body)))
    if watch:
        out += f'<div style="margin-top:14px;"><b style="color:{NAVY};">接下來看</b>　{watch}</div>'
    meta = "　".join(x for x in (_confidence(grade[1]) if grade else "", f"來源：{sources}" if sources else "") if x)
    return out + (f'<div style="font-size:13px;line-height:1.6;margin-top:8px;color:{SUB};">{meta}</div>' if meta else "")


_WATCH = re.compile(r"(?:^|(?<=[。！？>]))\s*(?:<strong\b[^>]*>)?\s*接下來看\s*[：:]?\s*(?:</strong>)?\s*[：:]?\s*(.+)$", re.S)
_SURE = re.compile(r"信心\s*[:：]\s*([高中低])(?:\s*[-－~～到]\s*([高中低]))?")


def _split_watch(body: str) -> tuple[str, str]:
    found = _WATCH.search(body)
    return (body[:found.start()], found[1].strip()) if found and found.start() > 0 else (body, "")


def _confidence(grade: str) -> str:
    """「B 級・信心:中-低,資訊有限」→「把握：中到低」;沒寫信心的照原樣。"""
    sure = _SURE.search(grade)
    return f"把握：{sure[1]}" + (f"到{sure[2]}" if sure[2] and sure[2] != sure[1] else "") if sure else grade


def reading(html: str) -> str:
    """分析段落改成適合手機讀的樣子;文字、連結與則數不變,失敗回原文。"""
    css = (f"margin:0 0 20px;padding:0 0 18px;border-bottom:1px solid {LINE};"
           f"font-size:17px;line-height:1.7;color:{INK};")

    def swap(match: re.Match) -> str:
        if _visible(match[2]) < 60 or match[2].startswith("<a "):      # 短句與整行連結的標題照原樣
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


#: 讀者看的標題;內部名稱是跨日回顧與稽核在用的,存檔那份不改。
_SHOWN = {"昨夜三大重點": "深度解讀", "世界大事速覽": "世界大事", "科技板塊脈動": "科技", "其他類股資訊": "其他類股", "台灣本地動態": "台灣"}


def plain_headings(html: str) -> str:
    """標題不編號:隱藏過的段落讓編號跳號,讀者也用不到。只用在寄出去的那一份。"""
    html = _NUMBERED.sub(r"\1", html)
    for name, shown in _SHOWN.items():
        html = re.sub(rf"(<h2\b[^>]*>\s*){name}", rf"\1{shown}", html)
    html = email_mobile.full_width(html)
    if "data-brief" in html:
        html = reading_guide.add(html)
    return _ASIDE.sub(rf'\1<span style="display:block;font-size:13px;font-weight:400;color:{SUB};">\2</span>\3', html) if "data-brief" in html else html
