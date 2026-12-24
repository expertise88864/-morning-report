"""個股行情的日期核對(2026-12-22):歷史裡有一批交易日整批存成別天的價格。"""
import datetime as dt

import pandas as pd
import pytest

import official_quotes as oq
import tw_holidays


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(oq, "EXPECTED", None)
    monkeypatch.setattr(oq, "VERIFIED", None)
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset())


def _payload(rows):
    fields = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價",
              "收盤價", "漲跌(+/-)", "漲跌價差"]
    return {"stat": "OK", "tables": [{"fields": ["指數"], "data": []}, {"fields": fields, "data": rows}]}


_DAY = _payload([
    ["2330", "台積電", "36,160,506", "9", "72,000,000", "2,000.00", "2,020.00", "1,990.00", "2,000.00",
     "<p style= color:green>-</p>", "50.00"],
    ["0050", "元大台灣50", "1,000", "9", "93,000", "93.00", "94.00", "92.00", "93.50",
     "<p style= color:red>+</p>", "0.50"]])


class _Resp:
    def __init__(self, payload, day=None):
        self.payload = {**payload, "date": day} if day else payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def _expect(day):
    oq.expect(dt.date.fromisoformat(day))


def test_expected_session_is_the_previous_trading_day():
    _expect("2026-12-21")                       # 星期一 → 上星期五
    assert oq.EXPECTED == "2026-12-18"


def test_a_feed_from_the_right_day_is_used_as_is():
    _expect("2026-12-16")
    rows = [{"Date": "1151215", "Code": "2330"}]
    assert oq.ensure(rows, lambda *a, **k: pytest.fail("不該再抓"), []) is rows
    assert not oq.unverified("2026-12-15")


@pytest.mark.parametrize("feed_day", ["1151214", "1151216"])
def test_a_feed_from_another_day_is_replaced_by_that_days_official_quotes(feed_day):
    """早一天=清晨還沒更新;晚一天=收盤後補跑。兩種都要換成應有的那一天,而且含 ETF。"""
    _expect("2026-12-16")
    seen, degraded = {}, []

    def get(url, params=None, **kw):
        seen.update(params)
        return _Resp(_DAY, params["date"])
    out = oq.ensure([{"Date": feed_day, "Code": "2330", "ClosingPrice": "1"}], get, degraded)
    assert seen["date"] == "20261215" and not degraded
    by_code = {r["Code"]: r for r in out}
    assert float(by_code["2330"]["ClosingPrice"]) == 2000.0 and float(by_code["2330"]["Change"]) == -50.0
    assert float(by_code["0050"]["Change"]) == 0.5
    assert oq.feed_session(out) == "2026-12-15" and not oq.unverified("2026-12-15")


def test_an_unannounced_closure_keeps_the_latest_session():
    """颱風休市不在休市日表:證交所該日查無資料時,每日檔就是最近一個交易日,不是錯的。"""
    _expect("2026-12-16")
    rows, degraded = [{"Date": "1151214", "Code": "2330"}], []
    out = oq.ensure(rows, lambda *a, **k: _Resp({"stat": "很抱歉，沒有符合條件的資料!"}), degraded)
    assert out is rows and not degraded and not oq.unverified("2026-12-14")


def test_when_the_right_day_cannot_be_fetched_the_mail_goes_out_but_history_is_flagged():
    _expect("2026-12-16")
    rows, degraded = [{"Date": "1151214", "Code": "2330"}], []

    def boom(*a, **k):
        raise OSError("down")
    assert oq.ensure(rows, boom, degraded) is rows
    assert degraded == ["quotes:wrong_session"] and oq.unverified("2026-12-15")


def _bars(days, closes):
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": [100.0] * len(days)}, index=pd.to_datetime(days))


def test_an_intraday_bar_is_never_taken_as_the_previous_close():
    _expect("2026-12-16")
    rows = oq.ensure([], lambda *a, **k: _Resp(_DAY, k["params"]["date"]), [])
    out = oq.align(_bars(["2026-12-14", "2026-12-15", "2026-12-16"], [2050.0, 2000.0, 2015.0]), "2330", rows)
    assert str(out.index[-1].date()) == "2026-12-15" and out["Close"].iloc[-1] == 2000.0
    assert out["Volume"].iloc[-1] == 100.0      # 同一天兩邊都有時,成交量維持 Yahoo 口徑


def test_a_missing_bar_is_filled_from_the_exchange():
    _expect("2026-12-16")
    rows = oq.ensure([], lambda *a, **k: _Resp(_DAY, k["params"]["date"]), [])
    out = oq.align(_bars(["2026-12-11", "2026-12-14"], [2060.0, 2050.0]), "2330", rows)
    assert len(out) == 3 and out["Close"].iloc[-1] == 2000.0 and out["Volume"].iloc[-1] == 36160506.0
    tz = _bars(["2026-12-14"], [2050.0]).tz_localize("Asia/Taipei")
    assert oq.align(tz, "2330", rows)["Close"].iloc[-1] == 2000.0


