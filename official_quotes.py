"""個股行情的日期核對:用到的價格必須真的屬於上一個交易日。

2026-12-22 拿證交所每日行情逐日比對,發現 model_history 有一批交易日整批存成別天的價格:
  * 清晨太早跑(12-02 00:34):證交所每日檔與 Yahoo 都還停在前一天。
  * 盤中補跑(12-16 11:36):Yahoo 最後一根是**當天盤中**,被當成昨天的收盤。
每日檔每一列都帶 `Date`,只是從來沒有人核對。這份歷史同時是模型訓練標籤、選股回測與五檔成績
的價格來源,而錯的價格看起來完全正常。

本模組不 import morning_report;網路存取一律由呼叫端注入。
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import time
from typing import Callable, Optional

import pandas as pd

import tw_holidays

DAY_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
#: 已逐日與證交所比對、確認個股價格或加權收盤存錯的交易日;核對更正後記 `quotes_checked`。
KNOWN_WRONG_SESSIONS = frozenset({
    "2025-09-26", "2026-03-20", "2026-04-08", "2026-06-03", "2026-06-11", "2026-06-12",
    "2026-06-15", "2026-06-16", "2026-06-17", "2026-06-18", "2026-06-22", "2026-07-01",
    "2026-07-09", "2026-07-13", "2026-07-15", "2026-07-16", "2026-07-20", "2026-07-22",
    "2026-07-23", "2026-07-27", "2026-07-28", "2026-07-30", "2026-08-03", "2026-08-04",
    "2026-08-06", "2026-08-10", "2026-08-12", "2026-08-13", "2026-08-17", "2026-09-01",
    "2026-09-09", "2026-09-22", "2026-09-30", "2026-10-05", "2026-10-06", "2026-10-22",
    "2026-10-27", "2026-11-10", "2026-11-18", "2026-11-25", "2026-12-01", "2026-12-02",
    "2026-12-03", "2026-12-08", "2026-12-15",
})
#: 這一天(含)之後的每個交易日都在隔天再核對一次。
AUDIT_FROM = "2026-12-16"
#: 一班最多核對幾天(每天一次請求);做不完的下一班接著做。
CHECKS_PER_RUN = 12
#: 連續核對之間的間隔(秒):證交所會限流,被擋下會連累同一班後面的抓取。
PAUSE_SECONDS = 2.0

#: 本班應該用哪一天的行情(`expect` 填)與實際核對到的日期(`ensure` 填)。
EXPECTED: Optional[str] = None
VERIFIED: Optional[str] = None
_ROWS: list = []


def _num(value) -> Optional[float]:
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def expect(target_session_day: dt.date) -> None:
    """本班的行情應屬於目標交易日的上一個交易日。"""
    global EXPECTED, VERIFIED, _ROWS
    EXPECTED, VERIFIED, _ROWS = tw_holidays.previous_session(target_session_day).isoformat(), None, []


def feed_session(rows) -> Optional[str]:
    """每日檔自帶的資料日期(`"1151221"` → `"2026-12-21"`);讀不出來回 None。"""
    for row in rows if isinstance(rows, list) else []:
        raw = str(row.get("Date") or "") if isinstance(row, dict) else ""
        if re.fullmatch(r"\d{7}", raw):
            try:
                return dt.date(int(raw[:3]) + 1911, int(raw[3:5]), int(raw[5:])).isoformat()
            except ValueError:
                return None
    return None


def _day_table(payload: dict) -> tuple[list[str], list]:
    for table in reversed((payload or {}).get("tables") or []):
        fields = [str(f) for f in table.get("fields") or []]
        if any("證券代號" in f for f in fields) and any("收盤價" in f for f in fields):
            return fields, table.get("data") or []
    return [], []


def _records(payload: dict) -> list[dict]:
    """盤後行情表 → 具名欄位;`change` 已帶正負號。"""
    fields, data = _day_table(payload)

    def at(token: str) -> Optional[int]:
        return next((i for i, f in enumerate(fields) if token in f), None)

    index = {name: at(token) for name, token in (
        ("code", "證券代號"), ("name", "證券名稱"), ("volume", "成交股數"),
        ("trade_value", "成交金額"), ("open", "開盤價"), ("high", "最高價"), ("low", "最低價"),
        ("close", "收盤價"), ("sign", "漲跌(+/-)"), ("change", "漲跌價差"))}
    out = []
    for raw in data:
        row = {k: (raw[i] if i is not None and i < len(raw) else None) for k, i in index.items()}
        change = _num(row["change"])
        sign = re.sub(r"<[^>]*>", "", str(row.pop("sign") or "")).strip()
        row["change"] = -change if change and sign == "-" else change
        row["code"] = str(row["code"] or "").strip()
        row["name"] = str(row["name"] or row["code"]).strip()
        for key in ("volume", "trade_value", "open", "high", "low", "close"):
            row[key] = _num(row[key])
        out.append(row)
    return out


def taiex_close(payload: dict) -> Optional[float]:
    """同一份盤後資料裡的加權指數收盤。"""
    for table in (payload or {}).get("tables") or []:
        for row in table.get("data") or []:
            if row and str(row[0]).strip() == "發行量加權股價指數":
                return _num(row[1])
    return None


def fetch_payload(session: str, get: Callable) -> dict:
    """證交所指定日期的盤後行情(個股與指數)。"""
    r = get(DAY_URL, params={"response": "json", "date": session.replace("-", ""),
                             "type": "ALLBUT0999"}, timeout=20,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    r.raise_for_status()
    payload = r.json() or {}
    if payload.get("tables") and str(payload.get("date") or "") != session.replace("-", ""):
        raise ValueError(f"回應日期是 {payload.get('date')},不是 {session}")
    return payload


def parse_day(payload: dict) -> list[dict]:
    """四碼上市股票的精簡行情(歷史回填與修復用)。"""
    keep = ("code", "name", "volume", "trade_value", "open", "close")
    return [{k: row[k] for k in keep} for row in _records(payload)
            if re.fullmatch(r"\d{4}", row["code"]) and row["close"]]


def _as_feed(payload: dict, session: str) -> list[dict]:
    """盤後行情表 → 與每日檔同樣的欄位(含 ETF),下游不必知道換了來源。"""
    day = dt.date.fromisoformat(session)
    roc = f"{day.year - 1911}{day:%m%d}"
    names = {"Code": "code", "Name": "name", "TradeVolume": "volume", "TradeValue": "trade_value",
             "OpeningPrice": "open", "HighestPrice": "high", "LowestPrice": "low",
             "ClosingPrice": "close", "Change": "change"}
    return [{"Date": roc, **{k: ("" if row[v] is None else str(row[v])) for k, v in names.items()}}
            for row in _records(payload) if row["code"]]


def ensure(rows, get: Callable, degraded: list) -> list:
    """`_ensure` 的結果另外留一份,給 `close_on` 用。"""
    global _ROWS
    _ROWS = _ensure(rows, get, degraded)
    return _ROWS


def close_on(session: str, code: str) -> Optional[float]:
    """已核對是 `session` 那天的證交所收盤;日期沒核對到就是 None,不拿別天的價格充數。"""
    if not session or VERIFIED != session:
        return None
    mine = [row for row in _ROWS if str(row.get("Code") or "").strip() == code and feed_session([row]) == session]      # 同一批裡個別檔可能是舊的
    return (_num(mine[0].get("ClosingPrice")) or None) if mine else None


def _ensure(rows, get: Callable, degraded: list) -> list:
    """每日檔不是應有的那一天時,改抓證交所該日的盤後行情。

    該日查無資料代表那天沒開盤(颱風等臨時休市不在休市日表),每日檔就是最近一個交易日。
    兩邊都拿不到正確日期時沿用原資料並記降級 —— 信照寄,但歷史會標成未核對、之後自動修復。
    """
    global VERIFIED
    got = feed_session(rows)
    if not EXPECTED or got == EXPECTED:
        VERIFIED = got
        return rows
    try:
        payload = fetch_payload(EXPECTED, get)
        fixed = _as_feed(payload, EXPECTED)
        if fixed:
            print(f"[quotes] 每日檔是 {got},應為 {EXPECTED};已改用證交所該日行情", file=sys.stderr)
            VERIFIED = EXPECTED
            return fixed
        if got and got < EXPECTED and "沒有符合" in str(payload.get("stat")):
            print(f"[quotes] {EXPECTED} 沒有開盤,最近交易日是 {got}", file=sys.stderr)
            VERIFIED = got
            return rows
    except Exception as exc:            # noqa: BLE001 - 核對失敗不得中斷晨報
        print(f"[quotes] {EXPECTED} 行情補抓失敗: {type(exc).__name__}", file=sys.stderr)
    degraded.append("quotes:wrong_session")
    print(f"::warning::[quotes] 個股行情日期不符:應為 {EXPECTED},拿到 {got}", file=sys.stderr)
    return rows


def unverified(session: Optional[str]) -> bool:
    """本班的行情沒有核對到是 `session` 這一天。"""
    return bool(EXPECTED) and VERIFIED != session


def align(bars: pd.DataFrame, code: str, rows) -> pd.DataFrame:
    """`_align` 的安全外殼:一檔對齊失敗就沿用原資料,不可讓整個股票池跟著消失。"""
    try:
        return _align(bars, code, rows)
    except Exception as exc:            # noqa: BLE001
        print(f"[quotes] {code} 日 K 對齊失敗,沿用原資料: {type(exc).__name__}", file=sys.stderr)
        return bars


def _align(bars: pd.DataFrame, code: str, rows) -> pd.DataFrame:
    """Yahoo 日 K 對齊到已核對的交易日:去掉更晚的盤中 K 棒,缺的那天用證交所補上。

    同一天兩邊都有時只校正開收盤價,成交量維持 Yahoo —— 兩邊的成交量口徑不同
    (證交所含盤後與零股),只換最後一天會讓量比整批偏高。
    """
    if not EXPECTED or bars is None or not len(bars):
        return bars
    day = pd.Timestamp(VERIFIED or EXPECTED)
    index = bars.index.tz_localize(None) if getattr(bars.index, "tz", None) else bars.index
    bars = bars[index.normalize() <= day].copy()
    row = next((r for r in rows or [] if str(r.get("Code") or "").strip() == code), None)
    close = _num((row or {}).get("ClosingPrice"))
    if not (VERIFIED and close and len(bars)):
        return bars
    values = {"Open": _num(row.get("OpeningPrice")), "High": _num(row.get("HighestPrice")),
              "Low": _num(row.get("LowestPrice")), "Close": close}
    last = bars.index[-1]
    if last.tz_localize(None).normalize() != day:
        last = day.tz_localize(last.tz) if last.tz else day
        values["Volume"] = _num(row.get("TradeVolume"))
    for column, value in values.items():
        if column in bars.columns and value:
            bars.loc[last, column] = value
    return bars


def _repair_record(record: dict, day_rows: list[dict], prior: list[dict]) -> None:
    """用證交所該日行情覆寫價格,並由前面的收盤重算價格衍生欄位;其他特徵不動。"""
    official = {row["code"]: row for row in day_rows}
    for code in list((record.get("label_prices") or {})):
        if code in official:
            record["label_prices"][code] = {k: official[code][k] for k in ("close", "open")}
        else:
            del record["label_prices"][code]
    for code, stock in (record.get("stocks") or {}).items():
        row = official.get(code)
        if not row:
            continue                    # 當天沒有成交價(停牌):下方整筆移除
        close = row["close"]
        closes = [((p.get("stocks") or {}).get(code) or (p.get("label_prices") or {}).get(code)
                   or {}).get("close") for p in prior]

        def pct(base):
            return round((close / base - 1) * 100, 2) if base else None
        window = closes[-19:] + [close]
        stock.update(
            open=row["open"], close=close, volume=row["volume"], trade_value=row["trade_value"],
            day_pct=pct(closes[-1] if closes else None),
            pct_5d=pct(closes[-5] if len(closes) >= 5 else None),
            ma20_dist_pct=(pct(sum(window) / 20) if len(window) == 20 and all(window) else None))
    record["stocks"] = {c: s for c, s in (record.get("stocks") or {}).items() if c in official}
    # 拿掉價格後,前五日名單可能不再到齊;還標成完整的話,訓練會悄悄少掉那幾檔(倖存者偏誤)
    needed = {str(code) for p in prior[-5:] for code in (p.get("stocks") or {})}
    if record.get("label_prices_complete") and not needed <= set(record.get("label_prices") or {}):
        record["label_prices_complete"] = False


def trusted(record: dict) -> bool:
    """這一天的價格可以拿來進場與結算(未核對、或已知錯誤而還沒修好的不行)。"""
    return not record.get("quotes_unverified") and (
        record.get("session_date") not in KNOWN_WRONG_SESSIONS or bool(record.get("quotes_checked")))


def _prices_differ(record: dict, day_rows: list[dict]) -> bool:
    official = {row["code"]: row for row in day_rows}
    for source in ("stocks", "label_prices"):
        for code, stock in (record.get(source) or {}).items():
            row = official.get(code)
            if not row and re.fullmatch(r"\d{4}", str(code)) and stock.get("close"):
                return True             # 那天沒有成交,存著的一定是別天的價格
            if row and any(stock.get(k) and row[k] and abs(stock[k] / row[k] - 1) > 0.0005
                           for k in ("open", "close")):
                return True
    return False


def repair(existing: dict[str, dict], get: Callable, errors: list) -> int:
    """拿證交所該日行情核對歷史,不符就更正;每個交易日只核對一次。回傳更正了幾天。

    先處理已知錯誤與未核對的日子(由舊到新,衍生欄位才會用到已修好的前幾天),
    再核對 `AUDIT_FROM` 之後的新交易日 —— 往後再有同類錯誤,隔天就會被抓到。
    """
    ordered = sorted(existing)
    pending = [d for d in ordered if not existing[d].get("quotes_checked")]
    first = [d for d in pending if d in KNOWN_WRONG_SESSIONS or existing[d].get("quotes_unverified")]
    todo = first + [d for d in pending if d >= AUDIT_FROM and d not in first]
    fixed = []
    for i, day in enumerate(todo[:CHECKS_PER_RUN]):
        record = existing[day]
        if i:
            time.sleep(PAUSE_SECONDS)
        try:
            payload = fetch_payload(day, get)
            rows, taiex = parse_day(payload), taiex_close(payload)
        except Exception as exc:        # noqa: BLE001 - 核對不了就下一班再試
            errors.append(f"quotes {day}: {type(exc).__name__}")
            continue
        if not rows or not taiex:
            errors.append(f"quotes {day}: empty")
            continue
        wrong_prices = _prices_differ(record, rows)
        if wrong_prices:
            at = ordered.index(day)
            _repair_record(record, rows, [existing[d] for d in ordered[max(0, at - 19):at]])
            for later in ordered[at + 1:at + 20]:
                existing[later].pop("momentum_checked", None)   # 後面 19 天的漲幅與均線都用到這一天
        if wrong_prices or abs((record.get("taiex_close") or 0) - taiex) > 0.02:
            record["taiex_close"] = taiex
            fixed.append(day)
        record["quotes_checked"] = True
        record.pop("quotes_unverified", None)
    if fixed:
        print(f"[quotes] 歷史價格與證交所不符,已更正 {len(fixed)} 天: {', '.join(fixed)}")
    return len(fixed)
