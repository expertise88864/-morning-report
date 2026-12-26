"""期交所官網擋程式時,夜盤台指期改用鉅亨報價與 FinMind(2026-12-26 使用者同意找其他來源)。"""
import datetime as dt

import pytest

import morning_report as mr
import taifex_night as tn

SPOTS = {"1151223": 37271.13, "1151224": 38040.02}
SAT = dt.date(2026, 12, 26)
#: 2026-12-26 實際回覆:最後成交 12/25 04:59:53
QUOTE = {"0": "TWF:TXF:FUTURES", "6": 37988.0, "11": -299.0, "21": 38287.0, "56": -0.78, "200007": 1798145993}


class _R:
    status_code = 200

    def __init__(self, payload, text=""):
        self.payload, self.text = payload, text

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def _day(date, session, close, pct, settle=0.0, month="202701", volume=100):
    return {"date": date, "futures_id": "TX", "contract_date": month, "close": close, "spread_per": pct,
            "volume": volume, "settlement_price": settle, "trading_session": session}


DAY = [_day("2026-12-23", "position", 37391.0, -3.94, 37364.0), _day("2026-12-24", "after_market", 38162.0, 2.14),
       _day("2026-12-24", "position", 38306.0, 2.52, 38287.0), _day("2026-12-24", "position", 38450.0, 2.5, 38434.0, "202702")]
NIGHT = [_day("2026-12-28", "after_market", 38150.0, -0.6, month="202702", volume=9), _day("2026-12-28", "after_market", 37988.0, -0.78, volume=20000),
         _day("2026-12-28", "after_market", 60.0, 5.0, month="202701/202702", volume=99999)]


def _get(quote=QUOTE, daily=DAY):
    def get(url, **_):
        body = daily if "finmind" in url else quote
        if isinstance(body, Exception):
            raise body
        return _R({"data": body if isinstance(body, list) else [body]})
    return get


def test_the_closing_quote_of_the_latest_night_is_used():
    out = tn.fetch(_get(), SPOTS, SAT)
    assert (out["night_close"], out["night_pct"], out["source"], out["date"]) == (37988.0, -0.78, "cnyes", "2026/12/25")
    # FinMind 掛掉只是少一次核對;證交所掛掉則由 FinMind 認交易日
    assert tn.fetch(_get(daily=OSError("x")), SPOTS, SAT)["night_pct"] == -0.78
    assert tn.fetch(_get(), {}, SAT)["night_pct"] == -0.78


@pytest.mark.parametrize("change", [
    {"200007": 1798145993 - 86400},           # 前一夜的收盤
    {"200007": 1798145993 - 4 * 3600},        # 盤中(凌晨一點)就停住的報價
    {"200007": 1798145993 + 5 * 3600},        # 已是日盤
    {"21": 38434.0, "11": -446.0, "6": 37988.0 - 1000},   # 三個數字互相矛盾
    {"21": 37000.0, "11": 988.0},             # 基準不是前一日結算價
    {"21": 30000.0, "11": 7988.0},            # 超過漲跌幅上限
    {"6": None}, {"200007": None}, {"6": "壞值"},
])
def test_a_wrong_quote_is_not_used_and_the_daily_file_takes_over(change):
    bad = {**QUOTE, **change}
    assert tn.fetch(_get(bad), SPOTS, SAT) == {}
    out = tn.fetch(_get(bad, DAY + NIGHT), SPOTS, SAT)
    assert (out["night_close"], out["night_pct"], out["source"], out["date"]) == (37988.0, -0.78, "finmind", "2026/12/28")


def test_an_older_night_is_never_presented_as_the_latest():
    assert tn.fetch(_get(OSError("x")), SPOTS, SAT) == {}            # FinMind 只到 12/24 盤後 = 前一夜
    monday = {**SPOTS, "1151228": 38100.0}                          # 12/28 收盤後,週四那一夜不算最新
    assert tn.fetch(_get(QUOTE, DAY + NIGHT), monday, dt.date(2026, 12, 29)) == {}
    # 週二早上證交所查不到、FinMind 還沒有週一的日盤:不可拿週四那一夜頂替(外審 PR #117)
    tuesday = {**QUOTE, "200007": QUOTE["200007"] + 4 * 86400}
    assert tn.fetch(_get(tuesday, DAY + NIGHT), {}, dt.date(2026, 12, 29)) == {}


def test_rows_without_a_date_are_ignored():
    undated = [_day(None, "position", 39000.0, 1.0, 39000.0), _day(None, "after_market", 39000.0, 1.0)]
    assert tn.fetch(_get(QUOTE, DAY + undated), SPOTS, SAT)["night_pct"] == -0.78
    assert tn.fetch(_get(OSError("x"), DAY + undated), SPOTS, SAT) == {}


def test_a_limit_up_night_is_kept():
    up = {**QUOTE, "6": 42108.0, "11": 3828.0, "21": 38280.0}
    assert tn.fetch(_get(up, OSError("x")), SPOTS, SAT)["night_pct"] == 10.0


@pytest.mark.parametrize("body", [[], [None], OSError("x"), {"date": None}])
def test_nothing_usable_returns_empty(body):
    assert tn.fetch(_get(body, body), {}, SAT) == {} and tn.fetch(_get(body, body), SPOTS, SAT) == {}


def test_a_blocked_site_falls_back_and_feeds_the_forecast(monkeypatch):
    blocked = _R({}, "Just a moment...")
    blocked.status_code = 403
    monkeypatch.setattr(mr.requests, "post", lambda *a, **k: blocked)
    monkeypatch.setattr(mr, "_http_get", _get())
    monkeypatch.setattr(mr, "_fmtqik_taiex_by_roc_date", lambda: SPOTS)
    assert mr.fetch_taifex_night_session()["night_pct"] == -0.78
