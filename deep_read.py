"""深度解讀與一分鐘版(2026-12-25 使用者選定的閱讀樣張)。

模型把「七、昨夜三大重點」照 `FORMAT` 寫成帶標籤的幾行,這裡解析成兩處版面:
一分鐘版的「三件事」只放標題與一句話;深度解讀放完整內容。
解析不出來就回原文,照一般段落顯示,內容不會消失。純文字處理,不做網路呼叫。
"""
from __future__ import annotations

import html as htmllib
import re

from brief_theme import INK, NAVY, SUB

LABELS = ("發生什麼", "為什麼重要", "市場反映了多少", "另一種可能", "接下來看")
FORMAT = """**恰好 3 則,最重要的排前面。前兩則寫滿五個標籤,第三則只寫「發生什麼」「為什麼重要」「接下來看」。**
每則照這個格式,標籤名稱與全形直線照抄,每個標籤獨立一行,同一則中間不空行:
- 重點｜標題（20 字內,寫出主體與變化）｜一句話（25～45 字,只看這句也懂,附一個數字）
  發生什麼｜2～3 句,誰做了什麼、關鍵數字、來源 [媒體名][N12]
  為什麼重要｜2～3 句,影響誰、透過什麼途徑、多久看得到;這裡要寫到台股、2330 或哪個產業
  市場反映了多少｜1～2 句,用行情表的漲跌說明市場已經反映或還沒反映,並指出落差在哪裡
  另一種可能｜1～2 句,與上面判斷相反的證據或情境;證據必須在新聞或行情裡找得到,沒有就寫「目前沒有找到相反的證據」
  接下來看｜1 句,寫出要看的日期、數字或事件"""

_HEAD = "七、昨夜三大重點"
_SECTION = re.compile(r"(?ms)^#{1,3}\s*七、[^\n]*\n(.*?)(?=^#{1,3}\s|\Z)")
_TOP = re.compile(r"^\s*(?:[-*•]\s+|\d+[.、]\s*)?\**\s*重點\s*[一二三1-3]?\s*\**\s*[｜|]\s*(.+)$")
_LABEL = re.compile(rf"^\s*(?:[-*•]\s+)?\**\s*({'|'.join(LABELS)})\s*\**\s*[｜|:：]\s*(.+)$")
_GRADE = re.compile(r"\s*\**\[([A-D] ?級[^\]\n]*)\]\**")
_LINK = re.compile(r"\s*\[([^\]\n]+)\]\((https?://[^)\s]+)\)")


def _links(text: str, item: dict) -> str:
    """連結與分級抽出來放到整則最後;正文只留文字。"""
    for name, url in _LINK.findall(text):
        item["links"].setdefault(url, name)
    for grade in _GRADE.findall(text):
        item["grade"] = grade
    return _GRADE.sub("", _LINK.sub("", text)).strip()


def parse(body: str) -> list[dict]:
    """[{title, line, rows:[(標籤, 內容)], links:{網址: 媒體}}]。任何一行不認得就視為前一格的延續。"""
    items: list[dict] = []
    for raw in str(body or "").split("\n"):
        if not raw.strip():
            continue
        top, label = _TOP.match(raw), _LABEL.match(raw)
        if top:
            item: dict = {"rows": [], "links": {}, "grade": ""}
            cells = [c.strip().strip("*").strip() for c in re.split(r"[｜|]", _links(top[1], item))]
            item["title"], item["line"] = cells[0], "，".join(c for c in cells[1:] if c)
            items.append(item)
        elif not items:
            return []                        # 第一則之前就有別的內容:不是這個格式
        elif label:
            items[-1]["rows"].append((label[1], _links(label[2], items[-1])))
        elif items[-1]["rows"]:
            name, text = items[-1]["rows"][-1]
            items[-1]["rows"][-1] = (name, (text + _links(raw.strip(), items[-1])).strip())
        else:
            return []
    return items if items and all(i["title"] and i["rows"] for i in items) else []


def take(text: str) -> tuple[str, list[dict]]:
    """把七段抽出來,回 (其餘分析, 重點)。格式不合回 (原文, [])。"""
    match = _SECTION.search(str(text or ""))
    items = parse(match[1]) if match else []
    return (text[:match.start()] + text[match.end():], items) if items and match else (text, [])


def _inline(text: str) -> str:
    return re.sub(r"\*\*([^*\n]+?)\*\*", r"<b>\1</b>", htmllib.escape(text, quote=False))


def _stop(text: str) -> str:
    return text + "。" if re.search(r"[\u4e00-\u9fffA-Za-z0-9%）)」』》]$", text) else text


def labelled(rows: list) -> str:
    """小標加一段話,判斷與深度解讀共用。`rows`:[(小標, 已跳脫的 HTML)]。"""
    from brief_blocks import paragraphs
    out = ""
    for name, body in rows:
        parts = paragraphs(body)
        out += (f'<div style="margin:0 0 20px;"><div style="font-size:15px;font-weight:700;line-height:1.5;color:{NAVY};">{htmllib.escape(name)}</div>'
                + "".join(f'<div style="font-size:17px;line-height:1.7;color:{INK};{"margin-top:14px;" if i else ""}">{p}</div>'
                          for i, p in enumerate(parts)) + "</div>")
    return out


def title(text: str) -> str:
    return f'<div style="font-size:19px;font-weight:700;line-height:1.5;color:{INK};margin:0 0 10px;">{text}</div>'


def one_minute(items: list[dict]) -> str:
    """一分鐘版的「今天要知道的三件事」。"""
    shown = [i for i in items[:3] if i["line"]]
    lines = "".join(f'<div style="font-size:17px;line-height:1.7;margin:0 0 10px;color:{INK};"><b>{n}. {_inline(_stop(i["title"]))}</b>{_inline(_stop(i["line"]))}</div>'
                    for n, i in enumerate(shown, 1))
    count = "一兩三"[len(shown) - 1] if shown else ""
    return (f'<div style="font-size:17px;font-weight:700;color:{NAVY};margin:24px 0 8px;">今天要知道的{count}件事</div>{lines}' if lines else "")


def render(items: list[dict], href) -> str:
    """深度解讀。`href` 回可以連的網址或空字串;段名沿用內部名稱,寄出前才換成讀者看的標題。"""
    from brief_blocks import _confidence, number_repeats
    out = ""
    for n, item in enumerate(items, 1):
        sources = " ".join(f'<a href="{htmllib.escape(safe, quote=True)}" style="color:{SUB};">{htmllib.escape(name)}</a>'
                           if (safe := href(url)) else htmllib.escape(name) for url, name in item["links"].items())
        sources = number_repeats(sources)
        meta = "　".join(x for x in (htmllib.escape(_confidence(item["grade"])), f"來源：{sources}" if sources else "") if x)
        out += (f'<div data-item="1" style="margin:0 0 32px;">{title(f"{n}. " + _inline(item["title"]))}{item.get("card", "")}'
                + labelled([(name, _inline(_stop(text))) for name, text in item["rows"]])
                + (f'<div style="font-size:13px;line-height:1.6;color:{SUB};">{meta}</div>' if meta else "") + "</div>")
    return f"<h2>{_HEAD}</h2>{out}" if out else ""
