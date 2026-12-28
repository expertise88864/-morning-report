"""美國通膨公布前後:克里夫蘭聯準銀行的即時估計,以及差多少才算意外(2026-12-28 使用者同意)。

免金鑰;2013 年起每次公布都留有公布前最後一刻的估計與實際值。這是模型估計,不是分析師預期,信上要寫清楚。
2021 年起 71 次公布的回測:核心 CPI 每高出估計 0.1 個百分點,費半平均 −0.44%(t −2.5)、0050 隔天開盤平均 −0.25%(t −2.9);
核心 PCE 測不到任何固定反應(|t| 都小於 0.8)。只用來說明,不進計分與預測。檔案約 7.7MB,只在公布前後兩天讀。
"""
from __future__ import annotations

import datetime as dt
import re

URL = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json"
#: 行事曆標題 → (檔案裡的名稱, 信上的名稱)
KEYS = ((r"^Core CPI m/m", "Core CPI", "核心 CPI"), (r"^CPI m/m", "CPI", "CPI"),
        (r"^Core PCE Price Index m/m", "Core PCE", "核心 PCE"), (r"^PCE Price Index m/m", "PCE", "PCE"))
RECENT, NEEDED = 36, 24
_LATEST = dt.timedelta(days=7)
_MOVED = "2021 年以來，核心 CPI 每高出估計 0.1 個百分點，費半平均跌 0.44%、0050 隔天開盤平均低 0.25%；但高出的 49 次裡，0050 仍有約一半開高。"
_SILENT = "過去 PCE 公布後，利率、費半和台股開盤都測不到固定反應。"


def _key(title: str) -> tuple | None:
    return next(((key, name) for pattern, key, name in KEYS if re.match(pattern, str(title or ""), re.I)), None)


def parse(months: list) -> list[dict]:
    """`[{"key", "month", "now", "actual", "as_of"}]`;還沒公布的 actual 是 None。"""
    out = []
    for m in months:
        year, month = map(int, m["chart"]["subcaption"].split("-"))
        as_of = str(m["chart"].get("_comment") or "")[:10]
        series = {s["seriesname"]: s["data"] for s in m["dataset"]}
        for _, key, _ in KEYS:
            now = [float(d["value"]) for d in series.get(f"{key} Inflation", []) if d.get("value")]
            real = [float(d["value"]) for d in series.get(f"Actual {key} Inflation", []) if d.get("value")]
            if now:
                out.append({"key": key, "month": f"{year}-{month:02d}", "now": now[-1], "actual": real[0] if real else None, "as_of": as_of})
    return out


def _gaps(rows: list, key: str) -> list[float]:
    """未進位的值相減再歸到最近的 0.1:先各自進位再減,會把 0.25 對 0.25 算成差 0.1。"""
    return [round(r["actual"] - r["now"], 1) + 0.0 for r in sorted(rows, key=lambda r: r["month"]) if r["key"] == key and r["actual"] is not None][-RECENT:]


def _rare(gaps: list[float], size: float) -> bool:
    """過去差這麼多或更多的不到兩成,才叫少見;公布前與公布後用同一條。"""
    return sum(abs(g) >= size for g in gaps) / len(gaps) <= 0.2


def _month_of(when: dt.datetime) -> str:
    """12 月的數據在 1 月公布。"""
    return (when.date().replace(day=1) - dt.timedelta(days=1)).isoformat()[:7]


def before(rows: list, title: str, when: dt.datetime, today: dt.date) -> str:
    found, gaps = _key(title), []
    if not found:
        return ""
    key, name = found
    name = name + " " if name[-1].isascii() else name
    due = next((r for r in rows if r["key"] == key and r["month"] == _month_of(when) and r["actual"] is None), None)
    gaps = _gaps(rows, key)
    earlier = [r for r in rows if r["key"] == key and r["month"] < _month_of(when)]
    # PCE 有時隔兩個月才公布:前一個月還沒有實際值,代表這次公布的不是 `due` 那個月
    if not due or not earlier or max(earlier, key=lambda r: r["month"])["actual"] is None or len(gaps) < NEEDED or not due["as_of"] or today - dt.date.fromisoformat(due["as_of"]) > _LATEST:
        return ""
    edge = next((n / 10 for n in range(1, 10) if _rare(gaps, n / 10)), 1.0)
    same, one = sum(g == 0 for g in gaps), sum(abs(g) == 0.1 for g in gaps)
    return (f"克里夫蘭聯準銀行的模型估計 {int(due['month'][5:])} 月的{name}月增 {due['now']:.2f}%。過去 {len(gaps)} 次，公布值和估計相同 {same} 次、"
            f"差 0.1 個百分點 {one} 次、差 0.2 以上 {len(gaps) - same - one} 次；差到 {edge:.1f} 才算少見。" + (_MOVED if key == "Core CPI" else _SILENT if "PCE" in key else ""))


def after(rows: list, title: str, when: dt.datetime) -> str:
    found = _key(title)
    if not found:
        return ""
    key, name = found
    row = next((r for r in rows if r["key"] == key and r["month"] == _month_of(when) and r["actual"] is not None), None)
    gaps = _gaps(rows, key)
    if not row or len(gaps) < NEEDED:
        return ""
    gap = round(row["actual"] - row["now"], 1) + 0.0
    head = f"公布前，克里夫蘭聯準銀行的模型估計{name} 月增 {row['now']:.2f}%，實際（未四捨五入）是 {row['actual']:.2f}%，"
    if gap == 0:
        return head + f"幾乎相同；過去 {len(gaps)} 次有 {sum(g == 0 for g in gaps)} 次也是這樣，不算意外。"
    larger = sum(abs(g) >= abs(gap) for g in gaps)
    return head + f"{'高' if gap > 0 else '低'}了 {abs(gap):.1f} 個百分點；過去 {len(gaps)} 次有 {larger} 次差這麼多或更多，{'算少見' if _rare(gaps, abs(gap)) else '還在平常範圍'}。"


def load(get, quotes: dict, now: dt.datetime, upcoming: list) -> dict:
    """`{"before": 句子, "after": 句子}`。48 小時內要公布、或上一封預告而昨晚已經公布的才讀檔;核心 CPI 優先。"""
    done = [e for e in quotes.get("DATA_RESULTS") or [] if e.get("found") and _key(e.get("c"))]
    due = [e for e in upcoming if _key(e.get("c"))]
    if not done and not due:
        return {}
    try:
        reply = get(URL, timeout=40, retries=1)
        reply.raise_for_status()
        rows, order = parse(reply.json()), {key: i for i, (_, key, _) in enumerate(KEYS)}
        pick = lambda events, say: next((s for e in sorted(events, key=lambda e: order[_key(e["c"])[0]])   # noqa: E731
                                         if (s := say(e, dt.datetime.fromisoformat(e["at"])))), "")
        return {"before": pick(due, lambda e, at: before(rows, e["c"], at, now.date())), "after": pick(done, lambda e, at: after(rows, e["c"], at))}
    except Exception as exc:   # noqa: BLE001 - 少一句話不可讓晨報斷
        print(f"[nowcast] 略過: {type(exc).__name__}", flush=True)
        return {}
