"""未來三週的美國與台灣重要經濟數據:公布日與前值(2026-12-25 使用者同意新增)。

ForexFactory 的免費日曆只有當週,下週以後的數據會缺席。這裡補上:
  * CPI、就業、PPI、職缺:勞工統計局官網公布的全年日程(該站拒絕程式抓取,FRED 的年度日程又還是空的,
    所以和 FOMC 一樣每年抄一次);零售銷售:普查局官網。
  * GDP、PCE:經濟分析局公開的日程檔,每天讀。
  * 台灣六項:主計總處跨機關的「預告發布時間表」,每天讀;那裡只有日期與時間,沒有前值。
  * 前值:FRED 公開的 CSV 下載,不需要金鑰(12-26:正式環境從來沒有設定金鑰,前值一直是空的)。查不到就只列日期。
只供行事曆顯示,不進提示詞、預測或計分。任何一段失敗都回部分結果。
"""
from __future__ import annotations

import datetime as dt
import json
import re
from zoneinfo import ZoneInfo

BEA = "https://apps.bea.gov/API/signup/release_dates.json"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TAIWAN = "https://www.stat.gov.tw/News_NoticeCalendar.aspx?n=3717&Dept=all&IsControl=1&PageSize=200"
_ET, _TPE, _CET = ZoneInfo("America/New_York"), ZoneInfo("Asia/Taipei"), ZoneInfo("Europe/Berlin")
#: 公布時刻:預設美東 08:30。
_CLOCK = {"JOLTS": (10, 0, _ET), "ISM": (10, 0, _ET), "ISMS": (10, 0, _ET), "ADP": (8, 15, _ET), "ECB": (14, 15, _CET)}


def _year(year: int, text: str) -> tuple:
    return tuple(dt.date(year, *map(int, day.split("/"))) for day in text.split())


#: 官網公布的發布日(美東)。來源 bls.gov/schedule/news_release 的 cpi、empsit、ppi、jolts 與
#: census.gov/economic-indicators,2026-12-25 抄錄。每年底更新下一年。
TABLE = {
    "CPI": _year(2027, "1/13 2/11 3/10 4/13 5/12 6/10 7/14 8/11 9/14 10/14 11/10 12/10"),
    "JOBS": _year(2027, "1/8 2/5 3/5 4/2 5/7 6/4 7/2 8/6 9/3 10/8 11/5 12/3"),
    "PPI": _year(2027, "1/14 2/12 3/12 4/14 5/13 6/11 7/15 8/10 9/10 10/15 11/12 12/15"),
    "JOLTS": _year(2027, "1/5 2/2 3/9 3/30 5/4 6/2 6/29 8/3 8/31 10/5 11/2 12/1"),
    "ECB": _year(2027, "2/4 3/18 4/29 6/10 7/22 9/9 10/28 12/16"),      # ecb.europa.eu 官方日曆,2026-12-27 抄錄
    # ISM 官網拒絕程式讀取:製造業以兩份第三方年表互相核對,服務業一份(2026-12-28);ADP 抄自 adpemploymentreport.com(同日)。
    "ISM": _year(2027, "1/5 2/1 3/1 4/1 5/3 6/1 7/1 8/2 9/1 10/1 11/1 12/1"),
    "ISMS": _year(2027, "1/7 2/3 3/3 4/5 5/5 6/3 7/6 8/4 9/3 10/5 11/3 12/3"),
    "ADP": _year(2027, "1/6 2/3 3/3 3/31 5/5 6/3 6/30 8/4 9/1 10/6 11/3 12/1"),
    "RETAIL": _year(2027, "1/15 2/17 3/16 4/16 5/14 6/16 7/16 8/16 9/16 10/15 11/16 12/15"),
}
COVERED_UNTIL = max(day for days in TABLE.values() for day in days)
_BEA_NAMES = {"Gross Domestic Product": "GDP", "Personal Income and Outlays": "PCE"}

