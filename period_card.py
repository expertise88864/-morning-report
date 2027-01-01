"""週日的「本週成績單」與 1/1 的「年終檢討」(2026-12-27 使用者同意)。

數字全部由程式算:收盤用跨市場表同一批日線,法人用證交所的週、月合計,自家預測與判斷用歷史紀錄。
不經過模型、不進計分;哪一項抓不到就少哪一列。網路存取由呼叫端注入。
"""
from __future__ import annotations

import csv
import datetime as dt
import html as htmllib
import io
import re
import sys
import time

import call_ledger
import forecast_review
import tw_holidays
from brief_theme import SUB
from econ_dates import FRED
from market_table import _cell, _under, change, fetch, table

TWSE = "https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json"
#: 年終檢討的列:(鍵, 顯示名, 小數位, 是否為利率)
ROWS = (("TAIEX", "加權指數", 2, False), ("2330", "台積電", 0, False), ("0050", "0050", 2, False), ("GSPC", "標普 500", 0, False),
        ("NDX", "那斯達克 100", 0, False), ("SOX", "費半", 0, False), ("10Y", "美債 10 年期", 2, True), ("USDTWD", "美元兌台幣", 2, False),
        ("WTI", "西德州原油", 2, False), ("GOLD", "黃金", 0, False))
#: 週日成績單抓到的收盤,同一班寫回顧時核對判斷用,不重抓。
_SEEN: dict = {}
#: 今年漲跌最大的幾天當時的原因。只收已對過兩個來源的;沒有的只印數字。
CAUSES = {
    "2026-07-17": "美股科技股重挫、美伊衝突升溫，市場擔心 AI 股估值過高；點數創史上最大跌點。",
    "2026-07-31": "費半前一晚漲約 8%，南韓股市強彈，台積電漲停；點數是當時史上最大漲點。",
    "2026-11-20": "美股 AI 股先跌，市場質疑 AI 投資能不能回本；當週共跌 7,642 點，是史上最大單週跌點。",
    "2026-11-24": "輝達董事會讓辭職 11 天的執行長黃仁勳復職，輝達一天漲 31%，台積電 ADR 漲 14%。",
}


def _short(day: str) -> str:
    return f"{int(day[5:7])}/{int(day[8:10])}"


def _split(rows: list | None, start: str, end: str) -> tuple:
    """(期初前一個收盤, 期間內的 `[(日期, 收盤)]`)。"""
    before = [r for r in rows or [] if r[0] < start]
    return (before[-1][1] if before else None), [r for r in rows or [] if start <= r[0] <= end]


def _change(new: float, old: float, rate: bool) -> str:
    return _cell(change((new, old), rate), rate)


def _body(closes: dict, start: str, end: str, cells) -> list:
    out = []
    for key, name, digits, rate in ROWS:
        base, inside = _split(closes.get(key), start, end)
        if base and inside:
            out.append((htmllib.escape(name), *cells(key, base, inside, digits, rate)))
    return out


def _para(text: str) -> str:
    return f'<div style="font-size:17px;line-height:1.7;margin:14px 0 0;">{text}</div>'


def _net(name: str, value: float) -> str:
    amount = f"{abs(value) / 10000:,.2f} 兆元" if abs(value) >= 10000 else f"{abs(value):,.0f} 億元"
    return f"{name}{'買' if value > 0 else '賣'}超 {amount}"


def _flow(get, query: str, start: str, end: str) -> dict:
    """證交所三大法人買賣超合計(億元);標題寫的期間要落在 `start`~`end`,各項加總要等於合計。"""
    data = get(f"{TWSE}&{query}", timeout=15, headers={"User-Agent": "Mozilla/5.0"}).json()
    found = re.findall(r"(\d{3})年(\d\d)月(\d\d)日", str(data.get("title") or ""))
    days = [f"{int(y) + 1911}-{m}-{d}" for y, m, d in found]
    if data.get("stat") != "OK" or not days or not all(start <= d <= end for d in days):
        return {}
    net = {str(r[0]): float(str(r[-1]).replace(",", "")) / 1e8 for r in data["data"]}
    out = {"外資": next(v for k, v in net.items() if k.startswith("外資及陸資")), "投信": net["投信"]}
    dealers = sum(v for k, v in net.items() if k.startswith("自營商"))
    return {**out, "合計": net["合計"]} if abs(sum(out.values()) + dealers - net["合計"]) < 1 else {}


