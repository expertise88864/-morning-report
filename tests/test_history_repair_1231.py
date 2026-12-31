"""歷史資料的地基(使用者 2026-12-31 同意):假交易日不留、更正價格後動能跟著重算、法人缺席不是 0。"""
import gzip
import json

import market_facts
import model_history_store as store
import morning_report as mr
import official_quotes as oq


def _day(day, close, **more):
    return {"session_date": day, "taiex_close": 40000.0, "model_version": "t",
            "stocks": {"0000": {"code": "0000", "close": close, "day_pct": 99.0, "pct_5d": 99.0, "ma20_dist_pct": 99.0}}, **more}


def _read(path):
    return [r["session_date"] for r in json.loads(gzip.decompress(path.read_bytes()))]


def test_a_sunday_is_never_a_session():
    assert store.is_session("2026-09-18") and not store.is_session("2026-09-20")
    assert mr._latest_completed_session(["2026-09-18", "2026-09-20"], "2026-09-21") == "2026-09-18"


def test_the_stored_sunday_disappears_on_the_next_write(tmp_path, monkeypatch):
    folder = tmp_path / "h"
    folder.mkdir()
    month = folder / "2026-09.json.gz"
    monkeypatch.setattr(mr, "MODEL_HISTORY_DIR", folder)
    monkeypatch.setattr(mr, "MODEL_HISTORY_FILE", tmp_path / "none.json")
    month.write_bytes(gzip.compress(json.dumps([_day("2026-09-18", 10.0), _day("2026-09-20", 10.0)]).encode()))
    store.write_partition_manifest(folder, rewritten={month.name})
    assert [r["session_date"] for r in mr.load_model_history()] == ["2026-09-18"]
    mr.save_model_history(_day("2026-09-20", 10.0))
    assert len(_read(month)) == 2                                            # 星期日的紀錄不會觸發寫入
    mr.save_model_history(_day("2026-09-21", 11.0))
    assert _read(month) == ["2026-09-18", "2026-09-21"]
    assert store.verify_history_integrity(folder, strict=True)["ok"]


def test_momentum_is_rebuilt_from_stored_closes_once():
    days = [f"2026-10-{d:02d}" for d in range(1, 22)]
    existing = {d: _day(d, 100.0 + i) for i, d in enumerate(days)}
    existing[days[3]]["quotes_unverified"] = True
    assert store.refresh_momentum(existing, oq.trusted) == 20
    first, last = existing[days[0]]["stocks"]["0000"], existing[days[-1]]["stocks"]["0000"]
    assert first["day_pct"] == first["pct_5d"] == 99.0                       # 前面沒有收盤:維持原值,不猜
    assert last["day_pct"] == round((120 / 119 - 1) * 100, 2)
    assert last["pct_5d"] == round((120 / 115 - 1) * 100, 2)
    assert last["ma20_dist_pct"] == round((120 / 110.5 - 1) * 100, 2)
    assert existing[days[3]]["stocks"]["0000"]["day_pct"] == 99.0            # 還沒核對的日子留到下一班
    assert store.refresh_momentum(existing, oq.trusted) == 0


def test_a_corrected_day_reopens_the_nineteen_after_it(monkeypatch):
    days = [f"2026-11-{d:02d}" for d in range(1, 26)]
    existing = {d: _day(d, 100.0, momentum_checked=True, quotes_checked=True) for d in days}
    existing[days[2]].pop("quotes_checked")
    existing[days[2]]["quotes_unverified"] = True
    monkeypatch.setattr(oq, "fetch_payload", lambda *a: {})
    monkeypatch.setattr(oq, "taiex_close", lambda p: 40000.0)
    monkeypatch.setattr(oq, "parse_day", lambda p: [
        {"code": "0000", "close": 110.0, "open": 110.0, "volume": 1, "trade_value": 1}])
    assert oq.repair(existing, None, []) == 1
    assert [d for d in days if not existing[d].get("momentum_checked")] == days[3:22]
    store.refresh_momentum(existing, oq.trusted)
    assert existing[days[3]]["stocks"]["0000"]["day_pct"] == -9.09


def test_the_marks_survive_compaction(tmp_path, monkeypatch):
    monkeypatch.setattr(mr, "MODEL_HISTORY_DIR", tmp_path / "h")
    monkeypatch.setattr(mr, "MODEL_HISTORY_FILE", tmp_path / "none.json")
    monkeypatch.setattr(mr, "MODEL_HISTORY_COMPACT_AFTER_SESSIONS", 0)
    mr.save_model_history(_day("2026-12-30", 10.0, momentum_checked=True, generated_at="2026-12-31T06:30:00+08:00"))
    kept = mr.load_model_history()[0]
    assert kept["compact"] and kept["momentum_checked"] and kept["generated_at"].startswith("2026-12-31T06:30")


def _pool(lot):
    return [{"code": f"{i:04d}", "close": 10.0, "market_cap": 100 - i, "foreign_lot": lot, "invest_lot": 0.0,
             "dealer_lot": 0.0, "total_lot": lot, "inst_buy_vol_ratio": 0.0} for i in range(12)]


def test_missing_flows_are_absent_not_zero():
    gone, there = _pool(0.0), _pool(5.0)
    assert mr._foreign_top10_total(gone) is None and mr._foreign_top10_total(there) == 50
    stance = mr._compute_stance_score({"FOREIGN_TOP10_TOTAL": mr._foreign_top10_total(gone)})
    assert "foreign_top10" in stance["missing"]
    assert mr._snapshot_for_model(gone)["0000"]["foreign_lot"] is None
    assert mr._snapshot_for_model(there)["0000"]["foreign_lot"] == 5.0
    assert "資料缺席" in market_facts.flow_text(gone[0], True) and "+0張" not in market_facts.flow_text(gone[0], True)
    assert not market_facts.flows_missing([]) and not market_facts.flows_missing(there)


def test_the_fred_card_carries_the_required_notice():
    card = mr._render_macro_vintage_html([{"zh": "CPI", "mode": "pct", "period": "2026-11-01", "first_change": 0.3}])
    assert "not endorsed or certified by the Federal Reserve Bank of St. Louis" in card
