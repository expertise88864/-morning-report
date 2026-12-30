"""週日的「一週總覽」:發生什麼、幅度算不算大、誰造成的、錢往哪裡走(2026-12-28 使用者看過整封樣張同意)。

數字全部由程式用收盤價算;「這週推動市場的事」由模型寫、`week_checks` 核對過才放。
收盤用跨市場表那一批日線,台股改用證交所官方數字。起點一定是上週最後一個交易日,那天的收盤沒抓到就印「—」,不拿前一天頂替。
信裡寫的是表格與句子,寄出那一刻 `mail_figures` 才把同名的幾段換成圖;圖放不進去時原文還在。不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import statistics

import tw_holidays
import week_data
import week_figures as fig
from brief_theme import SUB
from mail_figures import _signed
from market_table import change, table

#: (鍵, 顯示名, 小數位, 是否為利率)
STOCKS = (("TAIEX", "加權指數", 2, False), ("2330", "台積電", 0, False), ("0050", "0050", 2, False), ("GSPC", "標普 500", 0, False),
          ("NDX", "那斯達克 100", 0, False), ("SOX", "費半", 0, False))
OTHERS = (("10Y", "美債 10 年期", 2, True), ("USDTWD", "美元兌台幣", 2, False), ("WTI", "西德州原油", 2, False), ("GOLD", "黃金", 0, False))
_TAIWAN = {"TAIEX", "2330", "0050", "USDTWD"}
#: 段內小標;`mail_figures` 用它找到要換成圖的那一段
PARTS = {"stocks": "股市這一週", "daily": "加權每天的漲跌", "sectors": "各類股讓加權漲跌幾點", "others": "利率、匯率、油金"}


def short(day) -> str:
    return f"{int(str(day)[5:7])}/{int(str(day)[8:10])}"


def _weekday(day: str) -> str:
    return "一二三四五六日"[dt.date.fromisoformat(day).weekday()]


def pct(value: float, digits: int = 1) -> str:
    return f"{_signed(value, digits)}%"


def _way(value: float, digits: int = 1) -> str:
    """「漲 1.8%」「跌 4.4%」「持平」。"""
    return "持平" if not round(value, digits) else f"{'漲' if value > 0 else '跌'} {abs(value):.{digits}f}%"


def edges(monday: dt.date, closed) -> tuple:
    """(上週最後一個交易日, 這週最後一個交易日);`closed(日期)` 是那個市場有沒有休市。"""
    days = [monday + dt.timedelta(days=n) for n in range(4, -1, -1)]
    last = next((d for d in days if not closed(d)), None)
    base = next(d for d in (monday - dt.timedelta(days=n) for n in range(1, 21)) if not closed(d))
    return str(base), str(last) if last else ""


def official(closes: dict, week: dict) -> dict:
    """台股改用證交所數字:日線來源偶爾漏一天,一週與每天的漲跌都會錯。"""
    out = dict(closes)
    if not week:
        return out
    known = {"TAIEX": [(d, v[0]) for d, v in (week["prev_days"] | week["days"]).items()], **(week.get("prices") or {})}
    for key, rows in known.items():
        out[key] = sorted((dict(out.get(key) or []) | dict(rows)).items())
    return out


def measure(rows: list, base: str, last: str, year: int, rate: bool) -> dict:
    """一週、今年的變化與一年位置。這週最後一天沒有收盤回 {};上週基準日沒有收盤時 `week` 是 None。"""
    rows = [r for r in rows if r[0] <= last and dt.date.fromisoformat(r[0]).weekday() < 5]      # 匯率有週六的報價
    known = dict(rows)
    if last not in known or len(rows) < 30:
        return {}
    old = [v for d, v in rows if d < f"{year}-01-01"]
    end = [v for d, v in rows if d <= f"{year}-12-31"][-1]                  # 跨年那一週:那一年的漲跌算到年底為止
    span = [v for d, v in rows if d > str(dt.date.fromisoformat(last) - dt.timedelta(days=365))]
    low, high = min(span), max(span)
    return {"close": known[last], "week": change((known[last], known[base]), rate) if base in known else None,
            "ytd": change((end, old[-1]), rate) if old else None, "low": low, "high": high, "place": (known[last] - low) / ((high - low) or 1), "rate": rate}


def lines(names: tuple, closes: dict, monday: dt.date, year: int, week: dict, us_closed) -> list:
    out = []
    for key, name, digits, rate in names:
        base, last = edges(monday, (lambda d: week_data.shut(week, d)) if key in _TAIWAN else (lambda d: d.weekday() >= 5 or bool(us_closed(d))))
        found = measure(closes.get(key) or [], base, last, year, rate) if last else {}
        if found:
            out.append({**found, "key": key, "name": name, "base": base, "last": last, "shown": f"{found['close']:,.{digits}f}{'%' if rate else ''}"})
    return out


def _plain(rows: list, year: str) -> str:
    return table(("", "收盤", "一週", year), [(r["name"], r["shown"], fig.move(r["week"], r["rate"]), fig.move(r["ytd"], r["rate"], False)) for r in rows], "34%")


# ---------- 幅度算不算大 ----------
def _weeks(closes: list) -> list:
    """[(週一, 那週每天的漲跌幅, 一週漲跌幅)],由舊到新;每週至少兩天。"""
    out: dict = {}
    for a, b in zip(closes, closes[1:]):
        day = dt.date.fromisoformat(b[0])
        out.setdefault(day - dt.timedelta(days=day.weekday()), []).append((b[1] / a[1] - 1) * 100)
    weeks = []
    for monday in sorted(out):
        total = 1.0
        for p in out[monday]:
            total *= 1 + p / 100
        if len(out[monday]) >= 2:
            weeks.append((monday, out[monday], (total - 1) * 100))
    return weeks


def size(closes: list, monday: dt.date) -> str:
    """和過去 52 週比:整週走多遠、每天震盪多大。只說比了幾週,不下「異常」的判斷。"""
    weeks = _weeks(closes)
    past = [w for w in weeks if w[0] < monday][-52:]
    now = next((w for w in weeks if w[0] == monday), None)
    if now is None or len(past) < 40:
        return ""
    n, bigger = len(past), sum(abs(w[2]) > abs(now[2]) for w in past)
    shake = statistics.mean(map(abs, now[1]))
    wilder = sum(statistics.mean(map(abs, w[1])) > shake for w in past)
    small, large = bigger >= .6 * n, bigger <= .2 * n
    text = f"整週的漲跌幅{'不大' if small else '很大' if large else '和平常差不多'}，過去 {n} 週{'只' if large else ''}有 {bigger} 週動得更多。"
    if wilder <= .2 * n:
        return text + f"{'但' if not large else ''}每天的震盪{'' if not large else '也'}很大，平均一天 {shake:.1f}%，只有 {wilder} 週比這次劇烈。"
    return text + (f"每天的震盪也小，平均一天 {shake:.1f}%。" if wilder >= .8 * n and small else "")


# ---------- 各段文字 ----------
def headline(rows: list, week: dict) -> str:
    found = {r["key"]: r for r in rows if r["week"] is not None}
    said = []
    if "TAIEX" in found:
        points = f"（{_signed(week['end'] - week['start'])} 點）" if week else ""
        said.append(f"台股一週{_way(found['TAIEX']['week'])}{points}")
    if "GSPC" in found:
        first = found["GSPC"]["week"]
        text = f"美股標普 500 {_way(first)}"
        if "SOX" in found:
            text += f"，費半{'卻' if first * found['SOX']['week'] < 0 else '也' if round(first, 1) else ''}{_way(found['SOX']['week'])}"
        said.append(text)
    return "；".join(said) + "。" if said else ""


def breadth(found: dict, total: float) -> str:
    if not found:
        return ""
    up, down = found["up"], found["down"]
    if (up - down) * total < 0:
        first = f"{'上漲' if up > down else '下跌'}的股票其實比較多：{up} 檔漲、{down} 檔跌。"
    else:
        first = f"這週 {up} 檔漲、{down} 檔跌。"
    keep = [r[0] for r in fig.top_sectors(found, total)[0] if r[1] * total > 0][:2]
    return first + (f"指數{'上漲' if total > 0 else '下跌'}，主要是{'和'.join(keep)}{'兩類' if len(keep) == 2 else ''}{'拉高' if total > 0 else '拖累'}。" if keep else "")


def money(week: dict) -> str:
    """成交、三大法人、融資、櫃買:這一週對上一週。買賣超不是漲跌,不用紅綠。"""
    flow, last = week.get("flow") or {}, week.get("prev_flow") or {}
    body, average = [], []
    for days in (week["days"], week["prev_days"]):
        average.append(sum(v[1] for v in days.values()) / len(days) if days else None)

    def yi(value) -> str:
        return "—" if value is None else f"{_signed(value)} 億"
    body.append(("每天平均成交", *(f"{v:,.0f} 億" if v else "—" for v in average)))
    if flow:
        body += [(name, yi(flow[key]), yi(last.get(key))) for name, key in (("三大法人合計", "合計"), ("　外資", "外資"), ("　投信", "投信"))]
    if week.get("margin"):
        body.append(("融資餘額增減", *map(yi, week["margin"])))
    if week.get("otc"):
        body.append(("櫃買指數（中小型）", *(fig.move(v) for v in week["otc"])))
    title = (f"法人合計{'買' if flow['合計'] > 0 else '賣'}超 {abs(flow['合計']):,.0f} 億元，" if flow else "") + (
        "成交和上週差不多" if average[1] and abs(average[0] / average[1] - 1) < .03 else f"成交比上週{'多' if average[0] > average[1] else '少'}" if average[1] else "")
    title = title.rstrip("，") or "成交與法人"
    note = "上市股票" + ("；融資是借錢買股票的餘額" if week.get("margin") else "")
    return f'<h3>{title}</h3><div style="font-size:13px;line-height:1.6;color:{SUB};margin:0 0 6px;">{note}</div>' + table(("", "這一週", "上一週"), body, "44%")


def swap(found: dict) -> str:
    if not found:
        return ""
    side, other = found["side"], "賣" if found["side"] == "買" else "買"
    return (f"<b>外資{side}超不等於看{'好' if side == '買' else '壞'}</b>：外資{side}最多的五檔裡，{'、'.join(map(htmllib.escape, found['names']))}共約 {found['foreign']:,.0f} 億元，"
            f"投信同一週{other}超約 {found['trust']:,.0f} 億元，比較像兩邊換手。")


def far(rows: list, closes: list, year: int, label: str) -> str:
    """加權今年漲多少、離今年最高收盤多遠。"""
    row = next((r for r in rows if r["key"] == "TAIEX"), None)
    if not row or row["ytd"] is None:
        return ""
    inside = [r for r in closes if f"{year}-01-01" <= r[0] <= min(row["last"], f"{year}-12-31")]
    top = max(inside, key=lambda r: r[1])
    gap = (inside[-1][1] / top[1] - 1) * 100
    still = "仍" if row["ytd"] * (row["week"] or 0) < 0 else ""
    label = label if label == "今年" else f" {label}"
    return (f"<b>放遠看</b>：加權{label}{still}{_way(row['ytd'])}，" + (f"收在{label.strip()}最高點附近。" if gap > -1 else f"{'但' if row['ytd'] > 0 else ''}比 {short(top[0])} 的最高收盤 {top[1]:,.0f} 點低 {-gap:.1f}%。"))


def after_close(closes: dict, last: str, sunday: dt.date, history: list) -> str:
    """台股這週收盤之後才發生的美股與夜盤;下週一開盤才反映。"""
    said, days = [], set()
    for key, name in (("SOX", "費半"), ("TSM", "台積電 ADR"), ("GSPC", "標普 500")):
        rows = closes.get(key) or []
        base, now = [r for r in rows if r[0] < last], [r for r in rows if last <= r[0] < str(sunday)]
        if base and now:
            days |= {r[0] for r in now}
            said.append(f"{name} {pct((now[-1][1] / base[-1][1] - 1) * 100)}")
    if not said:
        return ""
    night = next((r["night_txf_pct"] for r in history or [] if isinstance(r, dict) and last < str(r.get("date")) <= str(sunday)
                  and isinstance(r.get("night_txf_pct"), (int, float))), None)
    opens = next(d for d in (sunday + dt.timedelta(days=n) for n in range(1, 21)) if d.weekday() < 5 and str(d) not in tw_holidays.CLOSED)
    when = short(min(days)) + ("" if len(days) == 1 else f"～{short(max(days))}")
    return (f"<b>台股收盤後才發生的</b>：{when} 晚上{'、'.join(said)}" + (f"，台指期夜盤 {pct(night)}" if night is not None else "")
            + f"。這些要到 {opens.month}/{opens.day} 開盤才會反映。")


# ---------- 組起來 ----------
class Overview:
    """一次算好,信、給模型的素材與圖用同一份。"""

    def __init__(self, closes: dict, week: dict, history: list, sunday: dt.date, us_closed):
        self.sunday, self.week, self.history = sunday, week, history or []
        self.monday = sunday - dt.timedelta(days=sunday.weekday())
        self.closes = official(closes, week)
        self.year = self.monday.year                                       # 跨年那一週寫的是舊的那一年
        self.label = "今年" if self.year == sunday.year else f"{self.year} 年"
        self.stocks = lines(STOCKS, self.closes, self.monday, self.year, week, us_closed)
        self.others = lines(OTHERS, self.closes, self.monday, self.year, week, us_closed)
        self.us_off = [d for d in (self.monday + dt.timedelta(days=n) for n in range(5)) if us_closed(d)]
        self.tw_off = [d for d in (self.monday + dt.timedelta(days=n) for n in range(5)) if week_data.shut(week, d)]
        self.moves = self._moves()

    def _moves(self) -> dict:
        """{日期: (漲跌%, 點數)};沒有官方每日資料就是空的。"""
        out, before = {}, self.week.get("start")
        for day, (close, _, points) in sorted((self.week.get("days") or {}).items()):
            out[day], before = ((close / before - 1) * 100, points), close
        return out

    def note(self) -> str:
        opened = [str(d) for d in (self.monday + dt.timedelta(days=n) for n in range(5)) if d not in self.tw_off]
        if not opened:
            return "台股本週休市"
        days = f"{short(opened[0])}～{short(opened[-1])}，"
        same = self.tw_off == self.us_off
        off = "、".join(short(d) for d in self.tw_off)
        us = "、".join(short(d) for d in self.us_off)
        if same:
            return days + f"台股、美股各 {len(opened)} 個交易日" + (f"；{off} 休市" if off else "")
        return days + f"台股 {len(opened)} 個交易日" + (f"（{off} 休市）" if off else "") + f"，美股 {5 - len(self.us_off)} 個" + (f"（{us} 休市）" if us else "")

    def facts(self) -> list:
        """給模型看的行情:寫漲跌只能抄這裡。"""
        out = []
        for r in [*self.stocks, *self.others]:
            unit = "bp" if r["rate"] else "%"
            week = f"一週 {_signed(r['week'], 0 if r['rate'] else 1)}{unit}" if r["week"] is not None else "一週漲跌沒有資料"
            out.append(f"{r['name']}：{short(r['last'])} 收 {r['shown']}，{week}" + (f"，{self.label} {_signed(r['ytd'], 0 if r['rate'] else 1)}{unit}" if r["ytd"] is not None else ""))
        if self.moves:
            out.append(f"加權指數一週合計：{_signed(self.week['end'] - self.week['start'])} 點")
            out.append("加權每天：" + "；".join(f"{short(d)}（{_weekday(d)}）{pct(p)}（{_signed(n)} 點）" for d, (p, n) in self.moves.items()))
        sox = [(b[0], (b[1] / a[1] - 1) * 100) for a, b in zip(self.closes.get("SOX") or [], (self.closes.get("SOX") or [])[1:]) if str(self.monday - dt.timedelta(days=3)) <= b[0] < str(self.sunday)]
        if sox:
            out.append("費半每天（美國日期，台股要隔天才反應）：" + "；".join(f"{short(d)}（{_weekday(d)}）{pct(p)}" for d, p in sox))
        if self.week.get("move"):
            keep, _ = fig.top_sectors(self.week["move"], self.week["end"] - self.week["start"])
            out.append("讓加權漲跌最多的類股：" + "、".join(f"{r[0]} {_signed(r[1])} 點" for r in keep))
        flow = self.week.get("flow") or {}
        if flow:
            out.append("三大法人一週：" + "、".join(f"{k} {_signed(v)} 億元" for k, v in flow.items()))
        return out

    def big_days(self) -> list:
        """一定要交代的日子:加權單日漲跌 2% 以上。"""
        return [d for d, (p, _) in self.moves.items() if abs(p) >= 2]

    def figures(self) -> list:
        """[(段內小標, 圖)];由重要到次要。"""
        week, total = self.week, (self.week.get("end") or 0) - (self.week.get("start") or 0)
        bases = {(r["base"], r["last"]) for r in self.stocks}
        span = f"{short(min(b for b, _ in bases))} 收盤到 {short(max(e for _, e in bases))} 收盤" if len(bases) == 1 else "上週最後收盤到這週最後收盤"
        makers = (("stocks", lambda: fig.stocks(self.stocks, self.label, span)),
                  ("daily", lambda: fig.daily(week.get("days") or {}, week.get("start"), self.closes.get("SOX") or [], self.monday, fig.usual_day(self.closes.get("TAIEX") or []))),
                  ("sectors", lambda: fig.sectors(week.get("move") or {}, total)), ("others", lambda: fig.others(self.others, self.label)),
                  ("months", lambda: fig.months(self.closes.get("TAIEX") or [], self.sunday) if self.sunday.day <= 7 else ""))
        out = []
        for name, make in makers:
            try:
                page = make()
            except Exception as exc:  # noqa: BLE001 - 一張圖畫不出來就留原本的表格
                print(f"[week-overview] {name} 畫不出來: {type(exc).__name__}", flush=True)
                page = ""
            if page and name in PARTS:
                out.append((PARTS[name], page))
            elif page and out and out[0][0] == PARTS["stocks"]:          # 每月第一個週日:接在「股市這一週」那張圖下面
                out[0] = (out[0][0], out[0][1] + page)
        return out

    def render(self, drivers: str) -> str:
        """`drivers`:核對過的「這週推動市場的事」HTML,或說明為什麼沒有的一句話。沒有任何收盤就整段不寫。"""
        if not self.stocks:
            return ""
        week, total = self.week, (self.week.get("end") or 0) - (self.week.get("start") or 0)
        head = headline(self.stocks, week)
        out = [f'<h2>一週總覽</h2><div style="font-size:13px;line-height:1.6;color:{SUB};margin:-8px 0 6px;">{self.note()}</div>',
               f'<div style="font-size:20px;font-weight:700;line-height:1.5;margin:0 0 10px;">{head}</div>' if head else "",
               f"<h3>{PARTS['stocks']}</h3>" + _plain(self.stocks, self.label)]

        def para(text: str) -> None:
            if text:
                out.append(f"<p>{text}</p>")
        if self.moves:
            out.append(f"<h3>{PARTS['daily']}</h3>")
            para("；".join(f"{short(d)}（{_weekday(d)}）{pct(p)}（{_signed(n)} 點）" for d, (p, n) in self.moves.items()) + "。")
        para(size(self.closes.get("TAIEX") or [], self.monday) if self.moves else "")
        out.append(drivers)
        if week.get("move"):
            keep, rest = fig.top_sectors(week["move"], total)
            out.append(f"<h3>{PARTS['sectors']}</h3>")
            para("、".join(f"{r[0]} {_signed(r[1])} 點" for r in keep) + f"，其他類股合計 {_signed(rest)} 點。（估算）")
            para(breadth(week["move"], total))
        if week:
            out.append(money(week))
            para(swap(week.get("swap") or {}))
        if self.others:
            out.append(f"<h3>{PARTS['others']}</h3>" + _plain(self.others, self.label))
        para(far(self.stocks, self.closes.get("TAIEX") or [], self.year, self.label))
        if week:
            para(after_close(self.closes, week["last"], self.sunday, self.history))
        return "".join(out)
