"""週日信前半段的組裝(2026-12-28 使用者看過整封樣張同意的順序)。

一週總覽 → 下週關注 → 接下來的日子 → 這週改變看法的事 → 市場已經押多少、最重要的風險(`week_outlook`)→ 本週成績單。
行情先抓好、算好,同一份數字給信、給模型、給核對用;模型仍然只呼叫一次。每一塊各自失敗,少一塊信照寄。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re

import period_card
import week_checks
import week_data
import week_overview
import week_review

#: 這一班算好的總覽;沒抓到行情是空的。
_NOW: dict = {}
_COUNT = {1: "一件事", 2: "兩件事", 3: "三件事"}
FAILED = "這週沒有產生原因的說明；其他段落的數字由程式計算，不受影響。"


def gather(yf, get, day: dt.date, history: list, us_closed, load=week_data.load) -> None:
    """抓行情與官方資料;在寫回顧之前呼叫。"""
    _NOW.clear()
    closes = period_card.load(yf)
    week: dict = {}
    try:
        week = load(get, day)
    except Exception as exc:  # noqa: BLE001 - 只剩日線也能寫總覽
        print(f"::warning::sunday_week_data:{type(exc).__name__}", flush=True)
    try:
        view = week_overview.Overview(closes, week, history, day, us_closed)
        period_card.keep(view.closes)          # 對判斷用同一份收盤
        _NOW["view"] = view
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::sunday_overview:{type(exc).__name__}", flush=True)


def facts() -> list:
    return _NOW["view"].facts() if _NOW.get("view") else []


def checked(text: str, prompt: str, today: dt.date) -> str:
    """模型寫的回顧:數字與數據公布日先核對。下週的門檻是假設,不核對。"""
    parts, known = week_checks.split(week_review.readable(text)), facts()
    source = prompt.partition("<UNTRUSTED_SOURCE_DATA>")[2].partition("</UNTRUSTED_SOURCE_DATA>")[0]
    for fact in known:                                  # 程式自己的行情不算報導:只看數字會讓寫反方向的句子過關
        source = source.replace(fact, "")
    for name in parts:
        if name != week_checks.AHEAD:
            parts[name] = week_checks.releases(week_checks.numbers(parts[name], known, source) if known else parts[name], today)
    return week_checks.join({k: v for k, v in parts.items() if v.strip()})


def _inline(text: str) -> str:
    """一行 Markdown → HTML:跳脫後只還原連結,其餘的粗體記號拿掉。"""
    plain = htmllib.escape(text.replace("**", "").strip())
    return re.sub(r"\[([^\[\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', plain)


def _items(text: str) -> str:
    """「- **標題**：內文」一條一塊、標題自己一行;「意外：」另起一行、「再下一週：」自己一段。有認不得的行回空字串。"""
    rows, tail = [], ""
    for line in filter(str.strip, text.splitlines()):
        head = re.match(r"^\s*[-*•]\s+\*\*(.+?)\*\*\s*[:：]?\s*(.+)$", line)
        later = re.match(r"^\s*(?:[-*•]\s+)?(?:\*\*)?(再下一週)(?:\*\*)?\s*[:：]\s*(?:\*\*)?(.+)$", line)
        if later:
            tail += f"<p><b>再下一週</b>：{_inline(later[2])}</p>"
        elif head:
            body = re.sub(r"\s*意外[:：]\s*", "<br><b>意外</b>：", _inline(head[2]), count=1)
            rows.append(f"<li><b>{_inline(head[1]).strip('：: ')}</b><br>{body}</li>")
        else:
            return ""
    return (f"<ul>{''.join(rows)}</ul>" if rows else "") + tail


def _drivers(text: str, archive, wrote: bool) -> str:
    view = _NOW["view"]
    head = f"<h3>{week_checks.DRIVERS}</h3>"
    if not wrote or archive is None:
        return f"{head}<p>{FAILED}</p>"
    items, missed = week_checks.drivers(text, archive, view.big_days())
    esc = htmllib.escape
    rows = [f"<li><b>{esc(t)}</b><br>{esc(b)}<br><span style=font-size:13px>{esc('、'.join(m))}</span></li>" for t, b, m in items]
    if missed:
        days = "；".join(f"{week_overview.short(d)} 加權{'漲' if view.moves[d][1] > 0 else '跌'} {abs(view.moves[d][1]):,.0f} 點（{week_overview.pct(view.moves[d][0])}）" for d in missed)
        rows.append(f"<li><b>還沒有答案</b><br>{days}。這次沒有找到能說明原因的報導。</li>")
    return f"{head}<ul>{''.join(rows)}</ul>" if rows else ""


def page(text: str, calendar: str, section, memory_dir, history: list, now: dt.datetime) -> str:
    """`section(內文, 段名)` 把一小節 Markdown 變成信裡的一段;`calendar` 是「接下來的日子」。"""
    archive = None
    try:
        archive = week_review.open_archive(memory_dir, now)
    except Exception as exc:  # noqa: BLE001 - 核對不了來源就不寫原因
        print(f"::warning::sunday_archive:{type(exc).__name__}", flush=True)
    parts = week_checks.split(text)
    body = ""
    if _NOW.get("view"):
        try:
            body = _NOW["view"].render(_drivers(parts.pop(week_checks.DRIVERS, ""), archive, bool(text.strip())))
        except Exception as exc:  # noqa: BLE001 - 總覽畫不出來,後面照寄
            print(f"::warning::sunday_overview_render:{type(exc).__name__}", flush=True)
    def block(name: str, title: str) -> str:
        text = parts.pop(name, "")
        items = _items(text)
        return f"<h2>{title}</h2>{items}" if items else section(text, title)      # 沒照格式寫的,用一般的 Markdown 轉換

    said = parts.pop(week_checks.SAID, "")
    body += block(week_checks.AHEAD, "下週關注") + calendar
    count = sum(bool(week_checks._ITEM.match(line)) for line in parts.get(week_checks.VIEWS, "").splitlines())
    body += block(week_checks.VIEWS, f"這週改變看法的{_COUNT.get(count, '事')}")
    body += section(week_checks.join(parts), "本週回顧與下週展望")          # 模型沒照格式寫的,原樣留著
    return body + period_card.card(history, now.date(), section(said, "") if said else "")


def figures() -> list:
    return _NOW["view"].figures() if _NOW.get("view") else []