#: 代號 → (標題, 影響, 當週日曆裡同一項數據的寫法, 前值要查的 (序列, 單位, 說法))。
#: 標題裡的英文縮寫由 econ_terms 換成「中文（英文）」。
RELEASES = {
    "CPI": ("美國CPI", "high", r"\bCPI\b", (("CPIAUCSL", "pch", "月增 {:.1f}%"), ("CPIAUCNS", "pc1", "年增 {:.1f}%"))),
    "JOBS": ("美國非農就業與失業率", "high", r"Non-?\s?Farm Employment|Nonfarm|Unemployment Rate",
             (("PAYEMS", "chg", "新增 {:.1f} 萬人"), ("UNRATE", "lin", "失業率 {:.1f}%"))),
    "PPI": ("美國PPI", "medium", r"\bPPI\b", (("PPIFIS", "pch", "月增 {:.1f}%"),)),
    "RETAIL": ("美國零售銷售", "medium", r"Retail Sales", (("RSAFS", "pch", "月增 {:.1f}%"),)),
    "JOLTS": ("美國職缺數（JOLTS）", "medium", r"JOLTS", (("JTSJOL", "lin", "{:.0f} 萬個"),)),
    "GDP": ("美國GDP", "medium", r"\bGDP\b", (("A191RL1Q225SBEA", "lin", "季增年率 {:.1f}%"),)),
    "PCE": ("美國PCE", "high", r"\bPCE\b", (("PCEPILFE", "pch", "核心月增 {:.1f}%"), ("PCEPILFE", "pc1", "核心年增 {:.1f}%"))),
}
RELEASES["ECB"] = ("歐洲央行利率決策", "high", r"Refinancing|Deposit Facility|Monetary Policy Statement", (("ECBDFR", "lin", "存款利率 {:.2f}%"),))
#: ISM 的歷史數字不開放,沒有前值。
RELEASES["ISM"] = ("美國製造業採購經理人指數", "medium", r"ISM Manufacturing", ())
RELEASES["ISMS"] = ("美國服務業採購經理人指數", "medium", r"ISM Services|Non-Manufacturing", ())
RELEASES["ADP"] = ("美國民間就業（ADP）", "medium", r"\bADP\b", (("ADPMNUSNERSA", "chg", "新增 {:.1f} 萬人"),))
#: 時間表裡的資料項目 → (代號, 標題, 影響)。央行理監事會議不在這張表裡。
_TAIWAN_NAMES = {
    "景氣指標－景氣對策信號": ("TW_SIGNAL", "台灣景氣燈號", "medium"),
    "台灣採購經理人指數": ("TW_PMI", "台灣PMI", "medium"),
    "消費者物價指數": ("TW_CPI", "台灣CPI", "high"),
    "海關進出口貿易初步統計": ("TW_TRADE", "台灣進出口統計", "medium"),
    "外銷訂單統計": ("TW_ORDERS", "台灣外銷訂單", "high"),
    "國民所得概估統計": ("TW_GDP", "台灣GDP概估", "high"),
}
_THOUSANDS = {"PAYEMS", "JTSJOL"}      # 單位是千,換成萬


def _bea(get) -> list[tuple[str, dt.datetime]]:
    reply = get(BEA, timeout=15, retries=1)
    reply.raise_for_status()
    data, out = reply.json(), []
    for name, code in _BEA_NAMES.items():
        entry = data.get(name) if isinstance(data, dict) else None
        for stamp in (entry or {}).get("release_dates") or [] if isinstance(entry, dict) else []:
            when = dt.datetime.fromisoformat(str(stamp))
            if when.tzinfo:
                out.append((code, when.astimezone(_TPE)))
    return out


def _period(notice) -> str:
    """「(11512)」→「12 月數據」、「(115Q4)」→「第四季數據」;年修正之類的回空字串。"""
    hit = re.fullmatch(r"\(\d{3}(?:Q([1-4])|(0[1-9]|1[0-2]))\)", str(notice or "").strip())
    return "" if not hit else f"第{'一二三四'[int(hit[1]) - 1]}季數據" if hit[1] else f"{int(hit[2])} 月數據"


def _taiwan(get, now: dt.datetime, end: dt.date) -> list[dict]:
    """頁面內嵌的 JSON:`year`(民國)、`month` 是第一欄,`timedatas` 往後每欄一個月。"""
    reply = get(TAIWAN, timeout=20, retries=1, headers={"User-Agent": "Mozilla/5.0"})
    reply.raise_for_status()
    page = reply.content.decode("utf-8", "replace")
    data, _ = json.JSONDecoder().raw_decode(page, page.index("{", page.index("var VueData")))
    first, out, known = (int(data["year"]) + 1911) * 12 + int(data["month"]) - 1, [], set()
    for item in data["list"]:
        name = str(item.get("name") or "").strip()
        if name not in _TAIWAN_NAMES:
            continue
        known.add(name)
        code, title, impact = _TAIWAN_NAMES[name]
        for offset, cells in enumerate(item.get("timedatas") or []):
            for cell in cells or []:
                day, clock = re.fullmatch(r"(\d{1,2})(日以前)?", str(cell.get("date"))), re.fullmatch(r"(\d{1,2}):(\d{2})", str(cell.get("time")))
                period = _period(cell.get("notice"))
                if not (day and clock and period):
                    continue
                year, month = divmod(first + offset, 12)
                when = dt.datetime(year, month + 1, int(day[1]), int(clock[1]), int(clock[2]), tzinfo=_TPE)
                if now < when and when.date() <= end:
                    out.append({"code": code, "date": when.date(), "time": when.strftime("%H:%M"), "title": title,
                                "note": period + ("，最晚這天公布" if day[2] else ""), "impact": impact})
    if len(known) < len(_TAIWAN_NAMES):
        print(f"::warning::econ_dates_taiwan_missing:{'、'.join(sorted(set(_TAIWAN_NAMES) - known))}", flush=True)
    return out


