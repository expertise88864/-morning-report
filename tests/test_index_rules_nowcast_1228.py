"""誰推動指數、限空規則、通膨即時估計(2026-12-28 使用者同意的新來源)。數字取自 12/24、12/28 的實際回應。"""
import datetime as dt
from pathlib import Path

import pytest

import cpi_day
import data_watch
import index_drivers
import market_rules
import nowcast
import session_wording

TPE = dt.timezone(dt.timedelta(hours=8))


class _Reply:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data

    def raise_for_status(self):
        pass


# ---------- 誰推動指數 ----------

def _market(tsmc=(100.0, 5.0), others=(50.0, 0.5), index=10000.0, date="1151224"):
    """台積電 100 股、其他兩檔各 100 股;指數由市值加權算出,回 (rows, listed, close, pct)。"""
    rows = [{"Date": date, "Code": c, "ClosingPrice": str(p), "Change": f"{ch:+.4f}"} for c, (p, ch) in (("2330", tsmc), ("1101", others), ("2317", others))]
    rows += [{"Date": date, "Code": "0050", "ClosingPrice": "89", "Change": "9"}, {"Date": date, "Code": "9999", "ClosingPrice": "--", "Change": ""}]
    listed = {c: {"shares": 100} for c in ("2330", "1101", "2317")}
    now, before = tsmc[0] + 2 * others[0], tsmc[0] - tsmc[1] + 2 * (others[0] - others[1])
    return rows, listed, index, (now / before - 1) * 100


def test_the_split_adds_up():
    out = index_drivers.drivers(*_market(), "2026-12-24")
    assert (out["points"], out["tsmc"], out["rest"]) == (300, 250, 1.01)
    assert index_drivers.text({"drivers": out}) == "加權漲 300 點，台積電一檔就占約 250 點；其他股票合計上漲約 1.0%。"


def test_the_index_rose_while_everything_else_fell():
    """12/14、12/18 的情況:加權收紅,其他股票合起來是跌的。"""
    out = index_drivers.drivers(*_market(others=(50.0, -0.5)), "2026-12-24")
    assert out["points"] == 200 and out["tsmc"] == 250 and "其他股票合計下跌約 1.0%" in index_drivers.text({"drivers": out})
    drag = index_drivers.drivers(*_market(tsmc=(100.0, -1.0), others=(50.0, 1.0)), "2026-12-24")
    assert "台積電反而拖累約 50 點" in index_drivers.text({"drivers": drag})


def test_numbers_that_do_not_reconcile_are_not_written():
    rows, listed, close, pct = _market()
    assert index_drivers.drivers(rows, listed, close, pct + 0.5, "2026-12-24") == {}          # 對不上指數漲跌
    assert index_drivers.drivers(rows, listed, close, pct, "2026-12-23") == {}                 # 昨天的檔案
    assert index_drivers.drivers(rows, listed, close, pct, "2026-12-24", [("2026-12-23", 101.0), ("2026-12-24", 100.0)]) == {}   # 除息日
    assert index_drivers.drivers(rows, listed, close, pct, "2026-12-24", [("2026-12-23", 95.0), ("2026-12-24", 100.0)])
    assert index_drivers.drivers(None, listed, close, pct, "2026-12-24") == {} == index_drivers.drivers(rows, {}, close, pct, "2026-12-24")


@pytest.mark.parametrize("close, change, pct, said", [
    (289.94, -14.07, -3.61, "差距較大"), (290.22, 0.28, -0.5, ""), (290.22, 2.9, -0.5, "方向相反"), (290.22, 0.28, 0.5, "")])
def test_the_otc_index_only_speaks_when_it_differs(close, change, pct, said):
    got = index_drivers.otc(lambda *a, **k: _Reply([{"Date": "20261224", "Close": str(close), "Change": str(change)}]), "2026-12-24", pct)
    line = index_drivers.text({"otc": got, "drivers": {"points": int(pct * 100), "tsmc": 1, "rest": 0.0}}).partition("櫃買")[2]
    assert (said in line) if said else not line


def test_a_dead_source_only_loses_its_sentence():
    def boom(*a, **k):
        raise OSError
    rows, listed, close, pct = _market()
    quotes = {"LAST_TRADING_SESSION": "2026-12-24", "TAIEX_SESSION_PCT": pct, "TAIEX_PRED": {"last_close": close}}
    assert set(index_drivers.load(boom, quotes, rows, listed)) == {"drivers"} and index_drivers.load(boom, {}, None, None) == {}
    assert index_drivers.card({}) == "" == index_drivers.prompt_note({})


