"""近五個交易日的「反應表」:給模型寫「市場反映了多少」用,不顯示在信上(2026-12-28 第三輪研究)。

12/26 的信寫法案與中方回應「還沒進到價格」,同一天的資料卻有費半與夜盤已經跌的紀錄:原本只給單日漲跌,
看不出消息之後累計走了多少。收盤價用行情表已經抓好的日線,不另外連網,不進計分。
"""
from __future__ import annotations

import math

import fed_odds
import news_clock
from sector_rotation import sector_rotation

NAMES = {"TAIEX": "加權", "SOX": "費半", "GSPC": "標普 500", "TSM": "台積電 ADR", "N225": "日經"} | {k: name for k, (name, _) in news_clock.COMPANIES.items() if k != "2330"}
DAYS, BASE = 5, 60


def rows(history: dict | None) -> list[dict]:
    out = []
    for key, name in NAMES.items():
        closes = [(str(d)[:10], float(v)) for d, v in (history or {}).get(key) or [] if v is not None and float(v) > 0]      # `market_table.fetch` 的 [(日期, 收盤)]
        moves = [(day, (now / before - 1) * 100) for (_, before), (day, now) in zip(closes, closes[1:])]
        if len(moves) < 40:
            continue
        base = [m for _, m in moves[-BASE - DAYS:-DAYS]]          # 用這五天之前的 60 天當平常波動
        mean = sum(base) / len(base)
        usual = math.sqrt(sum((m - mean) ** 2 for m in base) / len(base))
        out.append({"name": name, "days": moves[-DAYS:], "total": 100 * (closes[-1][1] / closes[-1 - DAYS][1] - 1), "usual": usual})
    return out


def sectors(snapshot) -> str:
    """類股近五日:12/28 的信只看一天,寫「錢換手到伺服器零組件」,同一封的五日表卻是電子零組件跌最多。"""
    table = sector_rotation([e for e in snapshot or [] if isinstance(e, dict)]).get("table") or []
    return "- 台股類股近五日中位漲跌:" + "、".join(f"{r['industry']} {r['median_5d']:+.1f}%({r['up_5d']}/{r['members']} 檔漲)" for r in table) if table else ""


def prompt_note(quotes: dict) -> str:
    lines = [f"- {r['name']}:" + "、".join(f"{int(d[5:7])}/{int(d[8:10])} {m:+.1f}%" for d, m in r["days"])
             + f";五日累計 {r['total']:+.1f}%;平常一天約 ±{r['usual']:.1f}%" for r in rows(quotes.get("MARKET_HISTORY"))]
    lines += [text for text in [fed_odds.prompt_note(quotes.get("MARKET_HISTORY")), sectors(quotes.get("TW_UNIVERSE_SNAPSHOT"))] if text]
    return ("\n【反應表:近五個交易日(程式計算;美股是美東日期,比台股晚一晚)】\n" + "\n".join(lines)
            + "\n寫個股時拿它和費半、標普 500 同幾天的漲跌比,寫差多少;消息之後已經動了,就不可以寫「還沒反映」。"
              "同一段時間可能有別的消息,寫「同一段時間」,不寫「因為」。"
              "寫資金從哪一類股換到哪一類股,單日與五日都要同方向;只有單日成立就寫「上一個交易日」,並寫出五日是漲是跌。\n") if lines else ""