def _table() -> list[tuple[str, dt.datetime]]:
    out = []
    for code, days in TABLE.items():
        hour, minute, zone = _CLOCK.get(code, (8, 30, _ET))
        out += [(code, dt.datetime.combine(day, dt.time(hour, minute), zone).astimezone(_TPE)) for day in days]
    return out


def _previous(code: str, get, today: dt.date) -> str:
    said, since = [], (today - dt.timedelta(days=400)).isoformat()
    for series, units, words in RELEASES[code][3]:
        # 不帶瀏覽器的 User-Agent:該站對冒充瀏覽器的請求會一直不回應(12-26 實測)
        reply = get(FRED, timeout=10, retries=1, params={"id": series, "transformation": units, "cosd": since})
        reply.raise_for_status()
        # 最後一列就是最近一期;那格空白時 float 會失敗,寧可不寫也不拿更早一期冒充前值
        value = float(reply.text.strip().splitlines()[-1].split(",")[1]) / (10 if series in _THOUSANDS else 1e4 if series == "ADPMNUSNERSA" else 1)
        said.append(words.format(value).replace("新增 -", "減少 ").replace("增 -", "減 "))
    return "前值 " + "、".join(said) if said else ""


def fetch(now: dt.datetime, days: int, get) -> list[dict]:
    """[{code, date, time, title, note, impact}],時間是台北時間、還沒公布的才列。"""
    end = (now + dt.timedelta(days=days)).date()
    if end > COVERED_UNTIL:
        print("::warning::econ_dates_table_expiring:請抄下一年的官方日程到 econ_dates.TABLE", flush=True)
    found = _table()
    try:
        found += _bea(get)
    except Exception as exc:  # noqa: BLE001 - 少兩項數據不可讓晨報斷
        print(f"::warning::econ_dates_bea_failed:{type(exc).__name__}", flush=True)
    out, seen = [], set()
    try:
        out += _taiwan(get, now, end)
    except Exception as exc:  # noqa: BLE001 - 少台灣數據不可讓晨報斷
        print(f"::warning::econ_dates_taiwan_failed:{type(exc).__name__}", flush=True)
    for code, when in sorted(set(found), key=lambda x: x[1]):
        if not now < when or when.date() > end:
            continue
        note = ""
        if code not in seen:      # 同一項數據三週內有兩次時,只有第一次的前值已經知道
            try:
                note = _previous(code, get, now.date())
            except Exception as exc:  # noqa: BLE001 - 少前值不可讓晨報斷
                print(f"::warning::econ_dates_previous_failed:{code}:{type(exc).__name__}", flush=True)
        seen.add(code)
        title, impact, _, _ = RELEASES[code]
        out.append({"code": code, "date": when.date(), "time": when.strftime("%H:%M"), "title": title, "note": note, "impact": impact})
    return out


def same(row: dict, event: dict) -> bool:
    """官方日程的這一列和當週日曆的這一列是不是同一天的同一項數據。台灣數據不在當週日曆裡。"""
    title, code = str(event.get("title")), row.get("code")
    return (code in RELEASES and str(event.get("date"))[:10] == str(row["date"])[:10] and ("[EUR]" if code == "ECB" else "[USD]") in title
            and bool(re.search(RELEASES[code][2], title, re.I)))


def missing(rows: list | None, calendar: list | None) -> list[dict]:
    """當週日曆(附預期值)同一天已經有同一項美國數據時,就不重複列。"""
    return [row for row in rows or [] if not any(same(row, e) for e in calendar or [])]


def official_first(rows: list | None, calendar: list | None) -> list[dict]:
    """週日信相反:同一項數據留官方日程那一列(有代號與前值,圖才對得上),拿掉當週日曆的。"""
    return [e for e in calendar or [] if not any(same(row, e) for row in rows or [])]
