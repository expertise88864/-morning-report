"""已上線 PR #103、#105、#107–#111 補審(gpt-6.3-astra,2026-12-24)確認的缺陷,一條一個回歸測試。"""
import datetime as dt
import inspect
import json

import pandas as pd
import pytest

import announcement_filter as af
import bar_gaps
import brief_blocks as bb
import figure_guard as fg
import index_open as io_
import market_table as mt
import morning_report as mr
import official_quotes as oq
import second_source as ss
import tw_holidays
import weather_cwa
import weather_dedupe as wd


@pytest.fixture(autouse=True)
def _fresh_run(monkeypatch):
    monkeypatch.setattr(io_, "_FOUND", {})


KNOWN = {"day": {"SOX": -2.91}, "level": {"TAIEX": (37600.0, 37271.13), "2330": (2042.0, 2065.0)}, "stance": "中性"}
BOTH_DOWN = {**KNOWN, "level": {"TAIEX": (36800.0, 37271.13), "2330": (2042.0, 2065.0)}}


class _R:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


# ── #110 寄出前核對:寧可不改 ─────────────────────────
@pytest.mark.parametrize("text", [
    "聯發科今日開高", "- 個股｜聯發科今日開高｜理由",                                    # 別家公司,本報沒有預測
    "若加權模型估計開盤 38,900 點，則調整策略", "昨日加權模型估計開盤 38,900 點",
    "[加權模型估計開盤 38,900 點](https://example.com/a)", "[偏空判斷失效](https://example.com/b)",
    "若科技股反攻，費半漲 2.91% 即可收復失地", "外資的偏空判斷失效", "美系外資偏空判斷推翻",
    "假如台積電開高，則觀察量能", "外資表示：偏空判斷失效", "高盛認為，偏空判斷推翻",
    "前天台積電開高", "外資預估台積電開高", "先前估計，加權開高", "外資預估加權開盤 38,900 點", "投信指出，2330 合理價 2,107 元",
])
def test_guard_leaves_other_subjects_conditions_and_links_alone(text):
    assert fg.correct(text, KNOWN) == (text, []) and fg.correct(text, BOTH_DOWN) == (text, [])


@pytest.mark.parametrize("before, after", [
    ("- 判斷一｜今日開盤小高｜理由", "- 判斷一｜今日開盤小低｜理由"), ("今日預估開高", "今日預估開低"),
    ("偏空判斷推翻", "上述判斷推翻"), ("本報偏空判斷失效", "本報上述判斷失效"),
    ("費半漲 2.91%，若續強再看", "費半跌 2.91%，若續強再看"),
])
def test_guard_still_corrects_the_reports_own_statements(before, after):
    assert fg.correct(before, BOTH_DOWN)[0] == after


# ── #109 第二來源與補值 ───────────────────────────────
def _twse(months):
    return lambda url, params=None, **_: _R({"data": months.get(params["date"], [])})


DEC = {"20261201": [["115/12/01", "38,000", "1", "1", "38,100"], ["115/12/02", "38,100", "1", "1", "38,200"]],
       "20261001": [["115/10/30", "36,000", "1", "1", "36,100"]]}


@pytest.mark.parametrize("november", [[], [["115/11/27", "37,000", "1", "1", "37,100"], ["115/11/30", "--", "1", "1", "--"]],
                                      [["115/11/30", "0", "1", "1", "0"]]])
def test_an_incomplete_month_never_reaches_history(november):
    get = _twse({**DEC, "20261101": november})
    assert list(ss.taiex_sessions(get, "2026-12-03")) == ["2026-12-01", "2026-12-02"]
    history = [{"target_session_date": "2026-12-01", "actual_taiex_prev_close": 37900.0}]
    closes = {"2026-11-30": 37900.0}
    assert ss.official_taiex(history, {}, closes, get, "2026-12-03") == 0
    assert history[0]["actual_taiex_prev_close"] == 37900.0 and closes["2026-11-30"] == 37900.0


def test_an_empty_current_month_is_normal_in_the_first_days():
    get = _twse({"20261201": DEC["20261201"], "20261101": [["115/11/30", "37,000", "1", "1", "37,100"]]})
    assert list(ss.taiex_sessions(get, "2027-01-02"))[-1] == "2026-12-02"


def test_each_instrument_is_compared_on_its_own_session():
    row = {"session": "2026-12-22", "close": 100.0, "prev_close": 99.0, "change_pct": 1.01}
    before = dict(row)
    assert ss._compare("SOX", row, ("2026-12-23", 100.1, 105.0)) == "unchecked" and row == before
    assert ss._compare("SOX", {k: v for k, v in row.items() if k != "session"}, ("2026-12-23", 100.1, 105.0)) == "unchecked"
    assert '["session"]' in inspect.getsource(mr.fetch_macro_indicators)


