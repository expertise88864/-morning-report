"""加權指數昨收:Yahoo ^TWII 少一天時改用證交所收盤。

12-09 實信:06:05 時 Yahoo 還沒有 12/08 的 K 棒,最後一筆仍是 12/07 的 38,886.28;
證交所 FMTQIK 給的是正確的 38,976.81。原本只在兩者相差 >0.3% 才覆寫,當天只漲
0.23%,所以昨收沿用前一天,開盤預測與「12/08 收盤」都錯。少一天要看**日期**,不是看差距。
證交所自己也可能延遲,所以小幅差距只在證交所的交易日正好是上一交易日時才覆寫(外審 PR #77)。
"""
import datetime as dt

import tw_holidays

#: 同一天兩邊數字小差異(Yahoo 偶發錯值以外的捨入)不覆寫;沿用原本的門檻。
VALUE_GAP = 0.003
#: 本班證交所收盤的交易日(YYYY-MM-DD),`morning_report.fetch_twse_taiex_close` 填;
#: 查不到日期(MI_INDEX 備援沒有日期)就是 None → 只用原本的差距門檻。
LAST_TWSE_DATE = None


def yahoo_bar_is_stale(last_bar, target_session_day: dt.date) -> bool:
    """Yahoo 最後一根 K 棒早於目標交易日的上一個交易日 → 少了一天。"""
    try:
        day = last_bar.date() if hasattr(last_bar, "date") else last_bar
        return day < tw_holidays.previous_session(target_session_day)
    except (TypeError, AttributeError, ValueError):
        return False


def _twse_is_current(target_session_day) -> bool:
    try:
        return LAST_TWSE_DATE == tw_holidays.previous_session(target_session_day).isoformat()
    except (TypeError, AttributeError, ValueError):
        return False


def use_twse(yahoo_last, twse_close, last_bar, target_session_day) -> bool:
    """要不要用證交所收盤覆寫 Yahoo 最後一筆。"""
    if not (twse_close and yahoo_last):
        return False
    return (abs(twse_close - yahoo_last) / twse_close > VALUE_GAP
            or (twse_close != yahoo_last and yahoo_bar_is_stale(last_bar, target_session_day)
                and _twse_is_current(target_session_day)))
