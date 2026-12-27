"""近五個交易日的「反應表」:給模型寫「市場反映了多少」用,不顯示在信上(2026-12-28 第三輪研究)。

12/26 的信寫法案與中方回應「還沒進到價格」,同一天的資料卻有費半與夜盤已經跌的紀錄:原本只給單日漲跌,
看不出消息之後累計走了多少。收盤價用行情表已經抓好的日線,不另外連網,不進計分。
"""
from __future__ import annotations

import math

NAMES = {"TAIEX": "加權", "SOX": "費半", "GSPC": "標普 500", "TSM": "台積電 ADR", "N225": "日經"}
DAYS, BASE = 5, 60


def rows(history: dict | None) -> list[dict]:
    out = []
    for key, name in NAMES.items():
        series = (history or {}).get(key)
        closes = [(str(d)[:10], float(v)) for d, v in series.items() if v is not None and float(v) > 0] if hasattr(series, "items") else []
        moves = [(day, (now / before - 1) * 100) for (_, before), (day, now) in zip(closes, closes[1:])]
        if len(moves) < 40:
            continue
        base = [m for _, m in moves[-BASE - DAYS:-DAYS]]          # 用這五天之前的 60 天當平常波動
        mean = sum(base) / len(base)
        usual = math.sqrt(sum((m - mean) ** 2 for m in base) / len(base))
        out.append({"name": name, "days": moves[-DAYS:], "total": 100 * (closes[-1][1] / closes[-1 - DAYS][1] - 1), "usual": usual})
    return out


def prompt_note(quotes: dict) -> str:
    lines = [f"- {r['name']}:" + "、".join(f"{int(d[5:7])}/{int(d[8:10])} {m:+.1f}%" for d, m in r["days"])
             + f";五日累計 {r['total']:+.1f}%;平常一天約 ±{r['usual']:.1f}%" for r in rows(quotes.get("MARKET_HISTORY"))]
    return ("\n【反應表:近五個交易日(程式計算;美股是美東日期,比台股晚一晚)】\n" + "\n".join(lines)
            + "\n寫「市場反映了多少」時,先找消息出現在哪一天,再看那天之後的累計與相對表現;那天之後已經動了,就不可以寫「還沒反映」。"
              "同一段時間可能有別的消息,寫「同一段時間」,不寫「因為」。\n") if lines else ""
