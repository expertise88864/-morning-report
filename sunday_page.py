"""週日信前半段的組裝(2026-12-28 使用者看過整封樣張同意的順序)。

一週總覽 → 下週關注(一週行事曆、有門檻的事、模型寫的事) → 這週改變看法的事 → 市場已經押多少、最重要的風險(`week_outlook`)→ 本週成績單。
行情先抓好、算好,同一份數字給信、給模型、給核對用;模型仍然只呼叫一次。每一塊各自失敗,少一塊信照寄。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re

import ahead
import period_card
import week_checks
import week_data
import week_overview
import week_review
import week_watch

#: 這一班算好的總覽;沒抓到行情是空的。
_NOW: dict = {}
CALENDAR = "下週行事曆"
_COUNT = {1: "一件事", 2: "兩件事", 3: "三件事"}
FAILED = "這週沒有產生原因的說明；其他段落的數字由程式計算，不受影響。"


def gather(yf, get, now: dt.datetime, history: list, us_closed, upcoming: list, ledger, load=week_data.load) -> None:
    """抓行情、官方資料、下週要看的事與上次的答案;在寫回顧之前呼叫。`ledger` 是帳本的路徑。"""
    _NOW.clear()
    day = now.date()
    try:
        _NOW["watch"] = week_watch.events(get, day, upcoming)
    except Exception as exc:  # noqa: BLE001 - 少了有門檻的事,模型寫的照列
        print(f"::warning::sunday_watch_events:{type(exc).__name__}", flush=True)
    try:
        rows = week_watch.load_open(ledger)
        done, left = week_watch.settle(rows, now, get)
        _NOW.update(done=done, left=left, promised=week_watch.promised(rows, day))
    except Exception as exc:  # noqa: BLE001 - 帳本讀不動:不對答案,也不可以用空的蓋掉它
        print(f"::warning::sunday_watch:{type(exc).__name__}", flush=True)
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


def writer() -> dict:
    """給撰稿模型的材料:行情、程式寫好的事、上週說要看的事。"""
    return {"facts": facts(), "written": [i["title"] for i in _NOW.get("watch") or []], "promised": _NOW.get("promised") or []}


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


def _pairs(text: str) -> list:
    """「- **標題**：內文」→ [(標題, 內文)];有認不得的行回 []。模型自己寫的「再下一週：」不要,由程式列。"""
    rows = []
    for line in filter(str.strip, text.splitlines()):
        if re.match(r"^\s*(?:[-*•]\s+)?(?:\*\*)?再下一週(?:\*\*)?\s*[:：]", line):
            continue
        head = re.match(r"^\s*[-*•]\s+\*\*(.+?)\*\*\s*[:：]?\s*(.+)$", line)
        if not head:
            return []
        rows.append((head[1].strip("：: "), head[2]))
    return rows


def _items(rows: list) -> str:
    """一條一塊、標題自己一行;「意外：」另起一行。"""
    said = (re.sub(r"\s*意外[:：]\s*", "<br><b>意外</b>：", _inline(body), count=1) for _, body in rows)
    return "<ul>" + "".join(f"<li><b>{_inline(title)}</b><br>{body}</li>" for (title, _), body in zip(rows, said)) + "</ul>" if rows else ""


def _by_date(watch: list, rows: list, day: dt.date) -> str:
    """程式寫的和模型寫的一起照日期排;標題看不出日期的排最後,同一天程式寫的在前。"""
    def when(title: str) -> dt.date:
        found = re.match(r"(\d{1,2})/(\d{1,2})(?!\d)", title)
        try:
            return dt.date(day.year + (int(found[1]) < day.month - 6), int(found[1]), int(found[2]))
        except (TypeError, ValueError):
            return dt.date.max
    out, waiting = "", []
    for _, own, item in sorted([(i["date"], 0, i) for i in watch] + [(when(r[0]), 1, r) for r in rows], key=lambda x: x[:2]):
        if own:
            waiting.append(item)
        else:
            out, waiting = out + _items(waiting) + week_watch.item_html(item), []
    return out + _items(waiting)


def _next_week(text: str, section, upcoming: list, day: dt.date) -> str:
    """下週關注:一週行事曆、程式寫的、模型寫的、之後兩週的日子。模型沒寫出來時前後兩段照列。"""
    watch = _NOW.get("watch") or []
    taken = [i["title"] for i in watch]
    rows = [r for r in _pairs(text) if not any(t in r[0] for t in taken)][:week_watch.MOST - min(len(watch), 3)]
    _NOW["texts"] = rows
    plain = ahead.render(week_watch.week_rows(upcoming, day)).partition("</h2>")[2]
    figure = week_watch.calendar(upcoming, watch, [t for t, _ in rows], day)
    if figure:
        _NOW["calendar"] = (CALENDAR, figure)
    own = "" if rows else section(text, "下週關注").partition("</h2>")[2] if text.strip() and not _pairs(text) else ""      # 沒照格式寫的
    body = (f"<h3>{CALENDAR}</h3>" + re.sub(r"^<div.*?</div>", "", plain, flags=re.S) if plain else "") + _by_date(watch, rows, day) + own + week_watch.later(upcoming, day)
    _NOW["shown"] = True
    return f"<h2>下週關注</h2>{body}" if body else ""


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


def page(text: str, upcoming: list, section, memory_dir, history: list, now: dt.datetime) -> str:
    """`section(內文, 段名)` 把一小節 Markdown 變成信裡的一段;`upcoming` 是未來三週的行事曆。"""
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
    said, views, soon = (parts.pop(k, "") for k in (week_checks.SAID, week_checks.VIEWS, week_checks.AHEAD))
    try:
        body += _next_week(soon, section, upcoming, now.date())
    except Exception as exc:  # noqa: BLE001 - 退回只有模型寫的內容
        print(f"::warning::sunday_next_week:{type(exc).__name__}", flush=True)
        body += section(soon, "下週關注")
    count = sum(bool(week_checks._ITEM.match(line)) for line in views.splitlines())
    title, items = f"這週改變看法的{_COUNT.get(count, '事')}", _items(_pairs(views))
    body += f"<h2>{title}</h2>{items}" if items else section(views, title)      # 沒照格式寫的,用一般的 Markdown 轉換
    body += section(week_checks.join(parts), "本週回顧與下週展望")          # 模型沒照格式寫的,原樣留著
    return body + period_card.card(history, now.date(), week_watch.answers(_NOW.get("done") or []) + (section(said, "") if said else ""))


def figures() -> list:
    return [*(_NOW["view"].figures() if _NOW.get("view") else []), *([_NOW["calendar"]] if _NOW.get("calendar") else [])]


def soon() -> list:
    """下週有數字可以對的事,給收件匣預覽用。"""
    return _NOW.get("watch") or []


def save(path, html: str, day: dt.date, write) -> None:
    """寄出之後才存。帳本這次沒讀成功(沒有 `left`),或寄出的回顧 `html` 裡沒有答案與下週關注,就不動原檔。"""
    if "left" not in _NOW or "<h2>下週關注</h2>" not in html or week_watch.answers(_NOW.get("done") or []) not in html:
        return
    try:
        shown = _NOW.get("shown")                                   # 信裡沒有寫出來的,不必對答案
        rows = week_watch.record(_NOW["left"], (_NOW.get("watch") or []) if shown else [], (_NOW.get("texts") or []) if shown else [], day)
        write(path, json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    except Exception as exc:  # noqa: BLE001 - 信已經寄出
        print(f"::warning::sunday_watch_save:{type(exc).__name__}", flush=True)