# ---------- 限空 ----------

def _limits(day: str, share: float, etf=False):
    fields = ["證券代號", "證券名稱", "暫停融券賣出", "暫停借券賣出", "前一交易日收盤價跌停或跌幅達一定比率本日禁止平盤下融券、借券賣出(註)"]
    data = [[str(1101 + i), "x", "", " ", "*" if i < share * 1000 else " "] for i in range(1000)] + [["0050", "x", "", " ", "*" if etf else " "]]
    return {"stat": "OK", "date": day, "fields": fields, "data": data}


def _get(days: dict):
    return lambda url, **k: _Reply(days.get(url[-8:], {"stat": "很抱歉,沒有符合條件的資料!"}))


def test_a_full_ban_is_told_apart_from_the_day_after_a_crash():
    quotes = {"LAST_TRADING_SESSION": "2026-12-24"}
    assert market_rules.text(market_rules.load(_get({"20261228": _limits("20261228", 1.0)}), quotes, "2026-12-28")) == (
        "市場規則：上市股票目前不能在平盤以下放空（0050 不受限）。")
    for share in (0.055, 0.56):       # 11/6 平常日、11/20 大跌隔天
        assert market_rules.load(_get({"20261228": _limits("20261228", share), "20261224": _limits("20261224", 0.03)}), quotes, "2026-12-28") == {}
    lifted = market_rules.load(_get({"20261228": _limits("20261228", 0.04), "20261224": _limits("20261224", 1.0)}), quotes, "2026-12-28")
    assert market_rules.text(lifted) == "今天起恢復平盤以下可放空：受限的上市股票由 1,000 檔降到 40 檔。"


def test_an_old_or_changed_file_says_nothing():
    quotes = {"LAST_TRADING_SESSION": "2026-12-24"}
    assert market_rules.load(_get({"20261228": _limits("20261224", 1.0)}), quotes, "2026-12-28") == {}
    changed = _limits("20261228", 1.0) | {"fields": ["a", "b", "c", "d", "備註"]}
    assert market_rules.load(_get({"20261228": changed}), quotes, "2026-12-28") == {} == market_rules.load(_get({}), quotes, "2026-12-28")


def test_short_covering_claims_are_dropped_only_during_a_ban():
    text = "外資買超 253 億。融券減少 1,200 張，空方回補力道浮現。外資期貨空單回補 3,000 口。"
    assert market_rules.scrub(text, {"state": "banned"}) == "外資買超 253 億。融券減少 1,200 張。外資期貨空單回補 3,000 口。"
    assert market_rules.scrub(text, {}) == text == market_rules.scrub(text, None)
    assert "不得把融券" in market_rules.prompt_note({"state": "banned"}) and market_rules.prompt_note({}) == ""
    assert "空方回補" not in session_wording.rewrite(text, {"MARKET_RULES": {"state": "banned"}})


@pytest.mark.parametrize("text, kept", [
    ("融券減少不能解讀為空方回補。", "融券減少不能解讀為空方回補。"), ("不能把融券減少，當成空方回補。", "不能把融券減少，當成空方回補。"),
    ("- **融資融券**：融券減少代表空方回補，有利多頭。外資買超。", "- **融資融券**：外資買超。"),
    ("大盤跌破季線時他順勢放空，第一次落底先回補空單但不翻多。", "大盤跌破季線時他順勢放空，第一次落底先回補空單但不翻多。"),
    ("甲。\n- **融券減少代表空方回補**。\n乙。", "甲。\n乙。"), ("甲。\n- **融券減少代表空方回補**\n乙。", "甲。\n乙。"),
    ("- **融券減少代表空方回補**：外資買超 3 億。", "- 外資買超 3 億。"), ("- **融券減少不是空方回補**：受規則限制。", "- **融券減少不是空方回補**：受規則限制。"),
    ("甲。\n- **融券減少代表空方回補**，有利多頭。\n乙。", "甲。\n乙。"), ("- **融券減少代表空方回補**：後市偏多。外資買超 3 億。", "- 外資買超 3 億。"),
    ("- **融券減少代表空方回補：**外資買超 3 億。", "- 外資買超 3 億。"), ("重點｜融券減少｜空方回補", "重點｜融券減少｜空方回補"),
    ("- **融券減少代表空方回補**：後市偏多 [N3]。\n乙。", "乙。"), ("- **融券減少代表空方回補**：0050 有利。\n乙。", "乙。"), ("- **融券減少代表空方回補**：反彈看 5%。\n乙。", "乙。"),
    ("- **融券減少代表空方回補**：加權昨日反彈 2%。", "- 加權昨日反彈 2%。"), ("- **融券減少代表空方回補**：費半 12/24 止跌，收漲 1.5%。", "- 費半 12/24 止跌，收漲 1.5%。"),
    ("- **融券減少代表空方回補**：昨日反彈後可望再漲 3%。\n乙。", "乙。"), ("- **融券減少代表空方回補**：加權反彈 2%。\n乙。", "乙。"),
    ("- **融券減少代表空方回補**：週一可能反彈 2%。\n乙。", "乙。"), ("- **融券減少代表空方回補**：昨日之後或有 3% 漲幅。\n乙。", "乙。"), ("- **融券減少代表空方回補**：週一反彈 2%。\n乙。", "乙。"),
    ("甲。\n- **融券減少**代表空方回補，後市偏多。\n乙。", "甲。\n乙。"), ("- 外資買超 3 億，**融券減少**代表空方回補。", "- 外資買超 3 億。"),
    ("融券減少不是看空，而是空方回補。", "融券減少不是看空。"), ("甲。\n- 融券減少代表空方回補。\n乙。", "甲。\n乙。")])
