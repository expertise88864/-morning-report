"""聯準會期貨每天押多少:給「市場反映了多少」當依據,並每天記下來(2026-12-31 使用者同意)。

收盤價跟著行情表同一批下載,不另外連網;換算沿用 `priced_in.path`。只描述市場怎麼押,不進計分與預測。
"""
from __future__ import annotations

import datetime as dt

import fomc_calendar
import priced_in

_MONTHS, _BACK = 5, 5
_MEETINGS = (fomc_calendar.LAST_2026, *fomc_calendar.MEETINGS_2027)


def symbols(today: dt.date) -> dict[str, str]:
    """{行情鍵: 代號};這個月起五個月,夠解出最近兩次會議。"""
    months = [((today.month - 1 + i) // 12 + today.year, (today.month - 1 + i) % 12 + 1) for i in range(_MONTHS)]
    return {f"ZQ{y}-{m:02d}": priced_in.contract(y, m) for y, m in months}


def path(history: dict | None) -> list[dict]:
    """[{"day", "meeting", "bp"}]:最近五個交易日,最近兩次會議各押升降幾個基點;算不出唯一答案的日子略過。"""
    futures = {(int(k[2:6]), int(k[7:9])): {str(d)[:10]: float(v) for d, v in rows if 80 < float(v) < 101}
               for k, rows in (history or {}).items() if k.startswith("ZQ")}
    days = sorted({d for closes in futures.values() for d in closes})[-_BACK:]
    return [{"day": day, "meeting": row["meeting"].isoformat(), "bp": round(row["bp"], 1)}
            for day in days for row in priced_in.path(futures, day, _MEETINGS)[:2]]


def _md(day: str) -> str:
    return f"{int(day[5:7])}/{int(day[8:10])}"


def prompt_note(history: dict | None) -> str:
    rows, out = path(history), []
    for meeting in sorted({r["meeting"] for r in rows}):
        out.append(f"- 聯準會 {_md(meeting)} 會議,期貨押:" + "、".join(f"{_md(r['day'])} {priced_in.odds(r['bp'])}" for r in rows if r["meeting"] == meeting))
    return "\n".join(out)


def record(quotes: dict) -> list[dict]:
    """最近一個交易日押的,存進當天歷史;決議後才有得比「和會前押的差多少」。"""
    rows = path(quotes.get("MARKET_HISTORY"))
    return [r for r in rows if r["day"] == rows[-1]["day"]]
