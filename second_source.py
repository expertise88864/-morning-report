"""重要行情的第二來源核對(使用者 2026-12-24:「重要數字用兩個來源比對」)。

12/24 的信只靠 Yahoo,它漏了一天,費半與 ADR 的漲跌連方向都寫反。這裡在預測開始前比對:
  * QQQ、SPY、台積電 ADR、費半、VIX:CNBC 報價的收盤與前收(一次請求)。收盤相同而漲跌不同 → 前收用
    CNBC;收盤就不同 → 無法判斷誰對,不改,信裡註明。
  * 加權指數:證交所每月歷史表。證交所是發布單位,涵蓋期間直接以它為準(含已存進歷史的前收)。
  * 本報自己前一次存下的收盤(2026-12-27):兩個來源的漲跌不同時的第三個證人。12/24 是 Yahoo 錯、12/26 是
    CNBC 的前收錯,前一天信裡的收盤兩次都是對的。
查不到就標「未核對」並沿用原值 —— 晨報不可斷。網路存取由呼叫端注入。
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import re

from session_calendar import with_replaced

#: 我們的代號 → CNBC 代號;費半與 VIX 在總經資料裡,其餘是美股報價。
SYMBOLS = {"QQQ": "QQQ", "SPY": "SPY", "TSM": "TSM", "SOX": ".SOX", "VIX": ".VIX"}
MACRO = {"SOX", "VIX"}
NAMES = {"QQQ": "QQQ", "SPY": "SPY", "TSM": "台積電 ADR", "SOX": "費半", "VIX": "VIX"}
_CNBC = "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
_TWSE = "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
            "Accept": "application/json"}
#: 收盤差距只剩捨入(`CLOSE_GAP`)才算同一個收盤,否則註明不同、不更正;收盤相同而漲跌幅差超過
#: `PCT_GAP` 個百分點,才把前收換成 CNBC 公布的數字。
CLOSE_GAP, PCT_GAP = 0.0004, 0.1
#: CNBC 在休市日會把指數的「前收」換成最近一天自己的收盤(12-26 實信:費半 -0.90%、VIX -5.48% 都被改成 0%)。
#: 前收等於收盤時它證明不了漲跌,不拿來更正。


def _float(value) -> float:
    return float(re.sub(r"[$,%\s]", "", str(value)))


def us_quotes(get) -> dict[str, tuple[str, float, float]]:
    """{代號: (交易日, 收盤, 前收)};`last` 是正規時段收盤,盤後價在另一個欄位,不使用。"""
    response = get(_CNBC, params={"symbols": "|".join(SYMBOLS.values()), "requestMethod": "itv", "noform": 1,
                                  "partnerId": 2, "fund": 1, "exthrs": 1, "output": "json"},
                   timeout=10, retries=1, headers=_HEADERS)
    response.raise_for_status()
    ours = {theirs: key for key, theirs in SYMBOLS.items()}
    out = {}
    for row in response.json()["FormattedQuoteResult"]["FormattedQuote"]:
        key = ours.get(str(row.get("symbol") or ""))
        try:
            quote = (dt.datetime.fromisoformat(row["last_time"]).date().isoformat(),
                     _float(row["last"]), _float(row["previous_day_closing"]))
        except (KeyError, TypeError, ValueError):
            continue
        if key and min(quote[1:]) > 0:
            out[key] = quote
    return out


def taiex_sessions(get, today: str, months: int = 3) -> dict[str, tuple[float, float]]:
    """{交易日: (開盤, 收盤)},證交所官方,只含今天以前。"""
    first = dt.date.fromisoformat(today).replace(day=1)
    out: dict[str, tuple[float, float]] = {}
    for _ in range(months):
        try:
            response = get(_TWSE, params={"date": first.strftime("%Y%m%d"), "response": "json"}, timeout=10,
                           headers=_HEADERS)
            response.raise_for_status()
            month_rows = {}
            for row in response.json().get("data") or []:
                year, month, day = row[0].split("/")
                month_rows[f"{int(year) + 1911}-{month}-{day}"] = (_float(row[1]), _float(row[4]))
            if any(min(value) <= 0 for value in month_rows.values()):
                raise ValueError("價格不是正數")
            if not month_rows and (first.year, first.month) != (int(today[:4]), int(today[5:7])):
                raise ValueError("整個月沒有資料")   # 只有本月初可能還沒有交易日
            out.update(month_rows)      # 整個月都讀得懂才採用
        except Exception as exc:  # noqa: BLE001 - 少一個月就不核對,見下
            print(f"[second-source] 證交所 {first:%Y-%m} 歷史查詢失敗: {type(exc).__name__}", flush=True)
            break       # 再往前的月份接不起來,中間會缺一整個月
        first = (first - dt.timedelta(days=1)).replace(day=1)
    return {day: value for day, value in sorted(out.items()) if day < today}


def _official_rows(rows: list, sessions: dict) -> list:
    """涵蓋期間整段換成證交所的日期與收盤;期間外維持原樣。"""
    first, last = min(sessions), max(sessions)
    return ([r for r in rows if r[0] < first] + [(day, close) for day, (_, close) in sessions.items()]
            + [r for r in rows if r[0] > last])


def _compare(name: str, row: dict | None, other: tuple[str, float, float]) -> str:
    """回傳 agreed／fixed／disagree／unchecked;fixed 時就地更正 `row` 的前收與漲跌幅。"""
    day, close, prev = other
    ours, session = (row or {}).get("close"), str((row or {}).get("session") or (row or {}).get("date") or "")
    if not row or row.get("error") or row.get("stale") or not ours or day != session:
        return "unchecked"
    if abs(close / ours - 1) > CLOSE_GAP:
        print(f"::warning::second_source_close_mismatch {name}: {ours} vs {close}", flush=True)
        return "disagree"
    if abs(prev / close - 1) < 1e-9 and row.get("change_pct") != 0:   # 自己沒算出漲跌(None)也不補成 0
        print(f"[second-source] {name}: 第二來源的前收等於收盤(休市日已換日),漲跌幅未核對", flush=True)
        return "unchecked"
    pct = (close / prev - 1) * 100
    if row.get("prev_close") and row.get("change_pct") is not None and abs(pct - row["change_pct"]) <= PCT_GAP:
        return "agreed"
    print(f"::warning::second_source_fixed {name}: {row.get('change_pct')}% -> {pct:.2f}%", flush=True)
    row.update(prev_close=round(prev, 4), change_pct=round(pct, 2), prev_source="cnbc")
    return "fixed"


def _rows(quotes: dict) -> dict:
    return {key: ((quotes.get("MACRO") or {}).get(key) if key in MACRO else quotes.get(key)) or {} for key in SYMBOLS}


def closes(quotes: dict) -> dict:
    """今天這封信的 {代號: [交易日, 收盤]},存進歷史給下一班當證人;有錯、過期或兩來源對不上的不存。"""
    doubt = (quotes.get("SECOND_SOURCE") or {}).get("disagree") or []
    return {key: [str(row.get("session") or row.get("date")), row["close"]] for key, row in _rows(quotes).items()
            if row.get("close") and (row.get("session") or row.get("date"))
            and not row.get("error") and not row.get("stale") and key not in doubt}


def recall(quotes: dict, history: list | None) -> list:
    """單日漲跌要等於「今天的收盤 ÷ 本報存過的前一個交易日收盤 − 1」;不符就以存過的為準。回傳改了哪些。

    兩個來源已經一致的不改(可能是分割,或本報那天存錯);收盤對不上的無法判斷,也不改。
    """
    fixed, status = [], quotes.get("SECOND_SOURCE") or {}
    settled = {*(status.get("agreed") or ()), *(status.get("disagree") or ())}
    try:
        from pandas import bdate_range

        import bar_gaps
        for key, row in _rows(quotes).items():
            day, close = str(row.get("session") or row.get("date") or ""), row.get("close")
            if key in settled or not close or not day or row.get("error") or row.get("stale"):
                continue
            last = dt.date.fromisoformat(day)
            shut = {d.date() for d in bar_gaps._NYSE.holidays(last - dt.timedelta(days=10), last)}
            days = [d.date() for d in bdate_range(last - dt.timedelta(days=10), last - dt.timedelta(days=1))]
            before = [d for d in days if d not in shut][-1].isoformat()
            known = [c[1] for c in ((r.get("us_closes") or {}).get(key) for r in with_replaced(history))
                     if isinstance(c, list) and len(c) == 2 and c[0] == before and c[1]]
            if not known or (key not in MACRO and row.get("prev_close") and abs(known[-1] / row["prev_close"] - 1) > 0.2):
                continue        # 個股與 ETF 差兩成以上是分割或減資,不是漏一天
            pct = (close / known[-1] - 1) * 100
            if row.get("change_pct") is not None and abs(pct - row["change_pct"]) <= PCT_GAP:
                continue
            print(f"::warning::price_memory_fixed {NAMES[key]}: {row.get('change_pct')}% -> {pct:.2f}%"
                  f"(本報 {before} 收盤 {known[-1]})", flush=True)
            row.update(prev_close=round(known[-1], 4), change_pct=round(pct, 2), prev_source="own")
            fixed.append(key)
    except Exception as exc:  # noqa: BLE001 - 晨報不可斷
        print(f"::warning::price_memory_failed:{type(exc).__name__}", flush=True)
    return fixed


def check(quotes: dict, get, today: str) -> None:
    """核對並就地更正 `quotes`;結果寫進 `quotes["SECOND_SOURCE"]`。任何失敗都不往外拋。"""
    result: dict[str, list] = {"agreed": [], "fixed": [], "disagree": [], "unchecked": []}
    quotes["SECOND_SOURCE"] = result
    try:
        with cf.ThreadPoolExecutor(2) as pool:
            taiex, us = pool.submit(taiex_sessions, get, today), pool.submit(us_quotes, get)
        try:
            others = us.result()
        except Exception as exc:  # noqa: BLE001 - 第二來源壞掉就是未核對
            print(f"[second-source] 美股第二來源查詢失敗: {type(exc).__name__}", flush=True)
            others = {}
        for key in SYMBOLS:
            row = (quotes.get("MACRO") or {}).get(key) if key in MACRO else quotes.get(key)
            result[_compare(key, row, others[key]) if key in others else "unchecked"].append(key)
        rows, sessions = (quotes.get("MARKET_HISTORY") or {}).get("TAIEX"), taiex.result()
        if rows and sessions:
            quotes["MARKET_HISTORY"]["TAIEX"] = _official_rows(rows, sessions)
        result["agreed" if rows and sessions else "unchecked"].append("TAIEX")
        print("[second-source] " + " ".join(f"{k}={','.join(v) or '-'}" for k, v in result.items()), flush=True)
    except Exception as exc:  # noqa: BLE001 - 晨報不可斷
        print(f"::warning::second_source_failed:{type(exc).__name__}", flush=True)


def note(quotes: dict) -> str:
    """兩個來源的收盤對不上、又無法判斷誰對時,寫在行情表下方。"""
    names = [NAMES[s] for s in (quotes.get("SECOND_SOURCE") or {}).get("disagree") or []]
    return f"{'、'.join(names)}在兩個資料來源的收盤價不同，數字請以交易所公布為準。" if names else ""


def official_taiex(history: list, opens: dict, closes: dict, get, today: str | None = None) -> int:
    """回填用的加權開盤／收盤改以證交所為準,並改正歷史裡已存錯的前收與開盤;回傳改了幾個欄位。

    12/24 那班用缺了 12/22 的日線回填,把 12/23 的前收存成 12/21 的收盤。
    """
    today = today or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date().isoformat()
    try:
        sessions = taiex_sessions(get, today)
        if not sessions:
            return 0
        days, fixed = list(sessions), 0
        for table in (opens, closes):
            for day in [d for d in table if days[0] <= d <= days[-1] and d not in sessions]:
                del table[day]      # 證交所沒有這一天:颱風等臨時休市的假日線
        opens.update({day: value[0] for day, value in sessions.items()})
        closes.update({day: value[1] for day, value in sessions.items()})
        for record in history or []:
            day = record.get("target_session_date")
            if day not in sessions or day == days[0]:
                continue
            truth = {"actual_open_taiex": sessions[day][0],
                     "actual_taiex_prev_close": sessions[days[days.index(day) - 1]][1]}
            for field, value in truth.items():
                if record.get(field) and abs(record[field] / value - 1) > 0.0005:
                    print(f"[second-source] 改正 {day} 的 {field}:{record[field]} → {value}", flush=True)
                    record[field], fixed = value, fixed + 1
        return fixed
    except Exception as exc:  # noqa: BLE001 - 核對失敗就沿用原本的回填
        print(f"[second-source] 加權歷史核對失敗: {type(exc).__name__}", flush=True)
        return 0
