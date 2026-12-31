"""前瞻選股實驗的規則先寫死;公式、門檻或起算日不可默默改(使用者 2026-12-31 同意登記)。"""
import datetime as dt
import hashlib
import inspect
import re

import morning_report as mr
from backtest_data import selection_registry as reg


def _history(n, edge=0.0, start=dt.date(2027, 1, 4)):
    """40 檔、`n` 個平日;`edge` 為 1 時報酬完全照排名走。"""
    days, day = [], start
    while len(days) < n:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    out = []
    for i, day in enumerate(days):
        after = days[i + 1] if i + 1 < n else day + dt.timedelta(days=1)
        stocks = {}
        for k in range(40):
            drift = k if edge else (k * 7 + i * 13) % 40
            stocks[f"{k:04d}"] = {"open": 100.0, "close": 100 + drift / 10, "ranking_score": float(k), "per": 10 + k,
                                  "pbr": 1 + k / 40, "yield_pct": 40 - k, "daily_vol_pct": float((k * 11) % 40)}
        out.append({"session_date": day.isoformat(), "stocks": stocks, "generated_at": f"{after.isoformat()}T06:10:00+08:00"})
    return out


def test_only_signals_made_before_the_open_and_after_registration_count():
    days = _history(12, start=dt.date(2026, 12, 30))
    got = reg.samples(days, [], "ranking")
    assert got[0]["day"] == "2027-01-04" and len(got) == 12 - 3 - reg.HOLD
    days[3]["generated_at"] = "2027-01-05T09:00:00+08:00"                    # 開盤後才產生
    days[4].pop("generated_at")                                              # 沒有產生時間
    assert [r["day"] for r in reg.samples(days, [], "ranking")] == [r["day"] for r in got[2:]]


def test_dividends_are_added_back_and_unknown_events_void_the_stock():
    days = _history(7)
    ex = days[2]["session_date"]
    got, gone = reg.returns(days, 0, [{"code": "0000", "ex_date": ex, "kind": "息", "cash": 5.0},
                                      {"code": "0001", "ex_date": ex, "kind": "權", "cash": 0.0},
                                      {"code": "0002", "ex_date": days[1]["session_date"], "kind": "權", "cash": 0.0}])
    plain, _ = reg.returns(days, 0, [])
    assert round(got["0000"] - plain["0000"], 6) == 0.05 and "0001" not in got and gone == 1
    assert got["0002"] == plain["0002"]                                      # 進場當天才除權:買進價已經是除權後
    days[5]["stocks"].pop("0003")
    assert not any(r["day"] == days[0]["session_date"] for r in reg.samples(days, [], "ranking"))   # 缺超過 2%


def test_nothing_is_disclosed_between_looks():
    said = reg.report(_history(100), [])
    assert said.count("還沒到檢視日") == 2 and "IC" not in said and "／250 天" in said


def test_each_look_uses_only_the_days_up_to_it():
    rows = [{"ic": 0.2 + (i % 3) / 100, "excess": 0.02, "held": [str(k) for k in range(20)]} for i in range(250)]
    assert "通過" in reg.verdict(rows) and "通過" in reg.verdict(rows + [{"ic": -1, "excess": -1, "held": []}] * 100)
    assert "扣成本後每期 -" in reg.verdict([r | {"excess": -0.01} for r in rows]) and "第 250／500 天" not in reg.verdict(rows)
    assert "提早停止" in reg.verdict([r | {"ic": -0.01} for r in rows])
    flat = [{"ic": 0.02 if i % 2 else 0.018, "excess": -0.01, "held": [str(i)] * 20} for i in range(750)]
    assert "沒有證據" in reg.verdict(flat)


def test_both_scores_see_a_perfect_signal():
    rows = reg.samples(_history(30, edge=1), [], "ranking")
    assert rows and all(round(r["ic"], 6) == 1 and r["excess"] > 0 for r in rows)
    value = reg.score(_history(1)[0]["stocks"], "value")
    assert len(value) == 40 and abs(sum(value.values())) < 1e-9


def test_the_registered_rules_do_not_move_silently():
    """改了這裡就是另一個實驗:公式變了要把 START 改到下一個交易日,只改註解才可以只更新雜湊。"""
    assert (reg.START, reg.HOLD, reg.TOP, reg.COST) == ("2027-01-05", 5, 20, 0.00585)
    assert reg.LOOKS == ((250, 3.72, 0.0), (500, 2.63, 0.01), (750, 2.15, None))
    source = "".join(inspect.getsource(f) for f in (
        mr.calc_smart_money_score, mr.calc_breakout_score, mr._overheat_penalty, mr._attention_ranking_breakdown))
    assert hashlib.sha256(re.sub(r"\s", "", source).encode()).hexdigest()[:16] == reg.FORMULA