def week_flow(get, monday: dt.date) -> dict:
    try:
        return _flow(get, f"type=week&weekDate={monday:%Y%m%d}", str(monday), str(monday + dt.timedelta(days=6)))
    except Exception as exc:  # noqa: BLE001 - 少一句不可讓信斷
        print(f"[period] 週法人合計失敗: {type(exc).__name__}", file=sys.stderr)
        return {}


def year_facts(get, year: int, pause=time.sleep) -> dict:
    """全年法人合計(十二個月都要拿到才算)與年初、年底的美國 2 年期利率。"""
    out: dict = {}
    try:
        total = {"外資": 0.0, "投信": 0.0}
        for month in range(1, 13):
            part = _flow(get, f"type=month&monthDate={year}{month:02d}01", f"{year}-{month:02d}-01", f"{year}-{month:02d}-31")
            total = {k: total[k] + part[k] for k in total}
            pause(2)      # 證交所短時間查太多次會擋,連帶影響同一班的其他抓取
        out["flow"] = total
    except Exception as exc:  # noqa: BLE001
        print(f"[period] 全年法人合計失敗: {type(exc).__name__}", file=sys.stderr)
    try:
        text = get(f"{FRED}?id=DGS2&cosd={year - 1}-12-15&coed={year}-12-31", timeout=15).text
        rows = [(r[0], float(r[1])) for r in list(csv.reader(io.StringIO(text)))[1:] if len(r) > 1 and r[1] not in ("", ".")]
        base, inside = _split(rows, f"{year}-01-01", f"{year}-12-31")
        if base and inside and inside[-1][0] >= f"{year}-12-20":
            out["two"] = [base, *inside[-1]]
    except Exception as exc:  # noqa: BLE001
        print(f"[period] 美國 2 年期利率失敗: {type(exc).__name__}", file=sys.stderr)
    return out


def _opens(history: list | None, start: str, end: str) -> dict:
    """{名稱: {日期: (預估, 實際開盤, 昨收)}};三個數字都有而且合理的那幾天。"""
    out: dict = {}
    for name, (pred_key, open_key, prev_key) in forecast_review.FIELDS.items():
        for r in history or []:
            day = str((r or {}).get("target_session_date") or "")[:10]
            pred, prev = forecast_review._number(r.get(pred_key)), forecast_review._number(r.get(prev_key))
            actual = forecast_review.index_open.actual(r) if open_key == forecast_review.index_open.FIELD else forecast_review._number(r.get(open_key))
            if start <= day <= end and pred and actual and prev and forecast_review._near(pred, actual) and forecast_review._near(prev, actual):
                out.setdefault(name, {})[day] = (pred, actual, prev)
    return out


def lean(history: list | None, start: str, end: str) -> str:
    """這週的開盤預估偏高還是偏低;方向由程式寫,撰稿模型曾經寫反(12-13 實信)。"""
    days = _opens(history, start, end).get("加權指數") or {}
    if len(days) < 2:
        return ""
    gap = sum(actual / pred - 1 for pred, actual, _ in days.values()) / len(days) * 100
    if abs(gap) < .1:
        return "這週的預估沒有明顯偏高或偏低。"
    return f"這週的預估偏{'低' if gap > 0 else '高'}：加權實際開盤平均比預估{'高' if gap > 0 else '低'} {abs(gap):.1f}%。"


def _accuracy(history: list | None, start: str, end: str, least: int, title: str, dated: bool = False) -> str:
    """開盤預估的平均誤差,和「直接拿昨收當答案」比。`dated`:寫出從哪一天算起。"""
    parts, began = [], []
    for name, found in _opens(history, start, end).items():
        days = {day: (abs(pred / actual - 1) * 100, abs(prev / actual - 1) * 100) for day, (pred, actual, prev) in found.items()}
        if len(days) >= least:
            ours, naive = (sum(v[i] for v in days.values()) / len(days) for i in (0, 1))
            parts.append((name, len(days), ours, naive))
            began.append(min(days))
    if not parts:
        return ""
    counts = {n for _, n, _, _ in parts}
    lost = [name for name, _, ours, naive in parts if ours >= naive]
    since = f"{_short(min(began))} 起，" if dated else ""
    note = f"平均差多少，{since}{min(counts)}{'' if len(counts) == 1 else f'～{max(counts)}'} 個交易日" + (f"；{'、'.join(lost)}沒有贏過昨收" if lost else "") + ("；加權對的是 09:01 的指數" if any(name == "加權指數" for name, *_ in parts) else "")
    return (f'<h3>{title}</h3><div style="font-size:13px;line-height:1.6;color:{SUB};margin:0 0 6px;">{note}</div>'
            + table(("", "我們的預估", "直接用昨收"), [(name, f"{ours:.2f}%", f"{naive:.2f}%") for name, _, ours, naive in parts], "34%"))