def test_a_small_close_difference_never_produces_an_invented_previous_close():
    row = {"date": "2026-12-23", "close": 100.0, "prev_close": 100.0, "change_pct": 0.0}
    before = dict(row)
    assert ss._compare("QQQ", row, ("2026-12-23", 100.15, 100.0)) == "disagree" and row == before
    assert ss._compare("QQQ", row, ("2026-12-23", 100.15, 100.15)) == "disagree" and row == before     # 漲跌幅相同也不算一致
    assert ss._compare("QQQ", row, ("2026-12-23", 100.01, 99.0)) == "fixed" and row["prev_close"] == 99.0


@pytest.mark.parametrize("tz, symbol, before, after, expected", [
    ("America/New_York", "^SOX", "2026-12-23", "2026-12-28", "2026-12-24"),      # 12/25 耶誕休市
    ("America/New_York", "SPY", "2026-04-01", "2026-04-06", "2026-04-02"),       # 04/03 耶穌受難日
    ("America/New_York", "SPY", "2026-12-24", "2026-12-28", None),
    ("America/New_York", "SPY", "2026-12-18", "2026-12-23", "2026-12-22"),
    ("America/New_York", "CL=F", "2026-12-23", "2026-12-28", None),              # 期貨休市日不同,說不準
    ("Asia/Tokyo", "^N225", "2026-12-18", "2026-12-22", "2026-12-21"),
    ("Asia/Tokyo", "^N225", "2026-04-28", "2026-05-07", None),
])
def test_the_missing_session_is_a_trading_day_or_nothing(tz, symbol, before, after, expected):
    day = bar_gaps.missing_session(dt.date.fromisoformat(before), dt.date.fromisoformat(after), tz, symbol)
    assert (day.isoformat() if day else None) == expected


def test_new_year_on_saturday_has_no_substitute_closure():
    assert bar_gaps.missing_session(dt.date(2027, 12, 30), dt.date(2028, 1, 3), "America/New_York") == dt.date(2027, 12, 31)


# ── #111 09:01 指數 ───────────────────────────────────
def _index(value="38,493.54", calls=None):
    def get(url, params, **_):
        if calls is not None:
            calls.append(params["date"])
        return _R({"date": params["date"], "fields": ["時間", "發行量加權股價指數"], "data": [["09:01:00", value]]})
    return get


def _boom(*a, **k):
    raise OSError("blocked")


def test_a_found_value_survives_a_later_failure_and_is_not_asked_twice():
    calls, day = [], "2026-12-23"
    assert io_.backfill([{"target_session_date": day, "pred_taiex": 38000.0}], _index(calls=calls), "2026-12-24") == 1
    stored = [{"target_session_date": day, "actual_open_taiex": 38600.0},
              {"target_session_date": "2026-12-22", "actual_open_taiex": 38600.0}]
    assert io_.backfill(stored, _boom, "2026-12-24") == 1 and calls == ["20261223"]
    assert stored[0][io_.FIELD] == 38493.54 and io_.FIELD not in stored[1]


def test_only_the_newest_day_is_asked_before_the_official_open_is_known():
    calls = []
    history = [{"target_session_date": d, "pred_taiex": 38000.0} for d in ("2026-12-21", "2026-12-22", "2026-12-23")]
    assert io_.backfill(history, _index(calls=calls), "2026-12-24") == 1 and calls == ["20261223"]


def test_calibration_sees_the_refreshed_index():
    source = inspect.getsource(mr._phase_taifex_and_chips)
    assert source.index("_index_open.backfill(history") < source.index("calibrate_predictions(")


# ── #107／#105 天氣 ───────────────────────────────────
NAMES = ["彰化市", "台中北區"]


def test_weather_keeps_the_better_result_of_each_place():
    a, b, backup = {"name": "彰化市"}, {"name": "台中北區"}, {"name": "彰化市", "source": weather_cwa.SOURCE}
    for before, again, after in (([a], [b], [a, b]), ([b], [a], [a, b]), ([a], [backup, b], [a, b]), ([backup, b], [a], [a, b])):
        quotes = {"WEATHER": before}
        wd.refetch(quotes, lambda again=again: again, NAMES)
        assert quotes["WEATHER"] == after


