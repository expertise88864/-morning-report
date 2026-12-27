"""台股休市日(證交所「市場開休市日期」;使用者 2026-10-26 同意接入)。

10/26 光復節補假休市,晨報仍寫「10/26 開盤預估」:目標交易日原本只跳週末,
國定假日要等事後對齊實際開盤才知道。颱風這類臨時休市仍無法事先得知。
12/25 行憲紀念日又寫成當天開盤:OpenAPI 年底就換成隔年的表,今年剩下的假日整批消失 ——
用到的年份不在表裡時,改向證交所網站查那一年;兩邊都沒有才用日期固定的國定假日。
抓取走呼叫端注入的 `get`(morning_report._http_get);失敗就少一部分資料 —— 晨報不可斷。
"""
from __future__ import annotations

import datetime as dt
import re
import sys

URL = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"
#: `date` 給哪一年就回那一年(2026-12-25 實測;`queryYear` 參數無效,永遠回最新的年份)。
YEAR_URL = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&date={}0101"
#: 表裡也列有開盤的日子(「國曆新年開始交易日」「農曆春節前最後交易日」),那些不是休市。
_TRADING = ("開始交易", "最後交易")
#: 查不到那一年時的底線:每年同一天的國定假日。補假與農曆假日推不出來,不猜。
_FIXED = {"01-01": "開國紀念日", "02-28": "和平紀念日", "04-04": "兒童節", "04-05": "清明節", "05-01": "勞動節",
          "09-28": "教師節", "10-10": "國慶日", "10-25": "光復節", "12-25": "行憲紀念日"}

#: 本班抓到的休市日(target_session 填入);抓不到是空集合 → 只跳週末。
CLOSED: frozenset = frozenset()
NAMES: dict = {}


def _rows(rows) -> dict[str, tuple[str, bool]]:
    """`[{"Name","Date":"1151026",...}]` → `{"2026-10-26": (名稱, 是否休市)}`;非 list 或壞列一律略過。"""
    out = {}
    for row in rows if isinstance(rows, list) else []:
        raw, name = (str(row.get(k) or "") for k in ("Date", "Name")) if isinstance(row, dict) else ("", "")
        if re.fullmatch(r"\d{7}", raw):
            try:
                day = dt.date(int(raw[:3]) + 1911, int(raw[3:5]), int(raw[5:])).isoformat()
            except ValueError:
                continue
            out[day] = (name, not any(k in name for k in _TRADING))
    return out


def closed_dates(rows) -> frozenset[str]:
    return frozenset(day for day, (_, closed) in _rows(rows).items() if closed)


def _year(year: int, get) -> dict[str, tuple[str, bool]]:
    """證交所網站那一年的表;回了別的年份就不採用。"""
    data = get(YEAR_URL.format(year), timeout=15).json().get("data")
    rows = [{"Date": f"{int(r[0][:4]) - 1911:03d}{r[0][5:7]}{r[0][8:10]}", "Name": r[1]} for r in data or []
            if re.fullmatch(r"\d{4}-\d\d-\d\d", str(r[0]))]
    return {day: v for day, v in _rows(rows).items() if day.startswith(f"{year}-")}


def _load(day: dt.date, get) -> dict[str, tuple[str, bool]]:
    try:
        table = _rows(get(URL, timeout=15).json())
    except Exception as exc:            # noqa: BLE001 - 少一個來源,不中斷晨報
        print(f"::warning::[holidays] 證交所休市日抓取失敗: {type(exc).__name__}", file=sys.stderr)
        table = {}
    # 前兩週與後三週會用到的年份都要有:年初往回看上一個交易日,年底往後看元旦與「接下來的日子」
    for year in sorted({(day + dt.timedelta(days=n)).year for n in (-14, 0, 21)}):
        if any(d.startswith(f"{year}-") for d in table):
            continue
        try:
            found = _year(year, get)
        except Exception as exc:        # noqa: BLE001
            print(f"::warning::[holidays] {year} 年休市日查詢失敗: {type(exc).__name__}", file=sys.stderr)
            found = {}
        if not found:
            print(f"::warning::[holidays] 查不到 {year} 年休市日,只用日期固定的國定假日", file=sys.stderr)
            found = {f"{year}-{md}": (name, True) for md, name in _FIXED.items()}
        table.update(found)
    return table


def target_session(date_str: str, get) -> str:
    """下一個開盤日:跳過週末與證交所公告的休市日。"""
    from session_calendar import _infer_target_session_date
    global CLOSED, NAMES
    try:
        table = _load(dt.date.fromisoformat(date_str), get)
    except ValueError:
        table = {}
    NAMES = {day: name for day, (name, closed) in table.items() if closed}
    CLOSED = frozenset(NAMES)
    return _infer_target_session_date(date_str, CLOSED)


def closure_note(report_date: str, target: str) -> str:
    """平日休市時放在信頭的一句話;週末與交易日回空字串。"""
    try:
        day, session = dt.date.fromisoformat(str(report_date)[:10]), dt.date.fromisoformat(str(target)[:10])
    except ValueError:
        return ""
    if day.weekday() >= 5 or day.isoformat() not in CLOSED or session <= day:
        return ""
    name = str(NAMES.get(day.isoformat()) or "")
    why = f"（{name}）" if name and "交易" not in name else ""
    return f"今天台股休市{why}，以下預估是 {session.month}/{session.day}（週{'一二三四五六日'[session.weekday()]}）開盤"


def on_or_after(day: dt.date) -> dt.date:
    """`day` 當天或之後最近的台股交易日。"""
    while day.weekday() >= 5 or day.isoformat() in CLOSED:
        day += dt.timedelta(days=1)
    return day


def previous_session(day: dt.date) -> dt.date:
    """`day` 之前最近的台股交易日(跳過週末與休市日表;颱風等臨時休市無法事先得知)。"""
    day -= dt.timedelta(days=1)
    while day.weekday() >= 5 or day.isoformat() in CLOSED:
        day -= dt.timedelta(days=1)
    return day