def _judged(history: list | None, closes: dict, monday: str, sunday: str) -> list:
    """這週信上寫下的判斷各自的結果;同一條只算寫下的那天。"""
    seen, judged = set(), []
    for r in history or []:
        for c in (r or {}).get("calls") or []:
            key = (c.get("on"), c.get("t")) if isinstance(c, dict) else None
            if key and c.get("t") and monday <= str(c.get("on")) < sunday and key not in seen:
                seen.add(key)
                # 這個市場的收盤沒抓到就是不知道,不能說成「還沒到期」(外審 PR #130)
                blind = "lv" in c and not closes.get(c.get("m"))
                judged.append({**c, **({"status": "unknown"} if blind else call_ledger._judge(c, {"MARKET_HISTORY": closes}, sunday))})
    return judged


def spoken(history: list | None, day: dt.date) -> list[str]:
    """給週日撰稿看:這週寫下的判斷與程式核對的結果(收盤價用成績單那一份;沒抓到收盤就不給判斷),再加預估的方向。"""
    monday = day - dt.timedelta(days=day.weekday())
    said = [f"{_short(c['on'])}說「{c['t']}」→ {call_ledger._outcome(c)}" for c in _judged(history, _SEEN, str(monday), str(day))
            if c["status"] != "unknown"] if _SEEN else []
    leaning = lean(history, str(monday), str(day))
    return said + ([f"開盤預估的方向（程式算的，不可改寫）：{leaning}"] if leaning else [])


def _calls(history: list | None, closes: dict, monday: str, sunday: str) -> str:
    judged = _judged(history, closes, monday, sunday)
    if not judged:
        return ""
    count = {s: sum(c["status"] == s for c in judged) for s in ("wrong", "held", "open", "event", "unknown")}
    text = _para(f"<b>這週寫下的 {len(judged)} 條判斷</b>：看錯 {count['wrong']} 條，到期沒有看錯 {count['held']} 條，還沒到期 {count['open']} 條"
                 + (f"，{count['event']} 條要看事件" if count["event"] else "")
                 + (f"，{count['unknown']} 條沒有收盤價可以核對" if count["unknown"] else "") + "。")
    for c in [c for c in judged if c["status"] == "wrong"][:3]:
        text += _para(f"看錯：{_short(c['on'])}說「{htmllib.escape(c['t'])}」。{htmllib.escape(call_ledger._outcome(c))}")
    return text


def card(history: list | None, sunday: dt.date, said: str = "") -> str:
    """本週成績單:判斷對錯與開盤預估準不準。行情表與法人搬到「一週總覽」(2026-12-28 使用者同意)。`said` 是模型寫的原因。"""
    monday = sunday - dt.timedelta(days=sunday.weekday())
    start, end = str(monday), str(sunday)
    leaning = lean(history, start, end)
    body = ((_calls(history, _SEEN, start, end) if _SEEN else "") + _accuracy(history, start, end, 2, "這週的開盤預估準不準")
            + (_para(leaning) if leaning else "") + said)
    return f"<h2>本週成績單</h2>{body}" if body else ""


def closes() -> dict:
    """本週成績單抓到的收盤;沒抓到是空的。"""
    return dict(_SEEN)


def load(yf) -> dict:
    """週日信用:現抓行情。"""
    keep(fetch(yf))
    return closes()


def keep(rows: dict) -> None:
    _SEEN.clear()
    _SEEN.update(rows)


def _official(quotes: dict, tsmc: float | None) -> dict:
    """台積電、0050 的最後一天改用信頭那個證交所收盤:日線可能還停在前一天(2027-01-01 把 0050 的 12/30 收盤 91.50 寫成年底,應為 90.90)。"""
    closes, day = dict(quotes.get("MARKET_HISTORY") or {}), str(quotes.get("LAST_TRADING_SESSION") or "")[:10]
    for key, value in (("0050", (quotes.get("TW0050_PRED") or {}).get("last")), ("2330", tsmc)):
        rows = closes.get(key)
        if not rows or not day:
            continue
        if value:
            closes[key] = [r for r in rows if r[0] < day] + [(day, float(value))]
        elif rows[-1][0] < day:
            del closes[key]                     # 不知道最後一天收多少:少一列,不拿前一天的當年底
    return closes


def new_year(quotes: dict, day: str, tsmc: float | None = None) -> str:
    """平日信用:不是 1/1 就什麼都不印。"""
    today = dt.date.fromisoformat(day)
    return year_end(_official(quotes, tsmc), quotes.get("YEAR_FACTS") or {}, quotes.get("HISTORY"), today.year - 1) if is_year_end(today) else ""


