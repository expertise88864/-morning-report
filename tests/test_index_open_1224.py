"""加權預測改和 09:01 的指數對答案(使用者 2026-12-24)。"""
import pytest

import forecast_review as fr
import index_open as io_
import morning_report as mr


@pytest.fixture(autouse=True)
def _fresh_run(monkeypatch):
    monkeypatch.setattr(io_, "_FOUND", {})


class _Resp:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self._body


def _body(day, value="38,493.54", clock="09:01:00"):
    return {"stat": "OK", "date": day, "fields": ["時間", "發行量加權股價指數", "未含金融保險股指數"],
            "data": [["09:00:00", "38,667.49", "1"], [clock, value, "2"]]}


def test_fetch_reads_the_0901_row_of_the_right_day():
    seen = []

    def get(url, **kw):
        seen.append(kw["params"]["date"])
        return _Resp(_body("20261223"))
    assert io_.fetch(get, "2026-12-23") == 38493.54 and seen == ["20261223"]
    assert io_.fetch(get, "2026-12-22") is None                                       # 回了別天的資料
    assert io_.fetch(lambda *a, **k: _Resp(_body("20261223", clock="09:05:00")), "2026-12-23") is None
    assert io_.fetch(lambda *a, **k: _Resp([]), "2026-12-23") is None                  # 證交所偶爾回 list
    assert io_.fetch(lambda *a, **k: _Resp({"stat": "很抱歉，沒有符合條件的資料!"}), "2026-12-23") is None


def test_backfill_newest_first_limited_and_never_today():
    history = [{"target_session_date": f"2026-12-{d:02d}", "actual_open_taiex": 38600.0} for d in (14, 15, 16, 17, 18, 24)]
    history.append({"target_session_date": "2026-12-21"})                              # 沒開盤紀錄(休市)不查
    asked = []

    def get(url, params, **kw):
        asked.append(params["date"])
        return _Resp(_body(params["date"]))
    assert io_.backfill(history, get, "2026-12-24") == 3
    assert asked == ["20261218", "20261217", "20261216"]
    assert io_.FIELD not in history[5] and io_.FIELD not in history[0]
    assert io_.backfill(history, get, "2026-12-24") == 2                               # 下一次補完剩下的


def test_backfill_stops_on_failure_and_rejects_absurd_values():
    history = [{"target_session_date": d, "actual_open_taiex": 38600.0} for d in ("2026-12-22", "2026-12-23")]
    calls = []

    def broken(*a, **k):
        calls.append(1)
        raise OSError("blocked")
    assert io_.backfill(history, broken, "2026-12-24") == 0 and len(calls) == 1
    assert io_.backfill(history, lambda u, params, **k: _Resp(_body(params["date"], "3,849.35")), "2026-12-24") == 0
    assert all(io_.FIELD not in r for r in history)


def test_actual_prefers_0901_and_falls_back():
    assert io_.actual({io_.FIELD: 38493.54, "actual_open_taiex": 38658.49}) == 38493.54
    assert io_.actual({"actual_open_taiex": 38658.49}) == 38658.49
    assert io_.actual({}) is None and io_.actual(None) is None and io_.actual({io_.FIELD: True}) is None


def _history(n=25):
    return [{"target_session_date": f"2026-11-{d:02d}", "date": f"2026-11-{d:02d}", "pred_taiex": 101.0,
             "actual_open_taiex": 100.0, io_.FIELD: 101.0, "actual_taiex_prev_close": 100.0} for d in range(1, n + 1)]


def test_every_scoreboard_uses_the_same_actual():
    history = _history()
    row = fr.review(history, "2026-12-24")["加權指數"]
    assert row["mae"] == pytest.approx(0) and row["naive"] == pytest.approx(100 / 101 * -1 + 1, abs=1) and row["hit"] == 100
    assert mr._compute_weekly_review_stats(history)["taiex"]["mae_pct"] == 0
    assert mr._forecast_residuals(history, "taiex_open_up") == [0.0] * 25
    assert "+0.00%" in mr._render_weekly_recap_html(history)
    assert "09:01" in fr.render(history, [("加權指數", 100.0, 101.0, "")], "2026-12-24")


def test_backfill_is_wired_into_the_state_refresh():
    import inspect
    assert "_index_open.backfill(history, _http_get, today)" in inspect.getsource(mr.backfill_actual_opens)
