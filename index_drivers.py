"""誰推動了指數:台積電一檔貢獻幾點、其他股票合起來漲跌多少,以及櫃買指數有沒有走不同方向(2026-12-28 使用者同意)。

12/14 與 12/18 加權收紅,扣掉台積電其他股票合起來卻是跌的;只看漲跌家數會漏掉這種日子。股數與收盤價都是證交所
公開資料(主程式已經抓好的快取),櫃買指數來自櫃買中心。全部股票的貢獻加起來要對得上指數漲跌才寫。不進計分與預測。
"""
from __future__ import annotations

import market_rules

TPEX = "https://www.tpex.org.tw/openapi/v1/tpex_index"
MAX_GAP, OTC_GAP = 0.03, 1.0


def _number(text) -> float | None:
    try:
        return float(str(text).replace(",", "").strip())
    except ValueError:
        return None


def _roc(day: str) -> str:
    """「2026-12-24」→「1151224」(證交所 OpenAPI 的日期)。"""
    return f"{int(day[:4]) - 1911}{day[5:7]}{day[8:10]}"


def drivers(rows: list | None, listed: dict | None, close: float | None, pct: float | None, session: str, tsmc: list | None = None,
            index: list | None = None) -> dict:
    """`{"points", "tsmc", "rest"}`:加權漲跌點數、台積電貢獻點數、其他股票合計漲跌 %。任何一項對不上回空字典。

    `tsmc` 是台積電的 [(日期, 收盤)];證交所的「漲跌」在除息日是和參考價比,和前一天收盤對不上時整句不寫。
    """
    if not (rows and listed and close and pct is not None and len(session) == 10):
        return {}
    before = close / (1 + pct / 100)
    closes = sorted((str(d)[:10], float(v)) for d, v in index or [])      # 漲跌幅只有兩位小數,回推會差 1 點(12-30:904 寫成 905)
    exact = next((v for d, v in reversed(closes) if d < session), None)
    if exact and any(d == session for d, _ in closes) and abs(exact / before - 1) < 0.0002:
        before = exact
    total = moved = 0.0
    own = None
    for row in rows:
        code, price, change = str(row.get("Code") or "").strip(), _number(row.get("ClosingPrice")), _number(row.get("Change"))
        shares = (listed.get(code) or {}).get("shares")
        if str(row.get("Date") or "") != _roc(session) or not shares or price is None or change is None:
            continue
        total += shares * price
        moved += shares * change
        if code == "2330":
            own = (shares, price, change)
    if not own or not total:
        return {}
    unit, points = close / total, close - before           # 每 1 元市值等於幾點
    if abs(moved * unit - points) > max(MAX_GAP * abs(points), 0.0005 * close):
        print(f"[index] 個股貢獻合計 {moved * unit:.0f} 點,指數 {points:.0f} 點,對不上就不寫", flush=True)
        return {}
    past = {str(d)[:10]: float(v) for d, v in tsmc or []}
    earlier = [d for d in sorted(past) if d < session]
    if past.get(session) and earlier and abs(own[1] - own[2] - past[earlier[-1]]) > 0.6:
        return {}
    mine, weight = own[0] * own[2] * unit, own[0] * (own[1] - own[2]) * unit
    return {"date": session, "points": round(points), "tsmc": round(mine), "rest": round((points - mine) / (before - weight) * 100, 2)}


def otc(get, session: str, pct: float | None) -> dict:
    """櫃買指數和加權差 1 個百分點以上,或一漲一跌時才回。"""
    if pct is None:
        return {}
    rows = get(TPEX, timeout=15, headers={"User-Agent": "Mozilla/5.0"}).json()
    row = next((r for r in rows if isinstance(r, dict) and r.get("Date") == session.replace("-", "")), None) if isinstance(rows, list) else None
    close, change = (_number(row.get(k)) for k in ("Close", "Change")) if row else (None, None)
    if not close or change is None or close == change:
        return {}
    own = change / (close - change) * 100
    opposite = own * pct < 0 and min(abs(own), abs(pct)) >= 0.1
    return {"close": close, "pct": round(own, 2)} if opposite or abs(own - pct) >= OTC_GAP else {}


def load(get, quotes: dict, rows: list | None, listed: dict | None) -> dict:
    session, pct = str(quotes.get("LAST_TRADING_SESSION") or "")[:10], quotes.get("TAIEX_SESSION_PCT")
    out: dict = {}
    for name, step in (("drivers", lambda: drivers(rows, listed, (quotes.get("TAIEX_PRED") or {}).get("last_close"), pct, session,
                                                   (quotes.get("MARKET_HISTORY") or {}).get("2330"),
                                                   (quotes.get("MARKET_HISTORY") or {}).get("TAIEX"))),
                       ("otc", lambda: otc(get, session, pct))):
        try:
            out[name] = step()
        except Exception as exc:   # noqa: BLE001 - 少一句話不可讓晨報斷
            print(f"[index] {name} 略過: {type(exc).__name__}", flush=True)
    return {k: v for k, v in out.items() if v}


def text(data: dict | None) -> str:
    """大盤卡片上的一到兩句。"""
    out, d, o = [], (data or {}).get("drivers"), (data or {}).get("otc")
    if d:
        way = "漲" if d["points"] >= 0 else "跌"
        same = d["points"] * d["tsmc"] >= 0
        own = "台積電平盤，沒有影響指數" if not d["tsmc"] else f"台積電一檔就占約 {abs(d['tsmc']):,} 點" if same else f"台積電反而{'拉高' if d['tsmc'] > 0 else '拖累'}約 {abs(d['tsmc']):,} 點"
        rest = "幾乎沒有漲跌" if abs(d["rest"]) < 0.05 else f"合計{'上漲' if d['rest'] > 0 else '下跌'}約 {abs(d['rest']):.1f}%"
        out.append(f"加權{way} {abs(d['points']):,} 點，{own}；其他股票{rest}。")
    if o:
        out.append(f"櫃買指數（中小型股為主）{o['pct']:+.2f}%，和加權{'方向相反' if d and o['pct'] * d['points'] < 0 else '差距較大'}。")
    return "".join(out)


def card(quotes: dict) -> str:
    """接在大盤卡片最後面:誰推動指數,以及現在生效的市場規則。"""
    return "".join(f"<br>{line}" for line in (text(quotes.get("INDEX_DRIVERS")), market_rules.text(quotes.get("MARKET_RULES"))) if line)


def prompt_note(data: dict | None) -> str:
    said = text(data)
    return f"\n  誰推動指數(程式計算,可以引用): {said}" if said else ""
