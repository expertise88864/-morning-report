"""期交所官方開放資料 API:官網報表下載被擋時的備援(2026-12-26 實信)。

12/26 起 www.taifex.com.tw 對程式一律回 403(人機驗證頁),外資台指期未平倉、夜盤與期現貨價差整段缺席,
立場少了一項。官網的驗證不繞過;期交所另有給程式用的 openapi.taifex.com.tw,同一天的未平倉與近月結算價
都查得到(12/24 兩邊同為 -99,484 口、38,287 點)。
只採用「等於最近一個交易日」的資料:這個 API 曾落後兩天(2026-08-22),舊值不可冒充昨天的部位。
夜盤不能用它:早上六點半左右才更新,而且只到前一個交易日的夜盤(改用 `taifex_night`)。
"""
from __future__ import annotations

import sys

_BASE = "https://openapi.taifex.com.tw/v1/"
_OI = _BASE + "MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate"
_DAILY = _BASE + "DailyMarketReportFut"
_ROLES = (("外資", "foreign_oi_net"), ("投信", "invest_oi_net"), ("自營", "dealer_oi_net"))


def blocked(response, what: str) -> bool:
    """官網回 403 就停手:逐日重試只會多打十幾次同樣會被擋的請求。"""
    if getattr(response, "status_code", 200) != 403:
        return False
    print(f"::warning::taifex_site_blocked:{what}(官網回 403,改用開放資料或從缺)", flush=True)
    return True


def _rows(get, url: str) -> list[dict]:
    reply = get(url, timeout=(5, 20), retries=1, headers={"User-Agent": "Mozilla/5.0"})
    reply.raise_for_status()
    data = reply.json()
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _number(value) -> float | None:
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def _latest(spots: dict) -> tuple[str, str]:
    """最近一個交易日:(民國 1151224, 西元 20261224)。"""
    roc = max((str(day) for day in spots or {} if str(day).isdigit() and len(str(day)) == 7), default="")
    return roc, f"{int(roc[:3]) + 1911}{roc[3:]}" if roc else ""


def _slashed(day: str) -> str:
    return f"{day[:4]}/{day[4:6]}/{day[6:]}"


def foreign_oi(get, spots: dict) -> dict:
    """三大法人台指期未平倉淨額(口)。`spots` 是證交所 {民國日期: 加權收盤},用來認最近一個交易日。"""
    try:
        _, day = _latest(spots)
        out = {}
        for row in _rows(get, _OI) if day else []:
            if str(row.get("Date")) != day or str(row.get("ContractCode")).strip() not in ("臺股期貨", "台股期貨"):
                continue
            field = next((name for role, name in _ROLES if role in str(row.get("Item"))), None)
            lots = _number(row.get("OpenInterest(Net)"))
            if field and lots is not None:
                out[field] = int(lots)
        if "foreign_oi_net" not in out:
            print(f"[taifex] 開放資料沒有 {day or '最近交易日'} 的三大法人未平倉", file=sys.stderr)
            return {}
        print(f"[taifex] {_slashed(day)} 外資台指期淨未平倉 = {out['foreign_oi_net']:+d} 口(開放資料)")
        return {"date": _slashed(day), **out}
    except Exception as exc:  # noqa: BLE001 - 少一段籌碼不可讓晨報斷
        print(f"[taifex] 開放資料的三大法人未平倉失敗: {type(exc).__name__}", file=sys.stderr)
        return {}


def basis(get, spots: dict) -> dict:
    """近月台指期日盤結算價與同一天現貨收盤的差;欄位與官網版相同。"""
    try:
        roc, day = _latest(spots)
        months = {}
        for row in _rows(get, _DAILY) if day else []:
            month, price = str(row.get("ContractMonth(Week)") or "").strip(), _number(row.get("SettlementPrice"))
            if (str(row.get("Date")) == day and row.get("Contract") == "TX" and row.get("TradingSession") == "一般"
                    and month.isdigit() and price and price > 1000):      # 週契約有 W、價差組合有 /,都不是純數字
                months[month] = price
        if not months:
            return {}
        month, spot = min(months), spots[roc]
        diff = round(months[month] - spot)
        print(f"[taifex_basis] {_slashed(day)} 近月{month} 期 {months[month]:.0f} vs 現貨 {spot:.0f} = {diff:+d} 點(開放資料)")
        return {"date": _slashed(day), "fut_month": month, "fut_settle": round(months[month], 0), "spot": spot,
                "diff": diff, "div_season": day[4:6] in ("06", "07", "08", "09")}
    except Exception as exc:  # noqa: BLE001 - 同上
        print(f"[taifex_basis] 開放資料失敗: {type(exc).__name__}", file=sys.stderr)
        return {}
