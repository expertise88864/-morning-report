"""利率、美元與股市今天是不是同方向、近 60 日的關係有多強(2026-12-27 使用者同意:拿掉沒有依據的固定因果)。

提示詞原本教模型「殖利率升 → 壓低科技股」,12/17 起連續 8 封信都套這一句;但今年 10 年期單日升 5bp 以上的 34 天,
費半下跌的只有 18 天,平均 −0.30%(t −0.5)。這裡把當天的方向與近 60 日相關算好給模型核對,不進計分與預測。
"""
from __future__ import annotations

import math

DAYS, LINKED = 60, 0.3
#: (代號, 讀者看的名稱, 單位, 另一個代號, 名稱, 單位, 常見說法, 說法成立時相關的正負)
PAIRS = (("10Y", "10 年期殖利率", "bp", "SOX", "費半", "%", "利率升壓低科技股", -1),
         ("DXY", "美元指數", "%", "USDTWD", "美元兌台幣", "%", "美元強讓台幣貶", 1))


def _moves(series, unit: str) -> dict:
    """{日期: 單日變動};殖利率用 bp,其餘用 %。"""
    rows = [(str(day)[:10], float(v)) for day, v in series.items() if v is not None and float(v) > 0]
    return {day: (now - before) * 100 if unit == "bp" else (now / before - 1) * 100 for (_, before), (day, now) in zip(rows, rows[1:])}


def _correlation(pairs: list) -> float | None:
    n = len(pairs)
    mx, my = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    sx, sy = math.sqrt(sum((x - mx) ** 2 for x, _ in pairs)), math.sqrt(sum((y - my) ** 2 for _, y in pairs))
    return sum((x - mx) * (y - my) for x, y in pairs) / (sx * sy) if sx > 1e-9 and sy > 1e-9 else None


def check(closes: dict) -> list[dict]:
    """`closes`:`{代號: 收盤序列}`;兩邊都有的最近 `DAYS` 個交易日。資料不足的那一組就不給。"""
    out = []
    for a, a_name, a_unit, b, b_name, b_unit, claim, sign in PAIRS:
        try:
            left, right = _moves(closes[a], a_unit), _moves(closes[b], b_unit)
            days = sorted(set(left) & set(right))[-DAYS:]
            value = _correlation([(left[d], right[d]) for d in days]) if len(days) >= 40 else None
            if value is None:
                continue
            x, y = left[days[-1]], right[days[-1]]
            out.append({"date": days[-1], "a": a_name, "a_move": round(x, 2), "a_unit": a_unit, "b": b_name, "b_move": round(y, 2), "b_unit": b_unit,
                        "corr": round(value, 2), "claim": claim, "holds": x * y * sign > 0 and value * sign >= LINKED})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def _move(value: float, unit: str) -> str:
    return f"{value:+.0f}bp" if unit == "bp" else f"{value:+.2f}%"


def prompt_note(macro: dict | None) -> str:
    rows = ((macro or {}).get("CO_MOVE") or {}).get("rows") or []
    lines = [f"- {r['date'][5:].replace('-', '/')} {r['a']} {_move(r['a_move'], r['a_unit'])}、{r['b']} {_move(r['b_move'], r['b_unit'])};近 {DAYS} 個交易日的相關 {r['corr']:+.2f}。"
             + (f"「{r['claim']}」今天方向相符,可以寫成同時發生,但仍不是證明。" if r["holds"] else f"「{r['claim']}」今天不成立,不可以寫成當天漲跌的原因。") for r in rows]
    return "【今日核對：常見因果今天成不成立（程式計算）】\n" + "\n".join(lines) + "\n" if lines else ""


RULES = """- 利率影響的是長期評價（同樣的獲利願意付多少錢），不是單日漲跌的原因。2010 年以來回測，殖利率急升、油價單日漲 3%、黃金單日漲 2% 之後，台股隔天開盤都沒有比較差。
- 殖利率、美元、油價、黃金要寫成某一天股市漲跌的原因，必須有當天的報導這樣說，並且【今日核對】沒有寫「不成立」。做不到就只寫數字與位置，或寫「同一天…，兩者沒有證據有關」。
- 不要每天重複同一句「利率高壓低本益比」。沒有新變化就不寫。
- 台幣升貶先和韓元、日圓、人民幣比；沒有資料就不要只歸因於美元或外資匯出。
"""
