"""週日「一週總覽」要用的證交所與櫃買中心資料(2026-12-28 使用者同意)。

每一項各自抓、各自失敗:少一項就少信裡的一小段。證交所短時間查太多次會擋,每次之間隔 `PAUSE` 秒,一次約十二個請求;
被擋時隔 `WAIT` 秒再試一次,整班最多補 `RETRIES` 次(2026-12-28 實測:隔 2 秒連抓十二次,有五次被擋)。
交易日以證交所的每日成交資訊為準(颱風等臨時休市不在休市日表)。只供顯示,不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
import sys
import time

import index_drivers
import official_quotes
import period_card
import tw_holidays

DAILY = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK"
MARGIN = "https://www.twse.com.tw/exchangeReport/MI_MARGN"
STOCK_FLOW = "https://www.twse.com.tw/rwd/zh/fund/TWT54U"
COMPANIES = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
_BROWSER = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
PAUSE, WAIT, RETRIES = 4.0, 20.0, 5
#: 證交所產業別代碼 → 類股名
SECTORS = {"01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織", "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙", "10": "鋼鐵", "11": "橡膠",
           "12": "汽車", "14": "建材營造", "15": "航運", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨", "20": "其他產業", "21": "化學", "22": "生技醫療",
           "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊", "26": "光電", "27": "通信網路", "28": "電子零組件", "29": "電子通路", "30": "資訊服務",
           "31": "其他電子", "35": "綠能環保", "36": "數位雲端", "37": "運動休閒", "38": "居家生活", "91": "存託憑證"}


def _number(text) -> float:
    return float(str(text).replace(",", ""))


def _json(get, url: str, **params):
    reply = get(url, params={"response": "json", **params} if params else None, timeout=20, headers=_BROWSER)
    reply.raise_for_status()
    return reply.json()


def daily(get, month: dt.date) -> dict:
    """{日期: (加權收盤, 成交金額(億元), 漲跌點數)},一個月。"""
    data = _json(get, DAILY, date=f"{month:%Y%m}01")
    out = {}
    for row in data.get("data") or [] if data.get("stat") == "OK" else []:
        year, mon, day = str(row[0]).split("/")
        out[f"{int(year) + 1911}-{mon}-{day}"] = (_number(row[4]), _number(row[2]) / 1e8, _number(row[5]))
    return out


def margin(get, day: str) -> float:
    """那一天的融資餘額(億元)。"""
    data = _json(get, MARGIN, date=day.replace("-", ""), selectType="MS")
    if data.get("stat") != "OK" or str(data.get("date")) != day.replace("-", ""):
        raise ValueError("margin date")
    row = next(r for t in data["tables"] for r in t.get("data") or [] if str(r[0]).startswith("融資金額"))
    return _number(row[5]) / 1e5


def otc(get, days: list) -> list:
    """櫃買指數在 `days` 各天的收盤;那個端點只給當月,跨月時會缺。"""
    rows = get(index_drivers.TPEX, timeout=15, headers=_BROWSER).json()
    known = {str(r.get("Date")): _number(r["Close"]) for r in rows if isinstance(r, dict)}
    return [known.get(d.replace("-", "")) for d in days]


def contribution(companies: list, before: dict, after: dict, start: float, end: float) -> dict:
    """各類股讓加權漲跌幾點:目前股數×價差,照市值換成點數。全部加起來和指數差 3% 以上(或指數的 0.05%)就不採用。"""
    held = [(str(c["公司代號"]).strip(), SECTORS.get(str(c["產業別"]).strip(), "其他產業"), _number(c["已發行普通股數或TDR原股發行股數"]))
            for c in companies if isinstance(c, dict) and str(c.get("公司代號") or "").strip() in before and str(c["公司代號"]).strip() in after]
    total = sum(shares * before[code] for code, _, shares in held)
    if len(held) < 800 or not total:
        return {}
    groups: dict = {}
    own = 0.0
    for code, sector, shares in held:
        points = shares * (after[code] - before[code]) / total * start
        group = groups.setdefault(sector, [0.0, 0.0])
        group[0] += points
        group[1] += shares * before[code] / total
        own = points if code == "2330" else own
    if abs(sum(g[0] for g in groups.values()) - (end - start)) > max(.03 * abs(end - start), .0005 * start):
        print("[week-data] 類股貢獻和指數對不上,不採用", flush=True)
        return {}
    return {"sectors": [(name, points, weight * 100, points / (weight * start) * 100) for name, (points, weight) in groups.items() if weight],
            "tsmc": own, "up": sum(after[c] > before[c] for c, *_ in held), "down": sum(after[c] < before[c] for c, *_ in held)}


def swaps(rows: list, close: dict) -> dict:
    """外資買(賣)最多的五檔裡,投信同時反向而且金額相近的;三檔以上才算「比較像兩邊換手」。"""
    moved = [(str(r[1]).strip(), _number(r[4]) * close[str(r[0]).strip()] / 1e8, _number(r[10]) * close[str(r[0]).strip()] / 1e8)
             for r in rows if str(r[0]).strip() in close]
    for side, word in ((1, "買"), (-1, "賣")):
        top = sorted(moved, key=lambda r: -side * r[1])[:5]
        both = [r for r in top if r[1] * side > 0 and r[2] * side < 0 and .67 <= abs(r[1] / r[2]) <= 1.5]
        if len(both) >= 3:
            return {"side": word, "names": [r[0] for r in both], "foreign": abs(sum(r[1] for r in both)), "trust": abs(sum(r[2] for r in both))}
    return {}


def _stock_flow(get, monday: dt.date) -> list:
    data = _json(get, STOCK_FLOW, date=f"{monday:%Y%m%d}", selectType="ALLBUT0999")
    title = str(data.get("title") or "")
    first = f"{monday.year - 1911}年{monday:%m}月"
    fields = data.get("fields") or []
    if data.get("stat") != "OK" or first not in title or not (len(fields) > 10 and "外陸資買賣超" in fields[4] and "投信買賣超" in fields[10]):
        raise ValueError("TWT54U")
    return data["data"]


def _tried(name: str, make, *args) -> dict:
    try:
        return make(*args)
    except Exception as exc:  # noqa: BLE001 - 資料格式變了只少這一段
        print(f"::warning::week_data_{name}:{type(exc).__name__}", file=sys.stderr, flush=True)
        return {}


def load(get, sunday: dt.date, pause=time.sleep) -> dict:
    """這一週的官方資料;`days` 是台股實際開盤的日子。加權每日抓不到時回 {},其他項目缺了就沒有那個鍵。"""
    monday = sunday - dt.timedelta(days=sunday.weekday())
    asked, spare = [0], [RETRIES]

    def step(name: str, make):
        """`make()` 丟例外或回空的都算沒抓到。"""
        for again in (True, False):
            if asked[0]:
                pause(PAUSE)
            asked[0] += 1
            try:
                got, why = make(), "empty"
            except Exception as exc:  # noqa: BLE001 - 少一項不可讓週日信斷
                got, why = None, type(exc).__name__
            if got or got == 0 or not (again and spare[0]):
                break
            spare[0] -= 1
            pause(WAIT)
        if not got and got != 0:
            print(f"::warning::week_data_{name}:{why}", file=sys.stderr, flush=True)
        return got
    start = monday - dt.timedelta(days=14)          # 上一週自己的基準日在兩週前
    opened = [d for d in (monday + dt.timedelta(days=n) for n in range(5)) if str(d) not in tw_holidays.CLOSED]      # 還沒開盤過的新月份不必查
    months = sorted({(d.year, d.month) for d in (start, monday - dt.timedelta(days=7), monday, *opened[-1:])})
    series: dict = {}
    for year, month in months:
        found = step("daily", lambda y=year, m=month: daily(get, dt.date(y, m, 1)))
        if not found and any((d.year, d.month) == (year, month) for d in opened):
            return {}                                       # 這一週的資料不完整:分不出是休市還是沒抓到
        series |= found or {}
    week = [d for d in sorted(series) if str(monday) <= d < str(sunday)]
    past = [d for d in sorted(series) if d < str(monday)]
    if not week or not past:
        return {}
    before = [d for d in past if d >= str(monday - dt.timedelta(days=7))]
    older = [d for d in past if d < str(monday - dt.timedelta(days=7))]
    base, last = past[-1], week[-1]
    out = {"monday": monday, "base": base, "last": last, "days": {d: series[d] for d in week}, "prev_days": {d: series[d] for d in before},
           "start": series[base][0], "end": series[last][0]}
    if abs(sum(v[2] for v in out["days"].values()) - (out["end"] - out["start"])) > .1:      # 每天的點數加起來要等於整週
        print("::warning::week_data_days_do_not_add_up", file=sys.stderr, flush=True)
        return {}
    quotes = {}
    for name, day in (("before", base), ("after", last)):
        rows = step(f"prices_{name}", lambda d=day: official_quotes.fetch_payload(d, get))
        quotes[name] = {r["code"]: r["close"] for r in official_quotes._records(rows or {}) if r["close"]}
    companies = step("companies", lambda: get(COMPANIES, timeout=30, headers=_BROWSER).json())
    if quotes["before"] and quotes["after"]:
        out["prices"] = {code: [(base, quotes["before"][code]), (last, quotes["after"][code])] for code in ("2330", "0050")
                         if code in quotes["before"] and code in quotes["after"]}
        out["move"] = _tried("contribution", contribution, companies or [], quotes["before"], quotes["after"], out["start"], out["end"])
    out["flow"] = step("flow", lambda: period_card.week_flow(get, monday)) or {}
    out["prev_flow"] = step("prev_flow", lambda: period_card.week_flow(get, monday - dt.timedelta(days=7))) or {}
    left = [step("margin", lambda d=day: margin(get, d)) for day in (last, base)]
    left.append(step("margin", lambda: margin(get, older[-1])) if older else None)
    if left[0] and left[1]:
        out["margin"] = [left[0] - left[1], left[1] - left[2] if left[2] else None]
    level = step("otc", lambda: otc(get, [last, base, *older[-1:]])) or []
    if len(level) >= 2 and level[0] and level[1]:
        out["otc"] = [(level[0] / level[1] - 1) * 100, (level[1] / level[2] - 1) * 100 if len(level) > 2 and level[2] else None]
    if quotes["after"]:
        out["swap"] = _tried("swap", swaps, step("stock_flow", lambda: _stock_flow(get, monday)) or [], quotes["after"])
    return out


def shut(data: dict, day: dt.date) -> bool:
    """台股這天有沒有休市;這一週有官方的每日資料就以它為準(週五臨時停市也算)。"""
    if data and data["monday"] <= day <= data["monday"] + dt.timedelta(days=4):
        return str(day) not in data["days"]
    return day.weekday() >= 5 or str(day) in tw_holidays.CLOSED
