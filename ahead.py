"""接下來的日子:未來三週的行事曆(2026-12-25 使用者選定的閱讀樣張)。

來源:七天內的經濟數據與財報、下週以後的官方數據日程(econ_dates)、規則式日期(FOMC、結算、三巫)、台股與美股休市日、
台積電法說,以及新聞裡寫明的日期。最後一種由模型挑選,但日期要在它引用的那則新聞裡找得到才留。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re

from brief_theme import NAVY, SUB
from market_table import table

DAYS, MAX_ROWS = 21, 20
FORMAT = ("- 新聞裡寫明日期、而且落在未來三週內的重要事件(法案期限、開庭、法說、選舉、制度上路),最多 4 件,每件一行:"
          "「- 日子｜2027-01-27｜事件（25 字內）｜[媒體名][N12]」。日期照新聞寫的,新聞沒寫日期就不列;"
          "行事曆清單、休市日與台積電法說會由程式排,不必寫。")
_ROW = re.compile(r"^\s*(?:[-*•]\s+)?\**日子\**\s*[｜|]\s*(\d{4}-\d{2}-\d{2})\s*[｜|]\s*([^｜|\n]+?)\s*(?:[｜|]\s*(.*))?$")
_ID = re.compile(r"\[(N\d{1,4})\]")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
#: 台積電正式公告過的法說日期;其餘是依往例推估。
_CONFIRMED = {"2027-01-14"}
#: 官方公告寫明的到期日(查證過才加;過期自然不再出現)。中國商務部 2026 年第 58 號公告:2025 年 10 月的稀土管制暫停到 2027/1/10。
#: 美中休兵 12/23 宣布延到 2027/7/10,但 12/28 查證時,這兩項都還沒看到延長的正式公告。
_DEADLINES = ({"date": dt.date(2027, 1, 8), "time": "13:30", "title": "台積電 12 月營收", "impact": "high",      # 公司投資人行事曆(2026-12-28 抄錄)
               "note": "第四季最後一個月，對照公司財測"},
              {"date": dt.date(2027, 1, 10), "title": "中國暫停稀土管制到期", "impact": "high",
               "note": "美中休兵已延到 7/10；這一項有沒有跟著延，還沒看到正式公告"},
              {"date": dt.date(2027, 1, 10), "title": "美國暫停關係企業管制規則到期", "impact": "high",
               "note": "持股五成以上的子公司也納入管制；有沒有續停，還沒看到正式公告"})


def _mentions(text: str, day: dt.date) -> bool:
    """這則新聞有沒有寫到這一天。只寫「28 日」時要同月才算,由發布月份判斷不了就不收。"""
    en = _MONTHS[day.month - 1]
    return bool(re.search(rf"(?<!\d){day.month}\s*月\s*{day.day}\s*[日號]|(?<![\d/]){day.month}/{day.day}(?![\d/])"
                          rf"|{day.isoformat()}|\b{en}[a-z]*\.?\s+{day.day}\b(?!,?\s*\d{{3}}\b)|\b{day.day}\s+{en}", text))


def verify(text: str, lookup) -> str:
    """拿掉日期在引用新聞裡找不到的「日子」。要在編號換成連結之前做;失敗就整批拿掉。"""
    out = []
    for line in str(text or "").split("\n"):
        row = _ROW.match(line)
        if row:
            try:
                day = dt.date.fromisoformat(row[1])
                items = [lookup(i) or {} for i in _ID.findall(line)]
                if not any(_mentions(" ".join(str(n.get(k) or "") for k in ("title", "summary", "excerpt", "fulltext")), day)
                           for n in items):
                    print("[ahead] 新聞裡找不到這個日期,略過 1 件", flush=True)
                    continue
            except (ValueError, AttributeError, TypeError):
                continue
        out.append(line)
    return "\n".join(out)


def take(text: str) -> tuple[str, list[dict]]:
    """抽出「日子」各行,回 (其餘文字, 事件)。"""
    left, events = [], []
    for line in str(text or "").split("\n"):
        row = _ROW.match(line)
        if not row:
            left.append(line)
            continue
        try:
            events.append({"date": dt.date.fromisoformat(row[1]), "title": re.sub(r"\[[^\]]*\](?:\([^)]*\))?|\*", "", row[2]).strip(), "note": ""})
        except ValueError:
            continue
    return "\n".join(left), events


def _closures(start: dt.date, end: dt.date, names: dict, us_closed) -> list[dict]:
    """休市日;相同名稱的連續日子(春節)合成一列。"""
    rows: list[dict] = []
    day = start
    # 休市跨過視窗尾端(春節)時往後看完,才不會把結束日寫早
    while day <= end or rows and (day - rows[-1].get("until", rows[-1]["date"])).days <= 3:
        taiwan, us = names.get(day.isoformat()), us_closed(day)
        if day.weekday() < 5 and (taiwan or us):
            who = "台股與美股休市" if taiwan and us else "台股休市" if taiwan else "美股休市"
            name = str(taiwan or "")
            title = who + (f"（{name}）" if name and "交易" not in name else "")
            last = rows[-1] if rows else None
            if last and day > end and last["title"] != title:
                break
            if last and last["title"] == title and (day - last.get("until", last["date"])).days <= 3:
                last["until"] = day
            else:
                rows.append({"date": day, "title": title, "note": ""})
        day += dt.timedelta(days=1)
    return rows


def _rebalance(start: dt.date, end: dt.date) -> list[dict]:
    """臺灣50 等指數的季度調整:3、6、9、12 月第三個週五收盤。2022 年起 19 次,當天成交值都高於前五日平均。"""
    days = (dt.date(year, month, 15) for year in {start.year, end.year} for month in (3, 6, 9, 12))
    fridays = (d + dt.timedelta(days=(4 - d.weekday()) % 7) for d in days)
    return [{"date": d, "title": "臺灣50 等指數季度調整", "time": "13:30", "impact": "medium",
             "note": "收盤前最後一盤成交量通常會暴增，不代表買賣特別熱絡"} for d in fridays if start <= d <= end]


def _day(value) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _named(title: str) -> str:
    """註解過的名稱(後面已附英文)不再註解一次;美股財報把代號換成公司名。"""
    import econ_terms
    from guidance import COMPANIES
    title = re.sub(r"^([A-Z]+)(?= 財報)", lambda m: COMPANIES[m[1]][0] if m[1] in COMPANIES else m[1], title)
    return title if re.search(r"（[A-Za-z &]+）", title) else econ_terms.annotate(title)


def waiting(items: list[dict], now: dt.datetime, most: int = 3) -> str:
    """先看這裡最後的「今天要等的」:到明天清晨六點為止、有公布時刻的大事;沒有就不出現。"""
    until, out = now + dt.timedelta(days=1), []
    for row in items:
        clock = re.match(r"(\d{1,2}):(\d{2})$", str(row.get("time") or ""))
        if not clock or row.get("impact") != "high":
            continue
        at = dt.datetime.combine(row["date"], dt.time(int(clock[1]), int(clock[2])), now.tzinfo)
        name = _named(re.sub(r"^\[USD\]\s*", "美國 ", str(row.get("title") or "")).replace("（台北時間）", ""))
        if now < at < until:
            out.append((at, ("明天 " if at.date() > now.date() else "") + f"{at:%H:%M}", name))
    kept: dict = {}
    for _, clock_text, name in sorted(out):      # 同一個時刻的併成一列(非農、失業率、時薪都是 21:30)
        kept.setdefault(clock_text, []).append(name)
    lines = "".join(f'<tr valign="top"><td style="white-space:nowrap;font-weight:700;color:{NAVY};padding:0;">{clock_text}</td>'
                    f'<td style="padding:0 0 6px 12px;">{htmllib.escape("、".join(names))}</td></tr>' for clock_text, names in list(kept.items())[:most])
    return (f'<div style="font-size:17px;font-weight:700;color:{NAVY};margin:24px 0 8px;">今天要等的</div>'
            f'<table role="presentation" data-mobile-layout="table" style="font-size:17px;line-height:1.7;width:100%;">{lines}</table>' if lines else "")


def _label(row: dict) -> str:
    def one(day: dt.date) -> str:
        return f"{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"
    return one(row["date"]) + (f"<br>到 {one(row['until'])}" if row.get("until") else "")


def rows(today: dt.date, events: list, dated: list, names: dict, us_closed, tsmc: list) -> list[dict]:
    end = today + dt.timedelta(days=DAYS)
    pool: list[dict] = []
    for text in tsmc:         # 同一天新聞也寫到法說時留這一列
        day = _day(text)
        if day:
            pool.append({"date": day, "title": "台積電法說會", "impact": "high", **({"time": "14:00"} if text in _CONFIRMED else {}),
                         "note": "" if text in _CONFIRMED else "依往例推估，正式日期以公司公告為準"})
    calls = {r["date"] for r in pool}
    pool += [dict(e, date=_day(e.get("date"))) for e in [*(events or []), *(dated or [])] if isinstance(e, dict)
             and not ("法說" in str(e.get("title")) and _day(e.get("date")) in calls)]
    pool += [*_DEADLINES, *_rebalance(today, end)]
    pool += _closures(today + dt.timedelta(days=1), end, names, us_closed)
    out: list[dict] = []
    for row in sorted((r for r in pool if r["date"] and today <= r["date"] <= end),
                      key=lambda r: (r["date"], str(r.get("time") or ""))):
        # 新聞也寫了台積電法說:同一天只留程式排的那一列
        if any(o["date"] == row["date"] and ("法說" in o["title"] and "法說" in row["title"] or o["title"] == row["title"]) for o in out):
            continue
        out.append(row)
    if len(out) > MAX_ROWS:       # 太多時先拿掉影響較小、日期較遠的;休市日與高衝擊事件留著
        minor = [r for r in out if r.get("impact") not in (None, "high")]
        out = [r for r in out if r not in minor[-(len(out) - MAX_ROWS):]][:MAX_ROWS]
    return out


def render(items: list[dict]) -> str:
    """`title`、`note` 是外部文字,這裡跳脫。"""
    import econ_terms
    body = []
    for row in items:
        title = econ_terms.annotate(str(row.get("title") or "").replace("（台北時間）", "").replace("FOMC 會議紀要", "聯準會會議紀要"))
        why = econ_terms.explain(str(row.get("title") or ""))   # 這是什麼數據、看什麼(2026-08-27 使用者)
        note = "　".join(x for x in (str(row.get("time") or ""), econ_terms.annotate(str(row.get("note") or "")), why) if x)
        small = f'<div style="font-size:13px;line-height:1.6;color:{SUB};">{htmllib.escape(note)}</div>' if note else ""
        body.append((f"<b>{_label(row)}</b>", f"<!--L-->{htmllib.escape(title)}{small}"))
    if not body:
        return ""
    return ("<h2>接下來的日子</h2>"
            f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin:-8px 0 6px;">未來三週，台北時間；美國數據附前值，當週的另附預期值</div>'
            + table(("日期", "事件"), body, "31%").replace("align=right", "align=left").replace("<!--L-->", ""))