def test_only_the_unsupported_reading_is_removed(text, kept):
    """外審 PR #138:說「不能這樣解讀」的句子、行首標題與同一句前面的事實都要留著。"""
    assert market_rules.scrub(text, {"state": "banned"}) == kept


_CLAIM = "- **融券減少代表空方回補**："


@pytest.mark.parametrize("fact", [
    "據證交所資料，外資昨日買超 3 億。", "金管會統計，12/24 融資減少 5 億。", "聯準會決議後，費半上週五收漲 1.5%。", "記憶體原料類股昨日漲 2%。", "能源股昨日跌 1.2%。",
    "昨日供應鏈成交 300 億。", "加權昨日走強 2%。", "昨日加權收 38,040 點。", "投信前一日賣超 1,200 張。", "昨日股東會後股價漲 3%。", "成交額昨日將近 5,000 億。",
    "昨日，台積電上漲 2%。", "12/24，融資減少 5 億。", "上週五，加權成交 5,000 億。"])
def test_records_after_an_unsupported_heading_stay(fact):
    assert market_rules.scrub(_CLAIM + fact, {"state": "banned"}) == "- " + fact


@pytest.mark.parametrize("guess", [
    "週一可能反彈 2%。", "昨日之後可望再漲 3%。", "反彈看 5%。", "加權反彈 2%。", "昨日若守住，上看 39,000 點。", "外資買超有利大盤漲 2%。", "0050 有利。", "後市偏多 [N3]。", "仍有上漲空間 5%。", "昨日空方認輸，收漲 2%。", "昨日，可望再漲 2%。", "昨日，再攻 5% 不難。", "昨日，多頭目標 5%。"])
def test_views_after_an_unsupported_heading_go(guess):
    assert market_rules.scrub(_CLAIM + guess + "\n乙。", {"state": "banned"}) == "乙。"


@pytest.mark.parametrize("tail", [
    "仍有上漲空間", "後市偏多", "有機會再上攻", "可望續強", "漲勢還沒結束", "再攻 5% 不難", "多頭格局不變", "市場估計再漲 2%", "仍有上漲空間，外資昨日買超 3 億"])
def test_a_record_does_not_carry_the_view_behind_it(tail):
    """外審 PR #139 第八輪:前半句是紀錄時,後半句的看法不可跟著留下。逐個分句判斷,不靠列舉字眼。"""
    assert market_rules.scrub(_CLAIM + "昨日收漲 2%，" + tail + "。", {"state": "banned"}) == "- 昨日收漲 2%。"


# ---------- 通膨即時估計 ----------

def _file(gap=0.0, as_of="2027-01-12 00:00", waiting="2026-12", unreleased=()):
    months = []
    for i in range(48):
        year, month = 2023 + i // 12, i % 12 + 1
        name = f"{year}-{month}"
        real = "" if f"{year}-{month:02d}" >= waiting or f"{year}-{month:02d}" in unreleased else f"{0.21 + (gap if i % 4 == 0 else 0):.4f}"
        dataset = []
        for key in ("CPI", "Core CPI", "PCE", "Core PCE"):
            dataset += [{"seriesname": f"{key} Inflation", "data": [{"value": "0.30"}, {"value": "0.24" if not real else "0.21"}, {"value": ""}]},
                        {"seriesname": f"Actual {key} Inflation", "data": [{"value": ""}, {"value": real}]}]
        months.append({"chart": {"_comment": as_of, "subcaption": name}, "dataset": dataset})
    return months