def is_year_end(day: dt.date) -> bool:
    """1/1 的信同時拿得到台股與美股的全年收盤,當天又休市。"""
    return (day.month, day.day) == (1, 1)


def _last_session(year: int) -> str:
    day = dt.date(year, 12, 31)
    while day.weekday() >= 5 or day.isoformat() in tw_holidays.CLOSED:
        day -= dt.timedelta(days=1)
    return str(day)


def _fall(rows: list) -> tuple:
    """最大跌幅:(跌幅%, 高點, 低點)。"""
    peak, worst = rows[0], (0.0, rows[0], rows[0])
    for row in rows:
        peak = row if row[1] > peak[1] else peak
        drop = (row[1] / peak[1] - 1) * 100
        worst = (drop, peak, row) if drop < worst[0] else worst
    return worst


def year_end(closes: dict, facts: dict, history: list | None, year: int) -> str:
    """年終檢討;台股最後一個交易日的收盤還沒進來就整段不寫。"""
    start, end = f"{year}-01-01", f"{year}-12-31"
    base, days = _split(closes.get("TAIEX"), start, end)
    if not base or len(days) < 200 or days[-1][0] != _last_session(year):
        print(f"::warning::[period] 年終檢討略過:加權收盤只到 {days[-1][0] if days else '無'}", flush=True)
        return ""

    def cells(key, old, inside, digits, rate):
        high, low = max(inside, key=lambda r: r[1]), min(inside, key=lambda r: r[1])
        unit, digits = "%" if rate else "", 0 if old >= 1000 else digits
        return (f"{inside[-1][1]:,.{digits}f}{unit}" + _under(f"{old:,.{digits}f}{unit}"), _change(inside[-1][1], old, rate),
                f"{high[1]:,.{digits}f}{unit}" + _under(_short(high[0])), f"{low[1]:,.{digits}f}{unit}" + _under(_short(low[0])))

    drop, peak, trough = _fall(days)
    pairs = list(zip([(None, base), *days], days))
    moves = {b[0]: (b[1] / a[1] - 1) * 100 for a, b in pairs}
    points = {b[0]: b[1] - a[1] for a, b in pairs}
    big = sum(abs(m) > 2 for m in moves.values())
    high = max(days, key=lambda r: r[1])
    lead = (f"加權指數全年{'漲' if days[-1][1] > base else '跌'} {abs(days[-1][1] / base - 1) * 100:.1f}%。{_short(high[0])} 收在最高的 {high[1]:,.0f} 點時，"
            f"比去年底高 {(high[1] / base - 1) * 100:.0f}%；從 {_short(peak[0])} 到 {_short(trough[0])} 最多跌掉 {-drop:.1f}%。")
    swing = f"<b>{big} 天</b>：{len(days)} 個交易日裡，加權單日漲跌超過 2% 的天數，平均每 {len(days) / big:.1f} 個交易日就有一次。" if big else ""
    flow, two, ten = facts.get("flow") or {}, facts.get("two"), _split(closes.get("10Y"), start, end)
    money = "全年法人：" + "，".join(_net(k, v) for k, v in flow.items()) + "。" if flow else ""
    rates = ""
    same = [v for d, v in ten[1] if two and d == two[1]]       # 兩個利率要用同一天的,差距才有意義
    if same and ten[0]:
        rates = (f"到 {_short(two[1])}，美國 2 年期利率從 {two[0]:.2f}% 到 {two[2]:.2f}%，10 年期從 {ten[0]:.2f}% 到 {same[0]:.2f}%；"
                 f"兩者的差距從 {ten[0] - two[0]:.2f} 變成 {same[0] - two[2]:.2f} 個百分點。")
    order = sorted(moves, key=lambda d: moves[d])
    largest = "".join(_para(f"<b>{_short(d)}　{moves[d]:+.2f}%（{points[d]:+,.0f} 點）</b>" + (f"<br>{CAUSES[d]}" if d in CAUSES else ""))
                      for d in sorted([*order[:2], *order[-2:]]))
    ours = _accuracy(history, start, end, 20, "我們自己的開盤預估準不準", dated=True)
    return (f"<h2>{year} 年終檢討</h2>" + _para(lead)
            + '<div style="height:14px;"></div>' + table(("", "年底<br>去年底", "全年", "最高", "最低"), _body(closes, start, end, cells), "24%")
            + "".join(_para(t) for t in (swing, money, rates) if t)
            + '<h3>漲跌最大的四天</h3>' + largest + ours)
