"""加權指數預測的對照值:開盤後第一分鐘(09:01)的指數(使用者 2026-12-24 同意)。

證交所公布的「開盤指數」是 09:00 的快照,當時多數股票還沒成交,指數幾乎等於昨收;拿它對答案,
會讓「直接用昨收」看起來很準、預測看起來很差。這裡改用證交所每 5 秒指數統計的 09:01 那一筆,
存成歷史欄位 `actual_0901_taiex`。查不到時暫用官方開盤指數,隔天再補。
只影響成績與參考區間,不影響預測公式與選股。網路存取由呼叫端注入。
"""
from __future__ import annotations

FIELD, CLOCK = "actual_0901_taiex", "09:01:00"
_URL = "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_INDEX"
#: 每次最多補幾天(證交所會擋密集查詢)。平日只缺前一個交易日。
MAX_PER_RUN = 3
#: 本次執行已查到的值:校準、帳本結算與存檔用同一份,不重查,後面查詢失敗也不會遺失。
_FOUND: dict[str, float] = {}


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def actual(record: dict | None) -> float | None:
    """這個交易日拿來對答案的加權指數。"""
    record = record or {}
    return _number(record.get(FIELD)) or _number(record.get("actual_open_taiex"))


def fetch(get, day: str) -> float | None:
    """證交所 `day`(YYYY-MM-DD)09:01:00 的發行量加權股價指數;沒有那一筆就回 None。"""
    response = get(_URL, params={"date": day.replace("-", ""), "response": "json"}, timeout=15)
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or str(body.get("date") or "") != day.replace("-", ""):
        return None         # 回了別天的資料就不採用
    column = next((i for i, name in enumerate(body.get("fields") or []) if "發行量加權" in str(name)), None)
    for row in (body.get("data") or []) if column is not None else []:
        if row[0] == CLOCK:
            return float(str(row[column]).replace(",", ""))
    return None


def backfill(history: list | None, get, today: str) -> int:
    """補上已開盤交易日的 09:01 指數,新的優先;回傳補了幾筆。失敗就留到下次,晨報不可斷。"""
    waiting: dict = {}
    for record in history or []:
        day, opened = str(record.get("target_session_date") or ""), _number(record.get("actual_open_taiex"))
        if day and day < today and FIELD not in record:
            waiting.setdefault(day, []).append((record, opened or _number(record.get("pred_taiex")), bool(opened)))
    newest = max(waiting, default="")
    filled = asked = 0
    for day in sorted(waiting, reverse=True):
        # 還沒回填官方開盤的只查最近一天(校準在回填之前);更早仍沒有的是休市日,不查
        rows = waiting[day]
        if not any(near for _, near, _ in rows) or (day != newest and not any(opened for _, _, opened in rows)):
            continue
        if day not in _FOUND:
            if asked >= MAX_PER_RUN:
                break
            asked += 1
            try:
                value = fetch(get, day)
            except Exception as exc:  # noqa: BLE001 - 少一天對照值不可讓晨報斷
                print(f"[index-open] {day} 09:01 指數查詢失敗: {type(exc).__name__}", flush=True)
                asked = MAX_PER_RUN     # 被擋或斷線時不連續重試;已查到的日子照樣寫入
                continue
            if not value:
                continue
            _FOUND[day] = value
        value = _FOUND[day]
        for record, near, _ in rows:
            if near and abs(value / near - 1) < 0.1:
                record[FIELD], filled = value, filled + 1
    return filled