CPI_DAY = dt.datetime(2027, 1, 13, 21, 30, tzinfo=TPE)


def test_before_the_release_it_says_what_counts_as_a_surprise():
    text = nowcast.before(nowcast.parse(_file(0.2)), "Core CPI m/m", CPI_DAY, dt.date(2027, 1, 13))
    assert "12 月的核心 CPI 月增 0.24%" in text and "過去 36 次，公布值和估計相同 27 次、差 0.1 個百分點 0 次、差 0.2 以上 9 次；差到 0.3 才算少見" in text      # 0.2 有四分之一,公布後也說還在平常範圍
    assert "約一半開高" in text and "測不到固定反應" in nowcast.before(nowcast.parse(_file()), "Core PCE Price Index m/m", CPI_DAY, dt.date(2027, 1, 13))


def test_a_stale_or_wrong_month_estimate_is_not_used():
    day = dt.date(2027, 1, 13)
    assert nowcast.before(nowcast.parse(_file(as_of="2027-01-01 00:00")), "Core CPI m/m", CPI_DAY, day) == ""
    assert nowcast.before(nowcast.parse(_file(unreleased=("2026-11",))), "Core PCE Price Index m/m", CPI_DAY, day) == ""     # 這次公布的是 11 月
    assert nowcast.before(nowcast.parse(_file()), "Unemployment Rate", CPI_DAY, day) == ""


def test_after_the_release_it_says_whether_the_gap_was_unusual():
    when = dt.datetime(2026, 12, 11, 21, 30, tzinfo=TPE)
    assert "幾乎相同" in nowcast.after(nowcast.parse(_file()), "Core CPI m/m", when)
    rows = nowcast.parse(_file())
    rows = [{**r, "actual": 0.42} if r["month"] == "2026-11" else r for r in rows]
    text = nowcast.after(rows, "Core CPI m/m", when)
    assert "高了 0.2 個百分點；過去 36 次有 1 次差這麼多或更多，算少見" in text


def test_the_big_file_is_only_read_around_a_release():
    calls = []

    def get(url, **k):
        calls.append(url)
        return _Reply(_file())
    now = dt.datetime(2027, 1, 13, 6, tzinfo=TPE)
    assert nowcast.load(get, {}, now, [{"c": "Unemployment Rate", "at": CPI_DAY.isoformat()}]) == {} and not calls
    out = nowcast.load(get, {}, now, [{"c": "CPI m/m", "at": CPI_DAY.isoformat()}, {"c": "Core CPI m/m", "at": CPI_DAY.isoformat()}])
    assert "核心 CPI" in out["before"] and out["after"] == "" and len(calls) == 1

    def boom(*a, **k):
        raise OSError
    assert nowcast.load(boom, {}, now, [{"c": "CPI m/m", "at": CPI_DAY.isoformat()}]) == {}


def test_the_scenario_table_no_longer_promises_a_direction_we_cannot_measure():
    def table(title):
        event = {"date": "2027-01-13", "time": "21:30", "title": f"[USD] {title}", "note": "預期 0.2%、前值 0.2%"}
        return data_watch.scenarios({"EVENT_CALENDAR": [event]}, dt.datetime(2027, 1, 13, 6, tzinfo=TPE))
    assert "測不到固定反應" in table("Core PCE Price Index m/m")
    assert all("先看費半往哪邊走" in table(t) and "模型估計" not in table(t) for t in ("Core CPI m/m", "CPI m/m", "CPI y/y"))      # 統計比的是模型估計,這張表比的是行事曆預期
    assert "先看費半往哪邊走" in table("PPI m/m") and all("降息" not in table(t) for t in ("Core CPI m/m", "PPI m/m", "Unemployment Rate"))


def test_the_comparison_follows_the_result_it_belongs_to():
    row = {"text": "核心 PCE 月增率（12/23 公布）：0.2%。", "found": True, "c": "Core PCE Price Index m/m"}
    assert "幾乎相同" in data_watch.render([row], "公布前…幾乎相同。") and data_watch.render([], "公布前…幾乎相同。") == ""
    assert "幾乎相同" in data_watch.prompt_block({"DATA_RESULTS": [row], "NOWCAST": {"after": "公布前…幾乎相同。"}})
    assert "NOWCAST" in Path(cpi_day.__file__).read_text(encoding="utf-8")
