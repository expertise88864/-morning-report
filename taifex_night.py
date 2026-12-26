"""夜盤台指期的備援(2026-12-26 使用者:「可以找其他來源」)。

期交所官網擋程式(見 `taifex_open`),官方開放資料又要到早上六點半左右才更新,趕不上 06:00 的信。
主要用鉅亨的台指期報價:清晨 05:00 一收盤就有,而且附成交時間。FinMind 的每日行情(專案原本就在用)
負責核對漲跌基準;鉅亨不能用時,它已經更新的話就改用它。12/24 那一夜三方相同:37,988 點、-0.78%。
官方的漲跌基準是前一個日盤的**結算價**,兩個來源都是,所以和原本官網的數字是同一個口徑。
"""
from __future__ import annotations

import datetime as dt
import re

_QUOTE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/TWF:TXF:FUTURES"
_DAILY = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanFuturesDaily&data_id=TX&start_date="
_TPE = dt.timezone(dt.timedelta(hours=8))
LOOKBACK_DAYS = 16      # 蓋過最長的農曆年休市
LIMIT_PCT = 10.0        # 台指期單日漲跌幅上限
#: 鉅亨報價欄位代號
_LAST, _CHANGE, _REFERENCE, _TIME = "6", "11", "21", "200007"


def _json(get, url: str) -> list[dict]:
    reply = get(url, timeout=(5, 20), retries=1, headers={"User-Agent": "Mozilla/5.0"})
    reply.raise_for_status()
    payload = reply.json()
    data = payload.get("data") if isinstance(payload, dict) else None
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _tried(what: str, call, empty):
    try:
        return call()
    except Exception as exc:  # noqa: BLE001 - 少一個訊號不可讓晨報斷
        print(f"[taifex_night] {what}失敗: {type(exc).__name__}", flush=True)
        return empty


def _months(rows: list[dict]) -> list[dict]:
    """只留日期正常、單一月份的契約(價差組合有「/」、週契約有 W)。沒有日期的列不可用:「None」比任何日期都大。"""
    return [r for r in rows if len(str(r.get("contract_date"))) == 6 and str(r["contract_date"]).isdigit()
            and re.fullmatch(r"\d{4}-\d\d-\d\d", str(r.get("date")))]


def _last_session(spots: dict, rows: list[dict]) -> str:
    """最近一個有日盤的交易日(西元,YYYY-MM-DD):證交所與 FinMind 取較新的。"""
    days = [f"{int(d[:3]) + 1911}-{d[3:5]}-{d[5:]}" for d in map(str, spots or {}) if d.isdigit() and len(d) == 7]
    return max(days + [r["date"] for r in rows if r.get("trading_session") == "position"], default="")


def _from_quote(rows: list[dict], session: str, settled: list[float]) -> dict:
    row = rows[0] if rows else {}
    last, change, reference, stamp = (float(row.get(k) or 0) for k in (_LAST, _CHANGE, _REFERENCE, _TIME))
    if last <= 1000 or reference <= 1000 or not stamp:
        return {}
    at = dt.datetime.fromtimestamp(stamp, _TPE)
    if at.date() != dt.date.fromisoformat(session) + dt.timedelta(days=1) or not 240 <= at.hour * 60 + at.minute <= 310:
        print(f"[taifex_night] 鉅亨最後成交 {at:%m/%d %H:%M} 不是 {session} 那一夜的收盤,不採用", flush=True)
        return {}
    pct = (last / reference - 1) * 100
    if abs(last - change - reference) > 1 or round(abs(pct), 2) > LIMIT_PCT:   # 剛好漲停會算成 10.000000000000009
        print("::warning::taifex_night_quote_inconsistent", flush=True)
        return {}
    if settled and all(abs(reference - price) > 1 for price in settled):
        print(f"::warning::taifex_night_reference_mismatch {reference} 不在前一日結算價 {settled[:3]}", flush=True)
        return {}
    return {"date": f"{at:%Y/%m/%d}", "day_close": None, "night_close": last, "night_pct": round(pct, 2), "source": "cnyes"}


def _from_daily(rows: list[dict], session: str, today: dt.date) -> dict:
    """期交所把夜盤記在**下一個**交易日;同一天有好幾個月份時取成交量最大的。
    早上最新的那一夜一定記在今天或以後:認不出最近交易日時,也不可拿前幾天的夜盤頂替(外審 PR #117)。"""
    after = [r for r in rows if r.get("trading_session") == "after_market" and r["date"] > session and r["date"] >= today.isoformat()
             and (r.get("close") or 0) > 1000 and (r.get("volume") or 0) > 0]
    if not after:
        return {}
    first = min(r["date"] for r in after)
    row = max((r for r in after if r["date"] == first), key=lambda r: r["volume"])
    pct = float(row["spread_per"])
    if abs(pct) > LIMIT_PCT:
        return {}
    return {"date": first.replace("-", "/"), "day_close": None, "night_close": float(row["close"]),
            "night_pct": round(pct, 2), "source": "finmind"}


def fetch(get, spots: dict, today: dt.date) -> dict:
    """最近一夜的收盤與漲跌幅;欄位與官網版相同。`spots` 是證交所 {民國日期: 加權收盤}。查不到回空字典。"""
    start = (today - dt.timedelta(days=LOOKBACK_DAYS)).isoformat()
    rows = _tried("FinMind ", lambda: _months(_json(get, _DAILY + start)), [])
    session = _last_session(spots, rows)
    if not session:
        return {}
    settled = [float(r["settlement_price"]) for r in rows if r.get("date") == session
               and r.get("trading_session") == "position" and (r.get("settlement_price") or 0) > 1000]
    out = (_tried("鉅亨報價", lambda: _from_quote(_json(get, _QUOTE), session, settled), {})
           or _tried("FinMind 夜盤", lambda: _from_daily(rows, session, today), {}))
    if out:
        print(f"[taifex_night] {out['date']} 夜盤 {out['night_close']:.0f}({out['night_pct']:+.2f}%,{out['source']}"
              f"{',基準已核對' if settled else ',基準未核對'})", flush=True)
    return out
