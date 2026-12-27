"""CPI 公布隔天早上的專版:這次、預期、上次,以及是哪一項在推(2026-12-27 使用者同意)。

官方數字來自 FRED 公開的 CSV(和行事曆前值、數據對答案同一個來源),預期值是前一封信記下的行事曆數字。
四個主要數字要同一個月、一個都不缺才出;分項缺了只少那一列。不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor

import data_watch
from brief_theme import SUB
from econ_dates import FRED
from market_table import table

#: (名稱, 序列, 換算, 行事曆的標題)
MAIN = (("CPI 月增", "CPIAUCSL", "pch", "CPI m/m"), ("CPI 年增", "CPIAUCNS", "pc1", "CPI y/y"),
        ("核心月增", "CPILFESL", "pch", "Core CPI m/m"), ("核心年增", "CPILFENS", "pc1", "Core CPI y/y"))
PARTS = (("能源", "CPIENGSL"), ("食物", "CPIUFDSL"), ("核心商品", "CUSR0000SACL1E"), ("核心服務", "CUSR0000SASLE"), ("其中住房", "CUSR0000SAH1"))


def _two(get, series: str, units: str, today: dt.date) -> tuple[dt.date, float, float | None]:
    """(最新月份, 最新值, 上個月的值)。上個月那格空白(2025/10 政府關門沒有資料)就回 None。"""
    reply = get(FRED, timeout=10, retries=1, params={"id": series, "transformation": units, "cosd": (today - dt.timedelta(days=200)).isoformat()})
    reply.raise_for_status()
    rows = [line.split(",")[:2] for line in reply.text.strip().splitlines()[1:]]
    month, before = dt.date.fromisoformat(rows[-1][0]), rows[-2] if len(rows) > 1 else ("", "")
    follows = before[0] == (month - dt.timedelta(days=1)).replace(day=1).isoformat() and before[1].strip() not in ("", ".")
    return month, round(float(rows[-1][1]), 1) + 0.0, round(float(before[1]), 1) + 0.0 if follows else None


def _released(quotes: dict, now: dt.datetime) -> dt.datetime | None:
    """上一封預告過、昨晚到現在已經公布而且官方資料庫已更新的 CPI。"""
    for event in quotes.get("DATA_RESULTS") or []:
        if event.get("found") and str(event.get("c") or "").endswith(("CPI m/m", "CPI y/y")):
            when = dt.datetime.fromisoformat(event["at"])
            if now - dt.timedelta(hours=36) <= when <= now:
                return when
    return None


def _say(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}%"


def load(get, quotes: dict, now: dt.datetime) -> dict:
    when = _released(quotes, now)
    if not when:
        return {}
    expected = {e.get("c"): data_watch._number(e.get("f")) for e in quotes.get("DATA_RESULTS") or []}
    with ThreadPoolExecutor(max_workers=4) as pool:      # 九個序列一個一個讀要半分鐘
        waiting = {series: pool.submit(_two, get, series, units, now.date())
                   for series, units in [*((m[1], m[2]) for m in MAIN), *((p[1], "pch") for p in PARTS)]}
    rows, months = [], set()
    for name, series, _, title in MAIN:
        month, value, before = waiting[series].result()
        months.add(month)
        rows.append((name, value, expected.get(title), before))
    if len(months) != 1 or (month := months.pop()) != (when.date().replace(day=1) - dt.timedelta(days=1)).replace(day=1):
        return {}
    parts = []
    for name, series in PARTS:
        try:
            at, value, before = waiting[series].result()
            if at == month:
                parts.append((name, value, before))
        except Exception as exc:   # noqa: BLE001 - 少一列分項
            print(f"[big-day] CPI 分項 {series} 讀取失敗: {type(exc).__name__}", flush=True)
    return card(rows, parts, month.month, data_watch._session(quotes, when) + str((quotes.get("NOWCAST") or {}).get("after") or ""))


def card(rows: list, parts: list, month: int, session: str) -> dict:
    core = rows[2]
    gap = None if core[2] is None else round(core[1] - core[2], 1)
    verdict = "" if gap is None else "核心月增符合預期。" if gap == 0 else f"核心月增比預期{'高' if gap > 0 else '低'} {abs(gap):.1f} 個百分點。"
    ranked = sorted((p for p in parts if p[0] != "其中住房"), key=lambda p: p[1])
    push = ""
    if len(ranked) >= 3:
        top, low = ranked[-1], ranked[0]
        push = f"這個月漲最多的是{top[0]}（{top[1]:+.1f}%）" + (f"，{low[0]}則下跌 {abs(low[1]):.1f}%" if low[1] < 0 else f"，漲最少的是{low[0]}（{low[1]:+.1f}%）") + "。"
    text = verdict + push + session
    html = (table(("", "這次", "預期", "上次"), [(n, f"<b>{_say(v)}</b>", _say(e), _say(b)) for n, v, e, b in rows], "31%")
            + (f'<div style="height:14px;"></div>{table(("分項（月增）", "這次", "上次"), [(n, _say(v), _say(b)) for n, v, b in parts], "40%")}' if parts else "")
            + f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin:6px 0 0;">資料：美國勞工統計局，經 FRED 讀取；預期值是公布前行事曆上的數字。核心是扣掉食物和能源。</div>'
            + (f'<div style="font-size:17px;line-height:1.7;margin:12px 0 0;">{text}</div>' if text else ""))
    facts = ("；".join(f"{n} {_say(v)}（預期 {_say(e)}、上次 {_say(b)}）" for n, v, e, b in rows)
             + ("；分項月增：" + "、".join(f"{n} {_say(v)}" for n, v, _ in parts) if parts else "") + f"。{text}")
    return {"kind": "cpi", "title": f"美國 {month} 月 CPI：數字與推手", "html": html, "facts": facts}
