"""兩句官方數字:三大法人現貨買賣超、美債 2 年期與實質利率(2026-12-27 使用者核可的第五階段)。

信裡原本只看得到外資買哪幾檔,沒有整個市場是誰在買(12/26 寫「本地買盤由投信主導」,但 12/24 全市場
是外資買超 253 億、投信賣超 50 億);利率也只有 10 年與 30 年。這裡只取數與寫成句子,不進計分與預測。
網路存取由呼叫端注入,任何失敗就少一句。
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path

from econ_dates import FRED

TWSE = "https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&type=day"
_SERIES = ("DGS2", "DGS10", "DFII10")
_STALE_DAYS = 7
#: 外資近 8 個交易日的圖要用;多留幾天供核對。一班最多補三天
_KEEP, _FILL = 20, 3
_WHO = ("外資", "投信", "自營商")


def _amount(text) -> float:
    return float(str(text).replace(",", ""))


def flows(get, session: str, asked: bool = False) -> dict:
    """上一個交易日全市場三大法人買賣超(億元);日期對不上 `session` 就不用。`asked`:指定日期(補過去缺的那一天)。"""
    data = get(TWSE + (f"&dayDate={session[:10].replace('-', '')}" if asked else ""), timeout=15, headers={"User-Agent": "Mozilla/5.0"}).json()
    day = str(data.get("date") or "")
    day = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
    if data.get("stat") != "OK" or not session or day != session[:10]:
        return {}
    net = {str(row[0]): _amount(row[-1]) / 1e8 for row in data["data"]}
    out = {"外資": next(v for k, v in net.items() if k.startswith("外資及陸資")), "投信": net["投信"],
           "自營商": sum(v for k, v in net.items() if k.startswith("自營商"))}
    # 各項加起來要等於官方合計:欄位改版時寧可不寫。「外資自營商」不可加進來 —— 證交所附註:
    # 「因外資自營商買賣金額已計入自營商買賣金額,故不納入三大法人買賣金額之合計數計算」
    return {"date": day, **out} if abs(sum(out.values()) - net["合計"]) < 0.5 else {}


def past(get, now: dict, sessions: list, path, write) -> dict:
    """近 20 個交易日的三大法人 {日期: {外資, 投信, 自營商}},存在 `path`;`sessions` 裡缺的向證交所補。

    只有檔案不存在才從空的開始;讀不動或內容不對就丟錯,不可以用幾天的新資料蓋掉原檔(外審 PR #152)。"""
    try:
        kept = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        kept = {}
    if not isinstance(kept, dict) or not all(dt.date.fromisoformat(d) and isinstance(r, dict) and set(r) == set(_WHO)
                                             and all(type(v) in (int, float) for v in r.values()) for d, r in kept.items()):
        raise ValueError("foreign_flows:content")
    before = dict(kept)
    kept[now["date"]] = {k: round(now[k], 2) for k in _WHO}
    for day in [d for d in sessions[-8:] if d not in kept and d < now["date"]][-_FILL:]:
        try:
            found = flows(get, day, asked=True)
        except Exception as exc:  # noqa: BLE001 - 補不到就明天再補,圖從缺口之後畫
            print(f"[market-facts] {day} 法人補抓失敗: {type(exc).__name__}", file=sys.stderr)
            break
        if found:
            kept[day] = {k: round(found[k], 2) for k in _WHO}
    kept = {d: kept[d] for d in sorted(kept)[-_KEEP:]}
    if kept != before:
        write(path, json.dumps(kept, ensure_ascii=False, indent=1) + "\n")
    return kept


def rates(get, today: dt.date) -> dict:
    """美國財政部公布的 2 年期、10 年期與 10 年期實質殖利率(FRED);三個都有的最近一天,與 5 個交易日前比較。"""
    url = f"{FRED}?id={','.join(_SERIES)}&cosd={today - dt.timedelta(days=30)}"
    rows = [r for r in csv.reader(io.StringIO(get(url, timeout=15).text))][1:]
    full = [(r[0], *map(float, r[1:4])) for r in rows if len(r) >= 4 and all(c not in ("", ".") for c in r[1:4])]
    if len(full) < 6 or (today - dt.date.fromisoformat(full[-1][0])).days > _STALE_DAYS:
        return {}
    (day, two, ten, real), before = full[-1], full[-6]
    if not all(-5 < v < 20 for v in (two, ten, real)):
        return {}
    return {"date": day, "two": two, "ten": ten, "real": real, "real_change": round((real - before[3]) * 100),
            "two_change": round((two - before[1]) * 100)}


def _offset(row: dict) -> float:
    """外資與投信方向相反、張數幾乎相同(0.8～1.25 倍)且兩邊都至少 5 億元:回外資金額(億元),否則 0。"""
    foreign, fund, close = (float(row.get(k) or 0) for k in ("foreign_lot", "invest_lot", "close"))
    if foreign * fund >= 0 or not 0.8 <= abs(foreign / fund) <= 1.25 or min(abs(foreign), abs(fund)) * close / 1e5 < 5:
        return 0.0
    return foreign * close / 1e5


def flows_missing(rows: list | None) -> bool:
    """三大法人當天沒抓到:整個股票池的外資、投信、自營同時是 0(交易日不可能)。缺席不是 0。"""
    seen = [r[k] for r in rows or [] for k in ("foreign_lot", "invest_lot", "dealer_lot") if r.get(k) is not None]
    return bool(seen) and not any(seen)


def flow_text(row: dict, missing: bool) -> str:
    """寫稿資料裡每檔的當日法人買賣超。"""
    if missing:
        return "當日法人買賣超：資料缺席（不是 0，不可寫成沒有買賣）"
    return (f"外資{row['foreign_lot']:+8.0f}張 投信{row['invest_lot']:+6.0f}張{mark(row)} "
            f"自營{row['dealer_lot']:+6.0f}張 總{row['total_lot']:+8.0f}張")


def mark(row: dict) -> str:
    return "（投信反向等量）" if _offset(row) else ""


def offsets(rows: list | None) -> dict:
    """ETF 換股期間外資與投信幾乎等量對作的合計(市值前 100 大)。12/24 外資買超 253 億,其中約 227 億是這種。

    平常只有 0～4 檔;6 檔、總額 100 億、淨額 50 億以上才回(2026-10、12 月共 12 天驗過)。
    """
    both = sorted(((_offset(r), r) for r in rows or [] if _offset(r)), key=lambda pair: -abs(pair[0]))
    foreign = sum(v for v, _ in both)
    if len(both) < 6 or sum(abs(v) for v, _ in both) < 100 or abs(foreign) < 50:
        return {}
    return {"n": len(both), "外資": foreign, "投信": sum(float(r["invest_lot"]) * float(r["close"]) / 1e5 for _, r in both),
            "names": [str(r.get("name") or r.get("code")) for _, r in both[:3]]}


def fetch(get, session: str, today: dt.date, rows: list | None = None, store: tuple | None = None) -> dict:
    """`store`:(存檔路徑, 寫檔函式, 加權的收盤 [(日期, 收盤)]);沒給就不留逐日紀錄。"""
    out = {"offsets": offsets(rows)}
    for name, work in (("flows", lambda: flows(get, session)), ("rates", lambda: rates(get, today))):
        try:
            out[name] = work()
        except Exception as exc:  # noqa: BLE001 - 少一句不可讓晨報斷
            print(f"[market-facts] {name} 抓取失敗: {type(exc).__name__}", file=sys.stderr)
    if store and out.get("flows"):
        try:
            out["past"] = past(get, out["flows"], [str(r[0]) for r in store[2] or []], store[0], store[1])
        except Exception as exc:  # noqa: BLE001 - 少一張圖不可讓晨報斷
            print(f"[market-facts] 法人逐日紀錄失敗: {type(exc).__name__}", file=sys.stderr)
    return {k: v for k, v in out.items() if v}


def _day(text: str) -> str:
    return f"{int(text[5:7])}/{int(text[8:10])}"


def _moved(bp: int) -> str:
    return f"升 {bp}bp" if bp > 0 else f"降 {-bp}bp" if bp < 0 else "持平"


def _rest(money: dict, pair: dict | None) -> str:
    if not pair:
        return ""
    rest = {k: money[k] - pair[k] for k in ("外資", "投信")}
    left = "、".join(f"{k}約{'買' if v > 0 else '賣'}超 {abs(v):,.0f} 億元" for k, v in rest.items())
    return f"其中 {pair['n']} 檔是外資和投信幾乎等量對作（{'、'.join(pair['names'])}等），比較像 ETF 換股或避險，不能當成看好或看壞；扣掉後{left}。"


def sentences(facts: dict | None) -> list[str]:
    """給讀者看的一到兩句;給模型的也是同一份。"""
    out, facts = [], facts or {}
    money, rate = facts.get("flows"), facts.get("rates")
    if money:
        parts = [f"{k}{'買' if money[k] > 0 else '賣'}超 {abs(money[k]):,.0f} 億元" for k in ("外資", "投信", "自營商")]
        out.append(f"{_day(money['date'])} 全市場法人：{'、'.join(parts)}。" + _rest(money, facts.get("offsets")))
    if rate:
        gap = round((rate["ten"] - rate["two"]) * 100)
        out.append(f"{_day(rate['date'])} 美債 2 年期 {rate['two']:.2f}%，近 5 個交易日{_moved(rate['two_change'])}；"
                   f"10 年期比 2 年期{'高' if gap >= 0 else '低'} {abs(gap)}bp。"
                   f"10 年期實質利率（扣掉通膨預期）{rate['real']:.2f}%，近 5 個交易日{_moved(rate['real_change'])}；這個數字影響的是長期評價，不是單日漲跌的原因。")
    return out


def backing(block: str, facts: dict | None) -> str:
    """分析引用這些官方數字時,給寄出前的數字核對當來源;買賣方向寫反就不算有來源。"""
    out, facts = [], facts or {}
    for name in ("外資", "投信", "自營商") if facts.get("flows") else ():
        value = facts["flows"][name]
        side = "買超" if value > 0 else "賣超"
        if re.search(rf"{name}[^。；]{{0,20}}{side}", block):
            out.append(f"{name}{side} {abs(value):,.0f} 億元")
    out += re.findall(r"扣掉後.*", "".join(sentences(facts)[:1])) if facts.get("offsets") and "扣掉" in block else []
    days = sorted((facts.get("past") or {}).items())[-5:]
    out += [f"{k}{'買' if v > 0 else '賣'}超 {abs(v):,.0f} 億元" for k in _WHO if len(days) == 5 and re.search(rf"{k}[^。；]{{0,20}}{'買' if (v := sum(r[k] for _, r in days)) > 0 else '賣'}超", block)]
    rate = facts.get("rates")
    if rate and re.search(r"年期|殖利率|實質利率", block):
        out += [f"{rate[k]:.2f}%" for k in ("two", "ten", "real")]
        out += [f"{abs(v)}bp" for v in (rate["two_change"], rate["real_change"], round((rate["ten"] - rate["two"]) * 100))]
    return "；".join(out)


def prompt_note(quotes: dict) -> str:
    lines = sentences(quotes.get("MARKET_FACTS"))
    days = sorted(((quotes.get("MARKET_FACTS") or {}).get("past") or {}).items())[-5:]
    if len(days) == 5:       # 12-31:外資 5 日買超 434 億,信裡卻寫「這波撐盤來自本地資金」
        total = {k: sum(r[k] for _, r in days) for k in _WHO}
        lines = [*lines, f"近 5 個交易日合計（{_day(days[0][0])}～{_day(days[-1][0])}）：" + "、".join(f"{k}{'買' if v > 0 else '賣'}超 {abs(v):,.0f} 億元" for k, v in total.items())
                 + "。寫「這波、近期」是誰在買賣要看這個合計，單日金額只能說那一天。"]
    if (quotes.get("MARKET_FACTS") or {}).get("offsets"):
        lines = [*lines, "標了「投信反向等量」的股票，外資買賣超不可當成看好或看壞的理由；要寫就把兩邊張數一起寫。"]
    return "官方數字（照抄，不可自算；談「誰在買」以這裡的全市場金額為準）：" + "".join(lines) + "\n" if lines else ""
