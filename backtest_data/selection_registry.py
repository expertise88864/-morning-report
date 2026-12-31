"""前瞻選股實驗(2026-12-31 登記,使用者同意):規則先寫死,只看登記之後的資料,只看三次。

取代 2026-09-21 那份(歷史壓縮丟掉產生時間,三個月只留下 1 期可用,以「樣本不足」結案)。
只讀本機 state,不連網、不呼叫模型、不改正式計分。平常只報「第幾天」,不公布中途成績,免得忍不住改規則。

  假設 1:當天寄出的 `ranking_score`,不改。
  假設 2:獲利率、淨值市價比、殖利率的名次平均,減去同波動五分位的平均。

兩個假設用同一把尺:訊號隔日開盤買進、第 5 個交易日收盤賣出(還原現金股利)的名次相關(IC),
外加前 20 檔扣掉實際換手成本後要贏過股池平均。公式改了就要改起算日,從零開始。
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

#: 訊號的進場日從這一天(含)起算;之前的資料一律不算。
START = "2027-01-05"
#: 登記時正式排名公式的指紋(由測試比對,含盤勢權重、產業中性、新聞計分與模型版本);公式一改,假設 1 就要換起算日從零開始。
FORMULA = "d813c545290188d9"
HOLD = 5
TOP = 20
#: 手續費買賣各 0.1425%、證交稅 0.3%;每換掉一檔付一次。
COST = 0.00585
#: (第幾個可用交易日, t 要超過, 累計 IC 低於等於這個就提早停止)。兩個假設平分 2.5% 的單尾誤判額度。
LOOKS = ((250, 3.72, 0.0), (500, 2.63, 0.01), (750, 2.15, None))
MISSING_MAX = 0.02
MIN_STOCKS = 30
NAMES = {"ranking": "現行排名", "value": "同波動下的價值綜合"}


def _num(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _price(record: dict, code: str, field: str):
    for source in ("stocks", "label_prices"):
        if (value := _num(((record.get(source) or {}).get(code) or {}).get(field))):
            return value
    return None


def ranks(values: dict) -> dict:
    """{代號: 0～1 的名次},同分取平均名次。"""
    order = sorted(values, key=lambda c: values[c])
    out, i = {}, 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for code in order[i:j + 1]:
            out[code] = ((i + j) / 2 + 1) / len(order)
        i = j + 1
    return out


def correlation(a: dict, b: dict):
    codes = [c for c in a if c in b]
    if len(codes) < MIN_STOCKS:
        return None
    x, y = ranks({c: a[c] for c in codes}), ranks({c: b[c] for c in codes})
    mx, my = sum(x.values()) / len(codes), sum(y.values()) / len(codes)
    top = sum((x[c] - mx) * (y[c] - my) for c in codes)
    base = math.sqrt(sum((x[c] - mx) ** 2 for c in codes) * sum((y[c] - my) ** 2 for c in codes))
    return top / base if base else None


def score(stocks: dict, name: str) -> dict:
    if name == "ranking":
        return {c: v for c, s in stocks.items() if (v := _num(s.get("ranking_score"))) is not None}
    parts = []
    for key, inverse in (("per", True), ("pbr", True), ("yield_pct", False)):
        got = {c: _num(s.get(key)) for c, s in stocks.items()}
        parts.append(ranks({c: 1 / v if inverse else v for c, v in got.items() if v is not None and (v > 0 or not inverse)}))
    wild = ranks({c: v for c, s in stocks.items() if (v := _num(s.get("daily_vol_pct"))) is not None})
    mixed = {c: sum(p[c] for p in parts) / 3 for c in wild if all(c in p for p in parts)}
    groups: dict = {}
    for code, value in mixed.items():
        groups.setdefault(math.ceil(wild[code] * 5), []).append(value)
    return {c: v - sum(g := groups[math.ceil(wild[c] * 5)]) / len(g) for c, v in mixed.items()}


def before_open(record: dict, entry_day: str) -> bool:
    """訊號確實在進場那天 09:00 前產生;沒有產生時間就不算。"""
    try:
        made = dt.datetime.fromisoformat(record["generated_at"])
        return made.tzinfo is not None and made < dt.datetime.fromisoformat(entry_day + "T09:00:00+08:00")
    except (KeyError, TypeError, ValueError):
        return False


def usable(days: list, at: int, events: dict) -> bool:
    """訊號、進場、出場三天的價格都核對過,而且持有期間每天都收集過除權息與停牌紀錄;漏收過就不能當成沒有事件。"""
    from data_quality import corpact_coverage_ok, exdiv_coverage_ok
    entry, last = days[at + 1], days[at + HOLD]
    span = entry["session_date"], last["session_date"]
    return (not any(d.get("quotes_unverified") for d in (days[at], entry, last))
            and exdiv_coverage_ok(events["exdiv"].get("days"), *span)
            and corpact_coverage_ok(events["halts"].get("days"), *span))


def returns(days: list, at: int, events: dict) -> tuple[dict, int]:
    """第 `at` 天的股票:隔日開盤到第 HOLD 天收盤的報酬,以及算不出來的檔數。除權、停牌(減資、分割、合併)或股利不明的不猜。"""
    entry, last = days[at + 1], days[at + HOLD]
    cash: dict = {str(h.get("code")): None for h in events["halts"]["records"]
                  if entry["session_date"] < str(h.get("halt_date") or "") <= last["session_date"]}
    for event in events["exdiv"]["records"]:
        if entry["session_date"] < str(event.get("ex_date") or "") <= last["session_date"]:
            code = str(event.get("code"))
            known = event.get("kind") == "息" and _num(event.get("cash"))
            cash[code] = cash.get(code, 0) + known if known and cash.get(code, 0) is not None else None
    out, gone = {}, 0
    for code in days[at].get("stocks") or {}:
        bought, sold, paid = _price(entry, code, "open"), _price(last, code, "close"), cash.get(code, 0)
        if bought and sold and paid is not None:
            out[code] = (sold + paid) / bought - 1
        else:
            gone += 1
    return out, gone


def samples(days: list, events: dict, name: str) -> list[dict]:
    """登記之後每個可用的訊號日:{day, ic, excess, held}。`days` 由舊到新。"""
    out = []
    for at in range(len(days) - HOLD):
        entry = days[at + 1]["session_date"]
        if entry < START or not before_open(days[at], entry) or not usable(days, at, events):
            continue
        got, gone = returns(days, at, events)
        if gone > MISSING_MAX * (len(got) + gone):
            continue
        marks = score(days[at]["stocks"], name)
        ic = correlation(marks, got)
        if ic is None:
            continue
        held = sorted((c for c in marks if c in got), key=lambda c: (-marks[c], c))[:TOP]
        out.append({"day": days[at]["session_date"], "ic": ic, "held": held,
                    "excess": sum(got[c] for c in held) / len(held) - sum(got.values()) / len(got)})
    return out


def newey_west(values: list, lag: int = HOLD) -> float:
    n = len(values)
    mean = sum(values) / n
    e = [v - mean for v in values]
    var = sum(v * v for v in e) / n
    for k in range(1, min(lag, n - 1) + 1):
        var += 2 * (1 - k / (lag + 1)) * sum(a * b for a, b in zip(e[k:], e)) / n
    return mean / math.sqrt(max(var, 1e-18) / (n - 1))


def verdict(rows: list) -> str:
    """只在 250／500／750 天各看一次,而且每次只用到那一天為止的資料。"""
    said = ""
    for at, need, stop in LOOKS:
        if len(rows) < at:
            return f"第 {len(rows)}／{at} 天，還沒到檢視日，不公布中途成績" + (f"（上次：{said}，未達門檻，繼續）" if said else "")
        used = rows[:at]
        ic, t = sum(r["ic"] for r in used) / at, newey_west([r["ic"] for r in used])
        swaps = [1 - len(set(a["held"]) & set(b["held"])) / TOP for a, b in zip(used, used[HOLD:])]
        net = sum(r["excess"] for r in used) / at - COST * sum(swaps) / len(swaps)
        said = f"第 {at} 天檢視：IC {ic:+.3f}，t {t:+.2f}（門檻 {need}），前 {TOP} 檔扣成本後每期 {net * 100:+.2f}%"
        if t > need and net > 0:
            return said + " → 通過；要不要用仍由使用者決定"
        if stop is None:
            return said + " → 沒有證據，實驗結束"
        if ic <= stop:
            return said + " → 沒有選股能力，提早停止"
    raise AssertionError("LOOKS 最後一次一定有結論")


def report(days: list, events: dict) -> str:
    lines = [f"- {label}：{verdict(samples(days, events, name))}" for name, label in NAMES.items()]
    return f"## 前瞻選股實驗（{START} 起算）\n\n" + "\n".join(lines) + "\n\n"


def current() -> str:
    """用本機 state 算出目前進度。"""
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from model_history_store import load_model_history
    days = load_model_history(root / "state/model_history.json", root / "state/model_history", sessions=9999, strict=True)
    events = {key: json.loads((root / f"state/{name}.json").read_text(encoding="utf-8"))
              for key, name in (("exdiv", "exdiv_history"), ("halts", "corporate_actions"))}
    return report(days, events)


if __name__ == "__main__":
    print(current())
