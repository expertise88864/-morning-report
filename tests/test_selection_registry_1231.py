"""前瞻選股實驗的規則先寫死;公式、門檻或起算日不可默默改(使用者 2026-12-31 同意登記)。"""
import datetime as dt
import hashlib
import inspect
import json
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


def _events(exdiv=(), halts=(), missing=()):
    every = [d for i in range(60 * 6) if (d := (dt.date(2026, 12, 20) + dt.timedelta(days=i)).isoformat()) not in missing]
    return {"exdiv": {"days": every, "records": list(exdiv)}, "halts": {"days": every, "records": list(halts)}}


def test_only_signals_made_before_the_open_and_after_registration_count():
    days = _history(12, start=dt.date(2026, 12, 30))
    got = reg.samples(days, _events(), "ranking")
    assert got[0]["day"] == "2027-01-04" and len(got) == 12 - 3 - reg.HOLD
    days[3]["generated_at"] = "2027-01-05T09:00:00+08:00"                    # 開盤後才產生
    days[4].pop("generated_at")                                              # 沒有產生時間
    assert [r["day"] for r in reg.samples(days, _events(), "ranking")] == [r["day"] for r in got[2:]]


def test_dividends_are_added_back_and_unknown_events_void_the_stock():
    days = _history(7)
    ex = days[2]["session_date"]
    got, gone = reg.returns(days, 0, _events([{"code": "0000", "ex_date": ex, "kind": "息", "cash": 5.0},
                                      {"code": "0001", "ex_date": ex, "kind": "權", "cash": 0.0},
                                      {"code": "0002", "ex_date": days[1]["session_date"], "kind": "權", "cash": 0.0}]))
    plain, _ = reg.returns(days, 0, _events())
    assert round(got["0000"] - plain["0000"], 6) == 0.05 and "0001" not in got and gone == 1
    assert got["0002"] == plain["0002"]                                      # 進場當天才除權:買進價已經是除權後
    days[5]["stocks"].pop("0003")
    assert not any(r["day"] == days[0]["session_date"] for r in reg.samples(days, _events(), "ranking"))   # 缺超過 2%


def test_a_halt_inside_the_holding_period_voids_the_stock():
    """減資、分割、合併都先停牌再用新參考價復牌:進出場都有價格,但不能直接比(外審 PR #157)。"""
    days = _history(7)
    halts = [{"code": "0001", "halt_date": days[3]["session_date"], "resume_date": days[4]["session_date"]},
             {"code": "0002", "halt_date": days[6]["session_date"], "resume_date": ""}]
    got, gone = reg.returns(days, 0, _events(halts=halts))
    assert "0001" not in got and "0002" in got and gone == 1


def test_unverified_prices_and_collection_gaps_are_not_samples():
    days = _history(12)
    first = days[0]["session_date"]
    assert reg.samples(days, _events(), "ranking")[0]["day"] == first
    for at in (0, 1, reg.HOLD):
        days[at]["quotes_unverified"] = True
        assert first not in [r["day"] for r in reg.samples(days, _events(), "ranking")]
        days[at].pop("quotes_unverified")
    assert first not in [r["day"] for r in reg.samples(days, _events(missing=(days[3]["session_date"],)), "ranking")]
    empty = {"exdiv": {"records": []}, "halts": {"records": []}}
    assert reg.samples(days, empty, "ranking") == []


def test_event_history_outlives_the_experiment():
    """最後一次檢視在第 750 個可用交易日(三年多);紀錄先被刪掉的話,早期的樣本會整批消失。"""
    assert min(mr._EXDIV_KEEP_DAYS, mr._CORPACT_KEEP_DAYS) >= reg.LOOKS[-1][0] / 240 * 365 * 1.4


def test_nothing_is_disclosed_between_looks():
    said = reg.report(_history(100), _events())
    assert said.count("還沒到檢視日") == 2 and "IC" not in said and "／250 天" in said


def test_each_look_uses_only_the_days_up_to_it():
    rows = [{"ic": 0.2 + (i % 3) / 100, "excess": 0.02, "held": [str(k) for k in range(20)]} for i in range(250)]
    assert "通過" in reg.verdict(rows) and "通過" in reg.verdict(rows + [{"ic": -1, "excess": -1, "held": []}] * 100)
    assert "扣成本後每期 -" in reg.verdict([r | {"excess": -0.01} for r in rows]) and "第 250／500 天" not in reg.verdict(rows)
    assert "提早停止" in reg.verdict([r | {"ic": -0.01} for r in rows])
    flat = [{"ic": 0.02 if i % 2 else 0.018, "excess": -0.01, "held": [str(i)] * 20} for i in range(750)]
    assert "沒有證據" in reg.verdict(flat)


def test_both_scores_see_a_perfect_signal():
    rows = reg.samples(_history(30, edge=1), _events(), "ranking")
    assert rows and all(round(r["ic"], 6) == 1 and r["excess"] > 0 for r in rows)
    value = reg.score(_history(1)[0]["stocks"], "value")
    assert len(value) == 40 and abs(sum(value.values())) < 1e-9


def test_the_registered_rules_do_not_move_silently():
    """改了這裡就是另一個實驗:公式變了要把 START 改到下一個交易日,只改註解才可以只更新雜湊。"""
    assert (reg.START, reg.HOLD, reg.TOP, reg.COST) == ("2027-01-05", 5, 20, 0.00585)
    assert reg.LOOKS == ((250, 3.72, 0.0), (500, 2.63, 0.01), (750, 2.15, None))
    source = "".join(inspect.getsource(f) for f in (
        mr.calc_smart_money_score, mr.calc_breakout_score, mr._overheat_penalty, mr._attention_ranking_breakdown,
        mr.enrich_stock_attention_candidates, mr._industry_neutral_scores, mr._market_regime,
        mr._stock_news_catalysts, mr._shrunk_event_impact, mr._event_surprise_score))
    source += json.dumps([mr.REGIME_WEIGHTS, mr.MODEL_TARGETS, mr.MODEL_VERSION], sort_keys=True)
    assert hashlib.sha256(re.sub(r"\s", "", source).encode()).hexdigest()[:16] == reg.FORMULA
