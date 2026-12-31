# -*- coding: utf-8 -*-
"""用一句話解讀關注清單。**Top5 卡片的一句話解讀**(2026-08-04 使用者回饋)。

## 為什麼需要它

Top5 每檔股票排出約 15 個數字(連續買賣、大戶週變化、量比、營收年增、
本益比、殖利率、股價淨值比、DCF、持股比例、融資餘額、空方回補……)
而**一句話都沒有**。使用者兩次反映同一件事:「很多地方還都只是在呈現數字、
堆疊數據而已,沒有詳細分析影響」。

Prompt 改再多也碰不到這裡 —— 這一塊是 Python 直接排版的,不經過 LLM。

## 它**不是**分析,是把已算好的數字翻成人話

判準全部來自卡片上已經有的欄位,規則是固定的門檻。所以:

  * **只描述,不建議。** 不出現「可以買」「值得留意」「偏多」這類詞。
  * **衝突優先講。** 「外資買但大戶減」「上漲卻量縮」這種互相矛盾的組合,
    比一致的訊號更值得寫出來 —— 一致時讀者自己看表也看得懂,
    矛盾時不講出來就會被當成一致。
  * **沒有把握就不寫。** 欄位缺就跳過那一段;全部都缺就回空字串,
    由呼叫端整行不顯示。**寧可少一句,不要生一句空話。**

這個 repo 栽過的地方是「啟發式被寫得像洞見」,所以措辭一律是事實陳述,
而卡片下方本來就有「此分數僅供觀察參考,不是買進訊號」的註腳。
"""
from __future__ import annotations

import html as htmllib
import math
from typing import Optional

from market_table import _cell, table

#: 量比門檻。與卡片註腳寫的一致(< 0.8 量縮、> 1.5 放量)——
#: **兩邊要用同一組數字**,否則同一張卡會自己說兩套。
VOL_QUIET, VOL_HEAVY = 0.8, 1.5

#: 大戶持股週變化的「有意義」門檻(百分點)。低於它就是雜訊,不寫。
TDCC_MOVE = 0.10


