"""週日「下週關注」的程式部分:有門檻的事件、一週行事曆,以及下週日對答案(2026-12-28 使用者同意)。

  * 美國就業與物價:門檻來自預測市場 Kalshi 的價格(公布前那個週日的中間值,回測和分析師預期幾乎相同);信上一律寫「預測市場押」。
  * 台積電月營收:門檻由公司財測換算,每季更新 `REVENUE`。
  * 寄出後把門檻存進帳本,下週日用官方數字對答案,只寫高於、範圍內或低於,不說市場漲跌是它造成的。
沒有明確數字的事由模型寫,存下來給下一次的回顧交代結果。不進計分與預測;任何一段失敗就少那一段。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re

import data_watch
import econ_dates
import econ_terms
import fomc_calendar
import official_numbers
from brief_theme import LINE, NAVY, SUB
from market_table import table
from priced_in import FEW, KALSHI, WIDE

MOST = 4                             # 下週關注最多幾件(程式寫的加模型寫的)
KEEP_DAYS = 14                       # 官方資料晚更新時,最多等兩週
_DAYS = "一二三四五六日"
_CHOICES = "零一兩三四五六七八九十"
#: 台積電月營收:公布日與公司財測換算的門檻(億元)。只寫查證過的;法說之後每季更新一次。
#: 2026 年第四季財測 523～543 億美元 × 公司假設匯率 31.8,減去 10 月 5,868.90 億與 11 月 5,619.07 億。
REVENUE = {dt.date(2027, 1, 8): {"month": 12, "ym": "11512", "last": 5619, "low": 5143, "high": 5779,
                                 "why": "第四季只差這個月，六天後就是法說會。它直接告訴我們，AI 訂單有沒有照公司說的進來。",
                                 "said": ("全季超過財測上緣，法說會的門檻跟著變高", "照財測走，焦點留到 1/14 的 2027 年展望與資本支出", "全季低於財測下緣，要先查是匯率還是出貨"),
                                 "tail": "財測 523～543 億美元，用公司假設的匯率 31.8 換算；實際匯率不同，門檻會跟著移動。"}}


def _date(day: dt.date) -> str:
    return f"{day.month}/{day.day}（{_DAYS[day.weekday()]}）"


def _wan(value: float) -> str:
    return f"{value:.1f}".removesuffix(".0").replace("-", "−")


# ---------- 預測市場 ----------
def ladder(get, series: str, month: dt.date) -> list:
    """[(門檻, 高於它的機率 0～1)],門檻由低到高;整題成交太少或靠近中間的價差太大回 []。該站偶爾逾時,最多試三次。"""
    for attempt in range(3):
        try:
            reply = get(KALSHI, timeout=15, params={"series_ticker": series, "status": "open", "with_nested_markets": "true"}).json()
            break
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                print(f"[week-watch] {series} 略過: {type(exc).__name__}")
                return []
    event = next((e for e in reply.get("events") or [] if str(e.get("event_ticker")) == f"{series}-{month:%y%b}".upper()), None)
    rows: list = []
    for m in (event or {}).get("markets") or []:
        if m.get("strike_type") != "greater":
            continue
        bid, ask = float(m["yes_bid_dollars"]), float(m["yes_ask_dollars"])
        if ask - bid <= WIDE + 1e-9:
            rows.append((float(m["floor_strike"]), (bid + ask) / 2, float(m.get("volume_fp") or 0)))
    rows.sort()
    # 門檻越高機率要越低。反過來超過 3 個百分點的整題不用;更小的報價跳動,只留中間仍然遞減的那一段
    if any(b[1] - a[1] > .03 for a, b in zip(rows, rows[1:])):
        return []
    cross = [i for i, (a, b) in enumerate(zip(rows, rows[1:])) if a[1] >= .5 > b[1]]
    if len(cross) != 1:
        return []
    first, last = cross[0], cross[0] + 1
    while first and rows[first - 1][1] >= rows[first][1]:
        first -= 1
    while last + 1 < len(rows) and rows[last + 1][1] <= rows[last][1]:
        last += 1
    used = rows[first:last + 1]                                                # 成交量只算真的用到的報價
    return [r[:2] for r in used] if len(used) >= 4 and sum(r[2] for r in used) >= FEW else []


def middle(rows: list, rounded: bool) -> float | None:
    """市場押在哪裡。`rounded`:進位後公布的數字(物價、失業率)取第一個機率低於一半的門檻,內插會少算一格。"""
    for a, b in zip(rows, rows[1:]):
        if a[1] >= .5 > b[1]:
            return b[0] if rounded else a[0] + (a[1] - .5) / (a[1] - b[1]) * (b[0] - a[0])
    return None


def _odds(p: float) -> str:
    return "機率不到一成" if p < .1 else f"機率約{_CHOICES[round(p * 10)]}成" if p < .95 else "幾乎確定"


# ---------- 有門檻的事件 ----------
def _before_fed(code: str, when: dt.date) -> str:
    meeting = next((m for m in fomc_calendar.MEETINGS_2027 if m > when), None)
    if not meeting:
        return ""
    name = "就業" if code == "JOBS" else "物價"
    decided = meeting + dt.timedelta(days=1)                                  # 台北時間隔天凌晨公布
    more = any(when < d <= meeting for d in econ_dates.TABLE[code])
    return f"聯準會 {decided.month}/{decided.day} 決定利率之前，還會再公布一次{name}。" if more else f"這是聯準會 {decided.month}/{decided.day} 決定利率之前，最後一份{name}報告。"


def _last(upcoming: list, code: str) -> str:
    note = next((str(e.get("note") or "") for e in upcoming or [] if e.get("code") == code), "")
    return note.replace("前值 ", "上次 ") if note.startswith("前值 ") else ""


def _jobs(get, when: dt.datetime, upcoming: list) -> dict:
    month = when.date().replace(day=1) - dt.timedelta(days=1)
    rows, rate = ladder(get, "KXPAYROLLS", month), middle(ladder(get, "KXU3", month), True)
    item = {"code": "JOBS", "short": "非農就業", "title": f"美國 {month.month} 月非農就業", "why": _before_fed("JOBS", when.date())}
    bet = f"預測市場押約 {_wan(round(middle(rows, False) / 1e4))} 萬人" + (f"、失業率 {rate:.1f}%" if rate is not None else "") if rows else ""
    if rows:
        low, high = min(rows, key=lambda r: abs(r[1] - .7)), min(rows, key=lambda r: abs(r[1] - .3))
        # 市場賭的是「高於 2.5 萬」;官方以 0.1 萬人為單位公布,所以中間那格從 2.6 萬起,三格不重疊
        lo, hi, (strong, soft) = round(low[0] / 1e4 + .1, 1), high[0] / 1e4, data_watch._MOVES["growth"]
        if lo < hi:
            item |= {"scenes": [(f"高於 {_wan(hi)} 萬", _odds(high[1]), strong[1]), (f"{_wan(lo)}～{_wan(hi)} 萬", _odds(low[1] - high[1]), "影響有限，回到原本的主線"),
                                (f"{_wan(low[0] / 1e4)} 萬以下", _odds(1 - low[1]), soft[1])],
                     "bet": f"{_wan(round(middle(rows, False) / 1e4))} 萬", "watch": {"lo": lo, "hi": hi, "unit": " 萬人", "series": "Non-Farm Employment Change"}}
    return item | {"facts": "｜".join(x for x in (_last(upcoming, "JOBS"), bet or "沒有可靠的市場預期") if x),
                   "tail": "2026 年 8～11 月的四次非農，每次都落在公布前市場押的中間範圍之外，不要把中間那格當成預測。" if rows else ""}


def _cpi(get, when: dt.datetime, upcoming: list) -> dict:
    month = when.date().replace(day=1) - dt.timedelta(days=1)
    rows, core = ladder(get, "KXCPIYOY", month), middle(ladder(get, "KXCPICORE", month), True)
    mid = middle(rows, True)
    item = {"code": "CPI", "short": "美國物價", "title": f"美國 {month.month} 月消費者物價（CPI）", "why": _before_fed("CPI", when.date())}
    bet = f"預測市場押年增 {mid:.1f}%" + (f"、核心月增 {core:.1f}%" if core is not None else "") if mid is not None else ""
    if mid is not None:
        known = {round(k, 1): p for k, p in rows}
        above, below = known.get(round(mid, 1)), known.get(round(mid - .1, 1))
        if above is not None and below is not None:
            hot, cool = data_watch._MOVES["prices"]
            item |= {"scenes": [(f"{mid + .1:.1f}% 以上", _odds(above), hot[1]), (f"{mid:.1f}%", _odds(below - above), "影響有限，回到原本的主線"),
                                (f"{mid - .1:.1f}% 以下", _odds(1 - below), cool[1])],
                     "bet": f"{mid:.1f}%", "watch": {"lo": round(mid, 1), "hi": round(mid, 1), "unit": "%", "series": "CPI y/y"}}
    return item | {"facts": "｜".join(x for x in (_last(upcoming, "CPI"), bet or "沒有可靠的市場預期") if x), "tail": ""}


def _revenue(day: dt.date) -> dict:
    row = REVENUE[day]
    low, high = f"{row['low']:,}", f"{row['high']:,}"
    return {"code": "TSMC", "short": "台積電營收", "title": f"台積電 {row['month']} 月營收", "why": row["why"], "tail": row["tail"],
            "facts": f"上次 {row['last']:,} 億元｜公司財測換算：{low}～{high} 億元",
            "scenes": [(f"高於 {high} 億", "", row["said"][0]), (f"{low}～{high} 億", "", row["said"][1]), (f"低於 {low} 億", "", row["said"][2])],
            "watch": {"lo": row["low"], "hi": row["high"], "unit": " 億元", "ym": row["ym"]}}


def events(get, today: dt.date, upcoming: list) -> list[dict]:
    """下週(到下個週日為止)有數字可以對的事,依時間排。"""
    out, end = [], today + dt.timedelta(days=7)
    makers = [(when, lambda when=when, make=make: make(get, when, upcoming)) for code, make in (("JOBS", _jobs), ("CPI", _cpi))
              for name, when in econ_dates._table() if name == code and today < when.date() <= end]
    makers += [(dt.datetime.combine(day, dt.time(13, 30), econ_dates._TPE), lambda day=day: _revenue(day)) for day in REVENUE if today < day <= end]
    for when, make in sorted(makers, key=lambda m: m[0]):
        try:
            out.append({**make(), "at": when.isoformat(), "date": when.date(), "time": f"{when:%H:%M}"})
        except Exception as exc:  # noqa: BLE001 - 少一件不影響其他件
            print(f"::warning::week_watch:{type(exc).__name__}", flush=True)
    return out


def item_html(item: dict) -> str:
    """一件事:數字一行、為什麼重要、三種結果。"""
    esc, small = htmllib.escape, f"font-size:13px;line-height:1.6;color:{SUB}"
    out = (f'<p style="font-size:17px;line-height:1.7;margin:0 0 8px;"><b>{_date(item["date"])}{item["time"]}　{esc(item["title"])}</b><br>'
           f'<span style="{small}">{esc(item["facts"])}</span><br>{esc(item["why"])}</p>')
    if item.get("scenes"):
        out += table(("結果", "代表什麼"), [(f"<b>{esc(a)}</b>" + (f'<div style="{small}">{p}</div>' if p else ""), f"<!--L-->{esc(text)}") for a, p, text in item["scenes"]],
                     "36%").replace("align=right", "align=left").replace("<!--L-->", "")
    return out + (f'<p style="{small};margin:0 0 20px;">{esc(item["tail"])}</p>' if item.get("tail") else "")


# ---------- 一週行事曆 ----------
def _named(row: dict) -> str:
    title = str(row.get("title") or "").replace("（台北時間）", "").replace("FOMC 會議紀要", "聯準會會議紀要")
    return econ_terms.annotate(title)


def _numbers(row: dict, item: dict | None) -> str:
    """右欄:上次多少、市場押多少;只放寫得下的。"""
    note = str(row.get("note") or "")
    found = re.finditer(r"(核心|存款利率)?\s*(新增|減少|月增|月減|年增|年減|季增年率)?\s*(-?[\d.]+)\s*(萬|%)", note.partition("前值")[2])
    # 市場押的是年增率,物價的上次也要拿年增率來比(外審 PR #147)
    hit = next((h for h in found if "CPI" not in (row.get("code"), (item or {}).get("code")) or str(h[2]).startswith("年")), None)
    out = []
    if hit:
        what = "" if hit[4] == "萬" else (hit[1] or "") + (hit[2] or "")
        out = [f"上次{what} {'−' if hit[2] == '減少' else ''}{hit[3]}{' ' if hit[4] == '萬' else ''}{hit[4]}".replace("-", "−")]
    if item and item["code"] == "TSMC":
        out = [f"上次 {item['facts'].split('上次 ')[1].split(' 億元')[0]} 億"]
    return "<br>".join(out + ([f"<b>市場押{'年增' if item['code'] == 'CPI' else ''} {item['bet']}</b>"] if item and item.get("bet") else []))


def week_rows(upcoming: list, today: dt.date) -> list:
    return [e for e in upcoming or [] if today < e["date"] <= today + dt.timedelta(days=7)]


#: 官方日程抓不到、只剩當週日曆時,哪一列才是同一個數字(月增、核心、失業率、ADP 都不是)
_OUTSIDE = {"JOBS": r"^\[USD\] Non-?Farm Employment", "CPI": r"^\[USD\] CPI y/y"}


def _item_of(row: dict, items: list) -> dict | None:
    return next((i for i in items if i["date"] == row["date"] and (row.get("code") == i["code"] or re.search(_OUTSIDE.get(i["code"], "$^"), str(row.get("title"))) or i["code"] == "TSMC" and "台積電" in str(row.get("title")) and "營收" in str(row.get("title")))), None)


def starred(row: dict, items: list, titles: list) -> bool:
    """下面有逐件說明的才加 ★:程式寫的那幾件,或模型的標題寫了同一天、而且這件事影響大。"""
    if _item_of(row, items):
        return True
    day = f"{row['date'].month}/{row['date'].day}"
    return row.get("impact") == "high" and any(re.match(rf"{day}(?!\d)", t) for t in titles)


def calendar(upcoming: list, items: list, titles: list, today: dt.date) -> str:
    """下週一到週日的圖;週末沒事就不列。沒有任何排定的事回空字串。"""
    rows = week_rows(upcoming, today)
    if not rows:
        return ""
    body, stars = "", []
    small = f"font-size:13px;line-height:1.5;color:{SUB}"
    for n in range(1, 8):
        day = today + dt.timedelta(days=n)
        mine = [r for r in rows if r["date"] == day]
        if not mine and day.weekday() >= 5:
            continue
        marks = [starred(r, items, titles) for r in mine]
        head = f"background:{NAVY};color:#ffffff" if any(marks) else "background:#edf3fa"
        for i, row in enumerate(mine or [{}]):
            top = f"border-top:{2 if not i and n == 1 else 1}px solid {NAVY if not i and n == 1 else LINE}"
            tint = ";background:#edf3fa" if mine and marks[i] else ""
            cell = (f'<td rowspan={len(mine) or 1} valign=top align=center width=15% style="{head};{top};padding:6px 0;font-weight:700;line-height:1.35">{_DAYS[day.weekday()]}'
                    f'<div style="font-size:13px;font-weight:400">{day.month}/{day.day}</div></td>') if not i else ""
            if not mine:
                body += f'<tr>{cell}<td colspan=2 valign=top style="{top};padding:6px 4px 6px 8px;color:{SUB}">沒有排定的大事</td></tr>'
                continue
            item = _item_of(row, items)
            if marks[i]:
                stars.append((day, item["short"] if item else re.sub(r"（[^（）]*）", "", _named(row)).strip()))
            name, number = htmllib.escape(_named(row)), _numbers(row, item)
            clock = str(row.get("time") or "")
            body += (f'<tr>{cell}<td valign=top{"" if number else " colspan=2"} style="{top}{tint};padding:6px 4px 6px 8px">{f"<b>★ {name}</b>" if marks[i] else name}'
                     + (f'<div style="{small}">{htmllib.escape(clock)}</div>' if clock else "") + "</td>"
                     + (f'<td valign=top align=right width=29% style="{top}{tint};padding:8px 6px 6px 0;font-size:13px;line-height:1.5">{number}</td>' if number else "") + "</tr>")
    return (f'<div style="margin:0 0 24px"><div style="margin:0 0 4px;line-height:1.5;font-weight:700;color:{NAVY}">{_title(stars)}</div>'
            f'<div style="margin:0 0 8px;{small}">{"★ 可能改變看法，後面逐件說明。" if stars else ""}台北時間</div>'
            '<table role=presentation cellpadding=0 cellspacing=0 style="width:100%;table-layout:fixed;border-collapse:collapse;font-size:16px;line-height:1.5">'
            f'<tr style="font-size:0;line-height:0"><td width=15%></td><td></td><td width=29%></td></tr>{body}</table></div>')


def _title(stars: list) -> str:
    names = list(dict.fromkeys(name for _, name in stars))
    if not names:
        return "下週沒有會改變看法的大事"
    days = {d for d, _ in stars}
    if len(days) == 1:
        day = days.pop()
        return f"{_date(day)}最重要：{'、'.join(map(htmllib.escape, names[:3]))}"
    return f"下週看 {len(names)} 件：{'、'.join(map(htmllib.escape, names[:4]))}"


def later(upcoming: list, today: dt.date) -> str:
    """第二、三週只留重要日子一行。"""
    rows = [e for e in upcoming or [] if today + dt.timedelta(days=7) < e["date"] and (e.get("impact") == "high" or "休市" in str(e.get("title")) or "法說" in str(e.get("title")))]
    if not rows:
        return ""
    days: dict = {}
    for row in rows[:8]:
        days.setdefault(row["date"], []).append(htmllib.escape(_named(row)))          # 同一天只寫一次日期
    said = "；".join(f"{d.month}/{d.day} {'、'.join(names)}" for d, names in days.items())
    return f"<p><b>之後兩週</b>：{said}。</p>"


# ---------- 對答案 ----------
def _found(row: dict, get) -> float | None:
    if row.get("ym"):
        rows = get(official_numbers.SOURCES[0][1], timeout=30, headers=official_numbers._HEADERS).json()
        mine = next((official_numbers._revenue(r) for r in rows if str(official_numbers._field(r, "公司代號") or r.get("公司代號")).strip() == "2330"), {})
        return round(mine["rev"]) if mine.get("rev") and mine.get("ym") == row["ym"] else None      # 和信上的門檻一樣取整數
    return data_watch._actual(data_watch._known("[USD] " + row["series"]), dt.datetime.fromisoformat(row["at"]), get)


def _shown(value: float, unit: str) -> str:
    return (f"{value:,.0f}" if "億" in unit else f"{value:.1f}").replace("-", "−") + unit


def settle(ledger: list, now: dt.datetime, get) -> tuple[list, list]:
    """(對出來的 [(事件, 當時的範圍, 實際, 判定)], 還要等的)。"""
    done, left = [], []
    for row in ledger:
        if not isinstance(row, dict) or "lo" not in row:
            continue
        when = dt.datetime.fromisoformat(row["at"])
        value = None
        if when <= now:
            try:
                value = _found(row, get)
            except Exception as exc:  # noqa: BLE001 - 查不到就下週再對
                print(f"::warning::week_watch_settle:{type(exc).__name__}", flush=True)
        if value is None:
            if now - when <= dt.timedelta(days=KEEP_DAYS):
                left.append(row)
                if when <= now:
                    done.append((f"{when.month}/{when.day} {row['title']}", "", "還沒更新", "官方資料下週再對"))
            continue
        lo, hi, unit = row["lo"], row["hi"], row["unit"]
        limits = _shown(lo, unit) if lo == hi else f"{_shown(lo, unit).removesuffix(unit)}～{_shown(hi, unit)}"
        verdict = "高於範圍" if value > hi else "低於範圍" if value < lo else "在範圍內"
        done.append((f"{when.month}/{when.day} {row['title']}", limits, _shown(value, unit), verdict.replace("範圍", "當時押的") if lo == hi and value != lo else "符合" if lo == hi else verdict))
    return done, left


def answers(done: list) -> str:
    if not done:
        return ""
    esc = htmllib.escape
    known = [d[3] for d in done if d[1]]
    title = "上次說要看的事" + (f"：{len(known)} 件有結果" if known else "")
    body = [(esc(a) + (f'<div style="font-size:13px;color:{SUB};">當時：{esc(b)}</div>' if b else ""), f"<b>{esc(c)}</b><div style=\"font-size:13px;color:{SUB};\">{esc(d)}</div>") for a, b, c, d in done]
    return f"<h3>{title}</h3>" + table(("事件", "實際"), body, "62%")


# ---------- 帳本 ----------
def load_open(path) -> list:
    """沒有檔案是空的;讀不動就拋出,由呼叫端略過而且不存檔。"""
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("week_watch ledger is not a list")
    return rows


def record(left: list, items: list, texts: list, today: dt.date) -> list:
    """`texts`:模型寫的 [(標題, 內文)],沒有數字可以對,只存給下一次的回顧。同一個週日重跑時,同一件只留最新的。"""
    new = [{"code": i["code"], "title": i["title"], "at": i["at"], "written": str(today), **i["watch"]} for i in items if i.get("watch")]
    return [*(r for r in left if (r["title"], r["at"]) not in {(n["title"], n["at"]) for n in new}), *new,
            *({"title": t[:60], "text": b[:200], "written": str(today)} for t, b in texts if t.strip())]       # 沒有標題的交代不了,不存


def promised(ledger: list, today: dt.date) -> list[str]:
    """上週日寫的、沒有數字可以對的事,給這週的回顧交代。"""
    return [f"{r['title']}：{r.get('text', '')}" for r in ledger if isinstance(r, dict) and "lo" not in r and r.get("title")
            and 0 < (today - dt.date.fromisoformat(str(r.get("written")))).days <= 8]