def _meteo(rain):
    days = [f"2026-12-{d}" for d in (24, 25, 26)]
    return {"daily": {"time": days, "temperature_2m_max": [20] * 3, "temperature_2m_min": [15] * 3, "weather_code": [0],
                      "precipitation_probability_max": rain}}


def test_unpublished_rain_probability_is_never_zero(monkeypatch):
    monkeypatch.setattr(weather_cwa, "fill", lambda locs, *_: locs)
    monkeypatch.setattr(mr, "_http_get", lambda *a, **k: _R(_meteo([10, None, 0])))
    locs = mr.fetch_weather()
    assert [w["rain_prob"] for w in locs[0]["week"]] == [10, None, 0]
    assert ">—</span>" in mr._render_weather_html(locs) and ">0%</span>" in mr._render_weather_html(locs)
    for rain in (None, [], [None, 10, 10]):
        monkeypatch.setattr(mr, "_http_get", lambda *a, rain=rain, **k: _R(_meteo(rain)))
        assert mr.fetch_weather() == []         # 今天沒有降雨機率就交給備援


def test_weather_text_is_escaped_and_sunday_also_retries():
    page = mr._render_weather_html([{"name": "彰化市", "t_min": 1, "t_max": 2, "rain_prob": 3, "label": "<a href=x>晴</a>"}])
    assert "<a href=x>" not in page and "&lt;a href=x&gt;晴" in page
    source = inspect.getsource(mr.run_weekend_digest)
    assert source.index("weather_dedupe.refetch(") < source.index("_render_weather_html(")


# ── #105 判斷列 ───────────────────────────────────────
def test_judgement_rows_keep_decimals_and_long_topics():
    assert bb._call_cells("2.5%利率｜成長股承壓｜估值折現率上升｜利率回落")[0] == "2.5%利率：成長股承壓"
    assert bb._call_cells("3. 籌碼風險｜結論｜原因｜條件")[0] == "籌碼風險：結論"
    topic = "費城半導體與台積電 ADR 對台股開盤的影響"
    assert len(topic) > 16
    assert bb.split_stance(f"- {topic}｜偏弱｜跌幅大｜費半翻紅")["calls"] == [(f"{topic}：偏弱", "跌幅大", "費半翻紅")]


# ── #108 ──────────────────────────────────────────────
def test_material_control_deficiency_is_news():
    assert not af.routine({"title": "公告本公司內部控制制度專案審查發現重大缺失"}, {})
    assert af.routine({"title": "公告本公司內部控制制度專案審查報告"}, {})


def test_a_missing_session_is_found_even_when_it_barely_moved(monkeypatch):
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset({"2026-01-01"}))
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-10-01", "2026-01-05") if d.strftime("%m-%d") != "01-01"]
    full = [(d, 30000.0 + 100 * i) for i, d in enumerate(days)]
    full[-2] = (full[-2][0], round(full[-3][1] * 1.0004, 2))          # 01/02 只動 0.04%
    quotes = {"TAIEX_PRED": {"last_close": full[-1][1]}, "LAST_TRADING_SESSION": full[-1][0],
              "TAIEX_SESSION_PCT": round((full[-1][1] / full[-2][1] - 1) * 100, 2)}

    def row(history):
        return mt.rows({**quotes, "MARKET_HISTORY": {"TAIEX": history}})[0][1][0]
    good, gap = row(full), row(full[:-2])
    assert full[-2][0] == "2026-01-02" and [gap[k] for k in ("d5", "m1", "ytd")] == [good[k] for k in ("d5", "m1", "ytd")]


def test_an_unscheduled_closure_is_not_filled_in(monkeypatch):
    """颱風日不在休市日表:前一筆日期較早但收盤相同,補了會讓 5 日變成 4 日。"""
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset())
    history = [(d.strftime("%Y-%m-%d"), 30000.0 + 100 * i) for i, d in enumerate(pd.bdate_range("2026-05-01", "2026-07-09"))]
    quotes = {"TAIEX_PRED": {"last_close": 36000.0}, "LAST_TRADING_SESSION": "2026-07-13",      # 07/10 星期五颱風停市
              "TAIEX_SESSION_PCT": round((36000.0 / history[-1][1] - 1) * 100, 2), "MARKET_HISTORY": {"TAIEX": history}}
    assert mt.rows(quotes)[0][1][0]["d5"] == round((36000.0 / history[-5][1] - 1) * 100, 2)


