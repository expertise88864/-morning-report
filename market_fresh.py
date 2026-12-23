"""總經列的資料新鮮度(2026-11-05 使用者:「接著查」的結論)。

存檔比對:亞股日線在 06:15 少最後一天,週二到週六的信一直顯示前兩個交易日的收盤;Yahoo 的
台幣日線也和官方對不上(11/04:Yahoo 32.733、期交所 32.821)。這裡只動總經列的顯示與 prompt,
00662 公允價與開盤預測用的匯率不經過這裡。任何失敗都回原值 —— 晨報不可斷。
"""
from __future__ import annotations

import datetime as dt
import math
from zoneinfo import ZoneInfo

import bar_gaps

#: 美股收盤後才跑,只有亞股會遇到日線少一天。
ASIA = {"N225", "KOSPI", "SSE"}
#: 這一班各亞股收盤的資料日(`latest_close` 寫入)。
_TRADED_ON: dict[str, str] = {}
_FX_URL = "https://openapi.taifex.com.tw/v1/DailyForeignExchangeRates"
#: OpenAPI 曾停更(2026-08-22 籌碼事故),太舊就不用;連假最長約 4 天。
_FX_MAX_AGE_DAYS = 4


def latest_close(name: str, ticker, bars, close: float, prev: float) -> tuple[float, float]:
    """回應裡的最新成交比日線新,就以它為收盤、日線最後一筆為前收。查不到就用日線。"""
    _TRADED_ON.pop(name, None)
    try:
        _TRADED_ON[name] = bars.index[-1].date().isoformat()
        meta = ticker.history_metadata or {}
        price, stamp = float(meta["regularMarketPrice"]), meta["regularMarketTime"]
        zone = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")
        traded = (stamp if isinstance(stamp, dt.datetime)
                  else dt.datetime.fromtimestamp(int(stamp), dt.timezone.utc)).astimezone(zone).date()
        last_bar = bars.index[-1].date()
        print(f"[macro-fresh] {name} 日線 {last_bar}={close} 最新成交 {traded}={price}", flush=True)
        if traded > last_bar and price > 0 and close and abs(price / close - 1) <= 0.2:
            _TRADED_ON[name] = traded.isoformat()
            # 日線漏了中間的交易日時,最後一筆不是前一日收盤(12-24 實信,日經 -1.3% 寫成 -2.0%)
            return price, (bar_gaps.previous_close(meta, price) if bar_gaps.missing_weekday(last_bar, traded) else None) or close
    except Exception as exc:  # noqa: BLE001 - 退回日線
        print(f"[macro-fresh] {name} 中繼資料不可用: {type(exc).__name__}", flush=True)
    return close, prev


def with_official_fx(macro: dict, get, today: dt.date | None = None) -> dict:
    """總經列的 USD/TWD 改用期交所官方每日匯率;抓不到、太舊或數字不合理就維持 Yahoo。"""
    today = today or dt.datetime.now(ZoneInfo("Asia/Taipei")).date()
    try:
        response = get(_FX_URL, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        rows = sorted((r for r in response.json() if r.get("USD/NTD")), key=lambda r: r["Date"])
        last, before = rows[-1], rows[-2]
        close, prev = float(last["USD/NTD"]), float(before["USD/NTD"])
        day = dt.datetime.strptime(last["Date"], "%Y%m%d").date()
        if not (math.isfinite(close) and math.isfinite(prev) and close > 0 and prev > 0):
            print(f"[macro-fresh] 期交所匯率不合理: {day} {close}/{prev}", flush=True)
            return macro
        pct = (close - prev) / prev * 100
        if (today - day).days > _FX_MAX_AGE_DAYS or day > today or abs(pct) > 5:
            print(f"[macro-fresh] 期交所匯率不採用: {day} {close}", flush=True)
            return macro
    except Exception as exc:  # noqa: BLE001 - 退回 Yahoo
        print(f"[macro-fresh] 期交所匯率不可用: {type(exc).__name__}", flush=True)
        return macro
    row = macro.get("USDTWD")
    if isinstance(row, dict) and not row.get("error"):
        row.update(close=round(close, 3), prev_close=round(prev, 3), change_pct=round(pct, 2),
                   source="TAIFEX", observed_on=day.isoformat())
    return macro


def check_futures(macro: dict, ticker) -> dict:
    """那指期、標普期的換月核對(判準在 `futures_roll`);壞掉就維持原值。"""
    try:
        import futures_roll
        return futures_roll.check(macro, ticker)
    except Exception as exc:  # noqa: BLE001 - 晨報不可斷
        print(f"[macro-fresh] 期貨換月核對失敗: {type(exc).__name__}", flush=True)
        return macro


def fx_for_prompt(quotes: dict) -> tuple:
    """分析要引用的 USD/TWD:總經列採用官方時用官方,否則維持原值。預測與公允價不經過這裡。"""
    row = (quotes.get("MACRO") or {}).get("USDTWD") or {}
    if row.get("source") == "TAIFEX":
        return row.get("close"), row.get("prev_close")
    return quotes.get("USDTWD"), quotes.get("USDTWD_prev")


def fx_label(macro: dict | None) -> str:
    """期交所在 06:15 常常還沒公布前一天的匯率:標出資料日,不讓舊值看起來像昨天收盤(11-06 實信)。"""
    row = (macro or {}).get("USDTWD") or {}
    day = str(row.get("observed_on") or "")
    return "台幣匯率 USD/TWD" + (f"（{day[5:].replace('-', '/')} 官方）" if row.get("source") == "TAIFEX" and day else "")


def fx_prompt_note(quotes: dict) -> str:
    row = (quotes.get("MACRO") or {}).get("USDTWD") or {}
    return f"(期交所 {row.get('observed_on')} 官方值,不一定是昨日)" if row.get("source") == "TAIFEX" else ""


def traded_on(name: str) -> dict:
    return {"observed_on": _TRADED_ON[name]} if name in ASIA and name in _TRADED_ON else {}


def asia_label(name: str, label: str, macro: dict | None, today: dt.date | None = None) -> str:
    """亞股休市時收盤是更早的日子:資料日早於上一個平日就標出來(11-24 實信,日股 11/23 休市)。"""
    if name not in ASIA:   # 美債也有 observed_on,另有自己的資料日標示(外審 PR #65)
        return label
    today = today or dt.datetime.now(ZoneInfo("Asia/Taipei")).date()
    previous = today - dt.timedelta(days={0: 3, 6: 2}.get(today.weekday(), 1))
    day = str(((macro or {}).get(name) or {}).get("observed_on") or "")
    if day == today.isoformat():   # 晚跑(補寄)時亞股已開盤:數字是今天盤中,不是收盤(11-26 實信)
        return label + "（今日盤中）"
    return label + (f"（{day[5:].replace('-', '/')} 收盤）" if day and day < previous.isoformat() else "")


def margin_card_text(margin: dict | None, session: str = "") -> str:
    """廣度卡固定顯示大盤融資餘額(先前只給模型,沒提到信裡就看不到)。
    融資資料查不到會往前退:日期和卡片的上一交易日不同時要標出來(外審 PR #43)。"""
    balance = (margin or {}).get("margin_balance_100m_twd")
    if not balance:
        return ""
    change, day = margin.get("margin_change_100m_twd"), str(margin.get("date") or "").replace("/", "-")
    label = f"（{day[5:].replace('-', '/')} 資料）" if day and day != str(session or "") else ""
    return f"<br>融資餘額{label} <b>{balance:,.1f} 億</b>" + (f"（{change:+,.1f} 億）" if change is not None else "")