def _day_with_index(close=38000.0):
    payload = _payload(_DAY["tables"][1]["data"])
    payload["tables"][0] = {"fields": ["指數", "收盤指數"], "data": [["發行量加權股價指數", f"{close:,.2f}"]]}
    return payload


def test_a_failed_alignment_keeps_the_original_bars():
    _expect("2026-12-16")
    broken = pd.DataFrame({"Close": [1.0]}, index=["不是日期"])
    assert oq.align(broken, "2330", []) is broken


def test_repair_rewrites_prices_once_and_keeps_other_features(monkeypatch):
    monkeypatch.setattr(oq, "KNOWN_WRONG_SESSIONS", frozenset({"2026-12-15"}))
    history = {
        "2026-12-14": {"session_date": "2026-12-14", "stocks": {"2330": {"close": 2050.0}}},
        "2026-12-15": {"session_date": "2026-12-15", "taiex_close": 1.0,
                       "stocks": {"2330": {"open": 1980.0, "close": 2015.0, "foreign_lot": 7.0},
                                  "9999": {"close": 5.0}},
                       "label_prices": {"2330": {"open": 1980.0, "close": 2015.0}}},
        "2026-12-16": {"session_date": "2026-12-16", "taiex_close": 38000.0,     # 價格都對:只記核對過
                       "stocks": {"2330": {"open": 2000.0, "close": 2000.0, "volume": 5.0}}}}
    calls = []

    def get(url, params=None, **kw):
        calls.append(params["date"])
        return _Resp(_day_with_index(), params["date"])
    assert not oq.trusted(history["2026-12-15"])
    assert oq.repair(history, get, []) == 1
    fixed = history["2026-12-15"]
    assert oq.trusted(fixed) and fixed["taiex_close"] == 38000.0
    assert fixed["stocks"]["2330"]["close"] == 2000.0 and fixed["stocks"]["2330"]["foreign_lot"] == 7.0
    assert fixed["stocks"]["2330"]["day_pct"] == round((2000 / 2050 - 1) * 100, 2)
    assert fixed["label_prices"]["2330"] == {"open": 2000.0, "close": 2000.0}
    assert "9999" not in fixed["stocks"]        # 當天沒有成交價的不留假價格
    assert history["2026-12-16"]["stocks"]["2330"]["volume"] == 5.0
    assert oq.repair(history, get, []) == 0 and calls == ["20261215", "20261216"]


def test_only_the_index_is_corrected_when_stock_prices_are_right(monkeypatch):
    monkeypatch.setattr(oq, "KNOWN_WRONG_SESSIONS", frozenset({"2026-12-15"}))
    stock = {"open": 2000.0, "close": 2000.0, "volume": 5.0}
    history = {"2026-12-15": {"session_date": "2026-12-15", "taiex_close": 37000.0, "stocks": {"2330": dict(stock)}}}
    assert oq.repair(history, lambda *a, **k: _Resp(_day_with_index(), k["params"]["date"]), []) == 1
    assert history["2026-12-15"]["taiex_close"] == 38000.0 and history["2026-12-15"]["stocks"]["2330"] == stock


def test_a_failed_check_is_retried_on_the_next_run(monkeypatch):
    monkeypatch.setattr(oq, "KNOWN_WRONG_SESSIONS", frozenset())
    history = {"2026-12-15": {"session_date": "2026-12-15", "quotes_unverified": True, "stocks": {}}}

    def boom(*a, **k):
        raise OSError
    errors = []
    assert oq.repair(history, boom, errors) == 0 and errors and not oq.trusted(history["2026-12-15"])


def test_known_wrong_days_are_checked_before_new_ones(monkeypatch):
    monkeypatch.setattr(oq, "KNOWN_WRONG_SESSIONS", frozenset({"2026-06-12"}))
    monkeypatch.setattr(oq, "CHECKS_PER_RUN", 1)
    history = {d: {"session_date": d, "stocks": {}} for d in ("2026-06-11", "2026-06-12", "2026-12-21")}
    oq.repair(history, lambda *a, **k: _Resp(_day_with_index(), k["params"]["date"]), [])
    assert [d for d in history if history[d].get("quotes_checked")] == ["2026-06-12"]


def test_the_flags_survive_history_compaction():
    """壓縮白名單漏列會讓「已核對」消失,於是每天重查、或未核對的日子被當成正常。"""
    import inspect

    import morning_report as mr
    source = inspect.getsource(mr.save_model_history_records)
    assert '"quotes_unverified"' in source and '"quotes_checked"' in source
