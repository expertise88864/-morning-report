"""00662 開盤預估 v3:加入「昨收溢價」(2026-12-27 使用者同意直接切換)。

昨收比 QQQ 換算的合理價貴,隔天就少漲;便宜就多漲。2022-09~2026-12 逐日往前重播 1,021 天,
平均誤差 0.51% → 0.31%,每一年都比較準;係數只用 2026-05-14 以前的資料估出。
美股休市時沒有新消息,QQQ 漲跌與溢價都不算(舊算法會把前一天的漲跌再算一次,2026-11-27 就是)。
"""
from __future__ import annotations

import datetime as dt

import us_market_session

VERSION = 3
QQQ, PREMIUM = 0.89, 0.82
#: 近五年最大的溢價是 3.9%;超過這個數字多半是資料錯了,退回舊算法。
MAX_PREMIUM = 6.0


def us_sessions(last: dt.date | None, target: dt.date | None) -> list | None:
    """台股上次收盤後到今天開盤前,有收盤的美股日(美東日期);不知道日期回 None。"""
    if not last or not target or last >= target:
        return None
    days = [last + dt.timedelta(days=i) for i in range((target - last).days)]
    return [d for d in days if d.weekday() < 5 and not us_market_session._holiday(d)]


def healthy(closes, last_price: float, last=None) -> bool:
    """00662 歷史收盤能不能拿來算溢價:沒有卡價(重複的收盤不到一成五),而且同一天的收盤和官方昨收差不到 1%。

    舊算法用「對 QQQ 的倍數落在 0.85~1.15」判斷資料壞掉,但那條在正常資料上也有 81% 的日子不過(2022-09~2026-12,
    近兩年是全部),不能沿用:那些日子新算法的平均誤差是 0.31%,舊算法是 0.51%。
    """
    moves = closes.pct_change().dropna().abs()
    if len(moves) < 20 or float((moves < 1e-6).mean()) > 0.15:
        return False
    same = [float(v) for day, v in closes.items() if last and day.date() == last]
    return not same or abs(same[-1] / last_price - 1) <= 0.01


def implied(qqq: float, fx: float, premium_pct: float | None, last=None, target=None) -> tuple | None:
    """(漲跌比例, 白話算法);缺溢價或溢價離譜時回 None,由呼叫端用舊算法。`qqq`、`fx` 是比例,溢價是 %。"""
    if us_sessions(last, target) == []:
        return fx, "美股休市、沒有新收盤，只算匯率變動"
    if premium_pct is None or not abs(premium_pct) <= MAX_PREMIUM:
        return None
    return (QQQ * qqq + fx - PREMIUM * premium_pct / 100,
            f"QQQ 漲跌的 {QQQ} 倍＋匯率變動−昨收溢價的 {PREMIUM} 倍（溢價 {premium_pct:+.2f}%）")


def reason(fair: dict | None) -> str:
    """預估表裡 00662 那一列的小字:昨收貴或便宜多少。"""
    if "美股休市" in str((fair or {}).get("method") or ""):
        return "美股休市，只算匯率"
    premium = (fair or {}).get("premium_pct")
    if (fair or {}).get("model_version") != VERSION or not isinstance(premium, (int, float)) or abs(premium) < 0.3:
        return "公允價"
    return f"昨收比合理價{'貴' if premium > 0 else '便宜'} {abs(premium):.1f}%，所以{'少' if premium > 0 else '多'}算一點"