def _num(v) -> Optional[float]:
    """數值就回它自己,否則 `None`。**`bool` 不是數值。**"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    value = float(v)
    return value if math.isfinite(value) else None


def _chips(foreign_streak, invest_streak, tdcc_wow) -> str:
    """籌碼往哪邊走。**買賣方向不一致時要講出來。**"""
    fs, is_, wow = (_num(foreign_streak) or 0), (_num(invest_streak) or 0), _num(tdcc_wow)
    who = []
    if abs(fs) >= 3:
        who.append(f"外資連{abs(int(fs))}天{'買' if fs > 0 else '賣'}")
    if abs(is_) >= 2:
        who.append(f"投信連{abs(int(is_))}天{'買' if is_ > 0 else '賣'}")
    if not who:
        return ""
    same_way = (fs > 0) == (is_ > 0) if (abs(fs) >= 3 and abs(is_) >= 2) else True
    line = "、".join(who)
    if not same_way:
        return f"{line},兩者連續買賣方向相反。"
    if wow is not None and abs(wow) >= TDCC_MOVE:
        # 法人連日買賣與大戶週持股比例不是同一期間或互斥群體。
        holder_up = wow > 0
        return (f"{line}；大戶持股比例較前週{'增加' if holder_up else '減少'}"
                f"{abs(wow):.2f} 個百分點。兩者統計期間與對象不同,不能據此判定互為交易對手。")
    return f"{line}。"


def _volume(vol_ratio, day_pct) -> str:
    """量價配不配。**上漲量縮**是這張卡最該講的一種不一致。"""
    vr, dp = _num(vol_ratio), _num(day_pct)
    if vr is None:
        return ""
    if vr < VOL_QUIET:
        if dp is not None and dp > 0:
            return f"成交量只有近 20 日均量的 {vr:.2f} 倍,漲勢沒有量能跟上。"
        return f"成交量只有近 20 日均量的 {vr:.2f} 倍。"
    if vr > VOL_HEAVY:
        return f"成交量放大到近 20 日均量的 {vr:.2f} 倍,單憑量比不能判定買賣方向。"
    return ""


def _value(per, div_yield, rev_yoy, is_financial: bool = False) -> str:
    """便宜還是貴,配上成長性。**金融股的營收年增不可比,不寫。**"""
    p, y, r = _num(per), _num(div_yield), _num(rev_yoy)
    bits = []
    if p is not None and 0 < p < 12:
        bits.append(f"本益比 {p:.1f} 倍")
    elif p is not None and p > 25:
        bits.append(f"本益比 {p:.1f} 倍")
    if y is not None and y >= 5:
        bits.append(f"殖利率 {y:.1f}%")
    if not bits:
        return ""
    if r is not None and not is_financial:
        grow = f"營收年增 {r:.1f}%" if r > 0 else (f"營收年減 {abs(r):.1f}%" if r < 0 else "營收與去年同期持平")
        return "、".join(bits) + f",{grow}。"
    return "、".join(bits) + "。"


def readout(stock: dict, smart_money: Optional[dict] = None, *,
            is_financial: bool = False) -> str:
    """把這張卡上的數字翻成一句話。**沒東西可說就回空字串。**

    刻意只吃 `stock` 與 `smart_money` 兩個 dict(卡片本來就有的),
    不自己去撈資料 —— 這樣它是純函式,測得起來,也不會偷偷新增一次查詢。
    """
    s = stock or {}
    sm = smart_money or {}
    parts = [
        _chips(s.get("foreign_streak"), s.get("invest_streak"),
               s.get("tdcc_wow_pct") if s.get("tdcc_wow_pct") is not None
               else sm.get("tdcc_wow_pct")),
        _volume(s.get("vol_ratio_20d"), s.get("day_pct")),
        _value(s.get("per"), s.get("dividend_yield"), s.get("rev_yoy_pct"),
               is_financial=is_financial),
    ]
    return "".join(p for p in parts if p)


def _flow(stock: dict) -> str:
    """法人連續買賣,最多兩項;沒有就是破折號。"""
    bits = []
    for name, key in (("外資", "foreign_streak"), ("投信", "invest_streak")):
        days = int(_num(stock.get(key)) or 0)
        if days:
            bits.append(f"{name}連{abs(days)}{'買' if days > 0 else '賣'}")
    return "<br>".join(bits) or "–"


#: 段名。使用者 2026-12-31 同意改清楚:原本的「中長線・相對排名」像是有中長線選股能力。
TITLE = "台股關注名單（值得看新聞的股票，不是選股結果）"


def why(stock: dict) -> str:
    """上榜理由:排名公式裡的營收、漲勢、每股盈餘,最多兩項;都不突出就寫法人連續買超。"""
    grow, rise, eps = (_num(stock.get(k)) for k in ("rev_yoy_pct", "pct_5d", "eps_percentile"))
    industry = str(stock.get("industry") or "")
    bits = []
    if grow is not None and grow >= 20 and industry != "17" and "金融" not in industry:
        bits.append(f"營收年增 {grow:.0f}%")
    if rise is not None and rise >= 3:
        bits.append(f"5 日漲 {rise:.1f}%")
    if eps is not None and eps >= 80:
        bits.append("每股盈餘在前 100 大裡排前兩成")
    if not bits:
        bits = [f"{who}連 {int(days)} 天買超" for who, key in (("外資", "foreign_streak"), ("投信", "invest_streak"))
                if (days := _num(stock.get(key)) or 0) >= 3]
    return "、".join(bits[:2])


def _name(stock: dict) -> str:
    told = why(stock)
    return (f"<b>{htmllib.escape(str(stock.get('code') or ''))}</b> {htmllib.escape(str(stock.get('name') or ''))}"
            + (f'<div style="font-size:13px;color:#475569;">{told}</div>' if told else ""))


def rows(stocks: list, institutional_missing: bool = False) -> str:
    """每檔一行(使用者 2026-12-24):重算 131 期看不出選股能力,不再逐檔列出十幾個數字。"""
    body = [(_name(s),
             f"{close:,.0f}" if (close := _num(s.get("close"))) and close >= 1000 else f"{close:,.2f}" if close else "–",
             _cell(_num(s.get("day_pct")), False),
             "缺資料" if institutional_missing else _flow(s)) for s in stocks]
    return table(("個股", "昨收", "漲跌", "法人"), body, "40%")


def _price(record: dict, code: str, field: str) -> Optional[float]:
    return next((v for k in ("stocks", "label_prices")
                 if (v := _num(((record.get(k) or {}).get(code) or {}).get(field)))), None)


def _mean(values: list) -> float:
    return sum(values) / len(values)


def same_day(ledger: list, by_date: dict) -> dict:
    """帳本每一期的兩段(都減掉大盤):前一天收盤到開盤、開盤到當天收盤。原本是寫死到 12/24 的一句話。"""
    days = sorted(by_date)
    day, night, when = [], [], []
    for e in ledger:
        if e.get("type") != "top5" or e.get("status") != "entered" or not _num(e.get("taiex_entry")):
            continue
        today, entry, start = by_date.get(e.get("target_session")), e.get("entry") or {}, float(e["taiex_entry"])
        close = [_price(today or {}, c, "close") for c in entry]
        if not entry or not all(close) or not _num(today.get("taiex_close")):
            continue
        day.append((_mean([b / a for a, b in zip(entry.values(), close)]) - today["taiex_close"] / start) * 100)
        when.append(e["target_session"])
        at = days.index(e["target_session"])
        before = by_date[days[at - 1]] if at else {}
        last = [_price(before, c, "close") for c in entry]
        if all(last) and _num(before.get("taiex_close")):
            night.append((_mean([b / a for a, b in zip(last, entry.values())]) - start / before["taiex_close"]) * 100)
    if len(day) < 20 or len(night) < 20:
        return {}
    return {"day": {"mean": _mean(day), "win": sum(v > 0 for v in day) / len(day) * 100, "n": len(day),
                    "since": min(when), "until": max(when)}, "night": {"mean": _mean(night)}}


def _span(since: str, until: str) -> str:
    (y, m, d), (y2, m2, d2) = (map(int, x.split("-")) for x in (since, until))
    return f"{y} 年 {m} 月 {d} 日到 {f'{y2} 年 ' if y2 != y else ''}{m2} 月 {d2} 日"


def track(stats: dict) -> str:
    """名單的成績,只寫全部期數(近 12 期一天就能從 +1.35% 變成 +0.34%)。2026-12-27 使用者同意直接寫會輸。"""
    stats = stats or {}
    day, night = stats.get("day") or {}, stats.get("night") or {}
    said = known = ""
    if day:
        said = (f"{_span(day['since'], day['until'])}共 {day['n']} 個交易日，開盤買進、當天收盤賣出，平均{'贏' if day['mean'] >= 0 else '輸'}大盤 "
                f"{abs(day['mean']):.2f}%，{'只有 ' if day['win'] < 50 else ''}{day['win']:.0f}% 的日子贏。")
        if night and night["mean"] > 0 > day["mean"]:
            known = (f"這五檔在開盤前平均已經比大盤多漲 {night['mean']:.2f}%，開盤到收盤反而少 {abs(day['mean']):.2f}%："
                     "看到名單時，好消息多半已經在開盤價裡。")
    parts = []
    for days in ("5", "20"):
        s = stats.get(days) or {}
        mean, wins = _num(s.get("mean_all_pct")), _num(s.get("win_rate_all"))
        if mean is not None and wins is not None and s.get("n_all"):
            parts.append(f"持有 {days} 日平均{'贏' if mean >= 0 else '輸'}大盤 {abs(mean):.2f}%（{s['n_all']} 期，{wins:.0f}% 贏）")
    return ('<div style="font-size:13px;line-height:1.6;color:#475569;margin:6px 0;">'
            f"<b>五檔成績</b>（追蹤前五檔，不只上面列出的）：{said}{'；'.join(parts)}{'。' if parts else ''}"
            f"這份名單是「今天哪些股票值得看新聞」，不是買進名單。{known}</div>")