# ── #103 歷史價格 ─────────────────────────────────────
def _day(session, codes, close=100.0, date=None):
    fields = ["證券代號", "證券名稱", "成交股數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)", "漲跌價差"]
    rows = [[c, c, "1", "1", f"{close}", f"{close}", f"{close}", f"{close}", "", "0"] for c in codes]
    return {"stat": "OK", "date": date or session.replace("-", ""), "tables": [
        {"fields": ["指數", "收盤指數"], "data": [["發行量加權股價指數", "38,000.00"]]}, {"fields": fields, "data": rows}]}


def _record(day, codes, **extra):
    price = {c: {"open": 100.0, "close": 100.0} for c in codes}
    return {"session_date": day, "taiex_close": 38000.0, "stocks": {c: dict(p) for c, p in price.items()},
            "label_prices": price, "label_prices_complete": True, **extra}


def test_a_price_for_a_stock_that_did_not_trade_is_removed_and_labels_become_incomplete():
    history = {d: _record(d, ("2330", "1101")) for d in ("2026-12-17", "2026-12-18")}
    history["2026-12-17"]["quotes_checked"] = True
    assert oq.repair(history, lambda *a, **k: _R(_day("2026-12-18", ["2330"])), []) == 1
    fixed = history["2026-12-18"]
    assert set(fixed["stocks"]) == set(fixed["label_prices"]) == {"2330"} and fixed["label_prices_complete"] is False


@pytest.mark.parametrize("date", ["20261217", "", None])
def test_another_days_table_is_never_accepted(date):
    payload = _day("2026-12-18", ["2330"], close=50.0)
    payload["date"] = date
    history, errors = {"2026-12-18": _record("2026-12-18", ("2330",))}, []
    assert oq.repair(history, lambda *a, **k: _R(payload), errors) == 0
    assert errors and not history["2026-12-18"].get("quotes_checked")
    assert history["2026-12-18"]["stocks"]["2330"]["close"] == 100.0


def test_a_clean_check_is_saved_so_the_next_run_moves_on(monkeypatch):
    saved = []
    monkeypatch.setattr(mr, "load_twse_top100_archive", lambda: [])
    monkeypatch.setattr(mr, "save_model_history_records", saved.append)
    monkeypatch.setattr(mr, "_http_get", lambda *a, **k: _R(_day("2026-12-18", ["2330"])))
    record = _record("2026-12-18", ("2330",))
    mr.backfill_model_history([record], ["2026-12-18"])
    assert len(saved) == 1 and saved[0][0]["quotes_checked"] is True
    mr.backfill_model_history([record], ["2026-12-18"])
    assert len(saved) == 1


def _settled(tmp_path, monkeypatch, checked, res=None, sessions=8):
    monkeypatch.setattr(mr, "FORECAST_LEDGER_FILE", tmp_path / "ledger.json")
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-12-01", periods=sessions)]
    history = [_record(d, ("2330", "1101")) for d in days]
    history[0] = _record(days[0], ("2330",), quotes_checked=checked)          # 核對後 1101 那天沒有成交
    mr.FORECAST_LEDGER_FILE.write_text(json.dumps([{
        "type": "top5", "status": "entered", "target_session": days[0], "codes": ["2330", "1101"],
        "entry": {"2330": 90.0, "1101": 90.0}, "taiex_entry": 38000.0, "res": res or {}}]), encoding="utf-8")
    mr.update_top5_ledger(history, [], dt.datetime(2027, 1, 5, 6, tzinfo=mr.TPE), "2027-01-05", sessions=days,
                          taiex_opens={d: 38000.0 for d in days},
                          exdiv_history={"since": "2026-11-01", "records": [],
                                         "days": [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-11-01", "2027-01-31")]})
    return json.loads(mr.FORECAST_LEDGER_FILE.read_text(encoding="utf-8"))[0]


def test_an_entry_without_a_real_price_is_voided_not_settled(tmp_path, monkeypatch):
    row = _settled(tmp_path, monkeypatch, True)
    assert (row["status"], row["void_reason"], row["n_priced"], row["n_codes"]) == ("void", "entry_prices_incomplete", 1, 2)
    assert row["res"] == {}
    assert _settled(tmp_path, monkeypatch, False)["status"] == "entered"       # 還沒核對過:不能斷定那檔沒成交
    done = {"5": {"excess_pct": 1.0}}
    row = _settled(tmp_path, monkeypatch, True, done, sessions=24)              # 已有成績的不動,20 日不可再用那個進場價
    assert row["res"]["5"] == done["5"] and row["status"] == "entered"
    assert row["res"]["20"] == {"void": True, "reason": "entry_prices_incomplete", "n_priced": 1, "n_held": 2}
