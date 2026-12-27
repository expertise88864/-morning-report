# -*- coding: utf-8 -*-
"""第五階段:2330/0050 新公式並行測試、和夜盤比較、法人金額與利率兩句話(2026-12-27 使用者核可)。"""
import datetime as dt

import pytest

import forecast_review as fr
import forecast_shadow as fs
import market_facts as mf
import market_table
import morning_report as mr

TODAY = dt.date(2026, 12, 27)


def test_the_new_formula_uses_night_futures_and_adr():
    out = fs.predict({"2330": 2000.0, "0050": 90.0, "TAIEX": 38000.0}, 1.0, (2.0, 0.0))
    assert (out["shadow_2330"], out["shadow_0050"], out["shadow_TAIEX"]) == (2028.6, 90.91, 38383.8)


@pytest.mark.parametrize("args, keys", [
    ((2000.0, 90.0, None, (2.0, 0.0)), set()), ((2000.0, 90.0, 1.0, None), set()), ((None, 90.0, 1.0, (2.0, 0.0)), {"shadow_0050"}),
    ((2000.0, 90.0, 1.0, (2.0, 0.0), {"2330": 5.0}), {"shadow_0050"}), ((2000.0, 90.0, 0.0, (0.0, 0.0), {}), {"shadow_2330", "shadow_0050"}),
])
def test_missing_inputs_or_ex_dividend_days_are_left_out(args, keys):
    out = fs.predict({"2330": args[0], "0050": args[1]}, *args[2:])
    assert set(out) - {"shadow_version", "shadow_adr"} == keys


def _history(n, new=2010.0, now=2040.0):
    days = [(dt.date(2027, 1, 4) + dt.timedelta(days=i)).isoformat() for i in range(n)]
    return [{"target_session_date": d, "shadow_version": 2, "shadow_2330": new, "weighted_final_2330": now, "actual_open_2330": 2000.0, "prev_close_2330": 2000.0,
             "shadow_0050": 90.1, "pred_0050": 90.9, "actual_open_0050": 90.0, "last_0050": 90.0} for d in days]


def test_progress_is_reported_from_the_fifth_day_and_judged_on_the_twentieth():
    assert fs.sentence(_history(4), "2027-12-31") == "" and fs.sentence([], "2027-12-31") == ""
    text = fs.sentence(_history(5), "2027-12-31")
    assert "第 5 個交易日" in text and "台積電平均誤差 0.50%，現行 2.00%" in text and "滿 20 天再決定" in text
    assert "已滿 20 天，新公式較準的有台積電、0050" in fs.sentence(_history(20), "2027-12-31")
    assert fs.progress([{**r, "shadow_version": 1} for r in _history(20)], "2027-12-31") == {}, "舊係數的紀錄不混算"
    assert "較準的有0050。" in fs.sentence(_history(20, new=2050.0), "2027-12-31")
    assert fs.progress(_history(5), "2027-01-06")["2330"]["n"] == 2, "今天與之後的交易日還沒有結果"


def test_the_shadow_never_reaches_the_forecast_shown_to_readers():
    page = mr.render_html({"HISTORY": _history(6)}, {"error": "x"}, {"mid": 2040.0, "last_2330": 2000.0},
                          "## 十二、一句話總結\n晶片禁令還沒落地", "2027-12-31", "每日報")
    assert "2,040" in page
    assert "2,010" not in page and "並行測試第 6 個交易日" in page


def _night(n, start="2026-07-01"):
    first = dt.date.fromisoformat(start)
    return [{"target_session_date": (first + dt.timedelta(days=i)).isoformat(), "pred_taiex": 20200.0, "actual_0901_taiex": 20000.0,
             "actual_taiex_prev_close": 20000.0, "night_txf_pct": 0.5} for i in range(n)]


def test_the_track_record_is_compared_with_night_futures():
    stats = fr.against_night(_night(25), "2026-12-01")
    assert stats["n"] == 25 and round(stats["mae"], 2) == 1.0 and round(stats["night"], 2) == 0.5
    assert "本報平均差 1.00%，直接看夜盤台指期差 0.50%" in fr.render(_night(25), [("加權指數", 20000.0, 20100.0, "")], "2026-12-01")
    assert fr.against_night(_night(19), "2026-12-01") == {}
    assert fr.against_night(_night(25, "2026-05-20"), "2026-12-01") == {}, "6/24 以前的夜盤紀錄有錯"


def test_the_2330_span_is_named_for_what_it_is():
    page = fr.render([], [("台積電", 2120.0, 2120.0, ""), ("加權指數", 38040.0, 38015.0, "")], "2026-12-28",
                     ranges={"台積電": (2062.0, 2128.0), "加權指數": (37264.0, 38765.0)})
    assert "四種算法 2,062–2,128" in page and "區間 37,264–38,765" in page


# ---- 法人金額與利率 ----
class _Reply:
    def __init__(self, body=None, text=""):
        self.body, self.text = body, text

    def json(self):
        return self.body


def _bfi(total="22,379,070,604", date="20261224", foreign_dealer="0"):
    return {"stat": "OK", "date": date, "data": [
        ["自營商(自行買賣)", "0", "0", "1,450,511,336"], ["自營商(避險)", "0", "0", "618,372,445"], ["投信", "0", "0", "-4,989,672,547"],
        ["外資及陸資(不含外資自營商)", "0", "0", "25,299,859,370"], ["外資自營商", "0", "0", foreign_dealer], ["合計", "0", "0", total]]}


CSV = "observation_date,DGS2,DGS10,DFII10\n" + "\n".join(
    f"2026-12-{d},{a},{b},{c}" for d, a, b, c in (("15", 4.67, 4.84, 2.77), ("16", 4.71, 4.90, 2.81), ("17", 4.81, 4.99, 2.86),
                                                 ("18", 4.81, 4.98, 2.84), ("21", 4.86, 5.02, 2.87), ("22", 4.85, 5.02, 2.86), ("23", "", 5.03, "")))


def _get(bfi=None, rates=CSV):
    return lambda url, **_: _Reply(bfi if bfi is not None else _bfi()) if "twse" in url else _Reply(text=rates)


def test_both_sentences_come_from_official_numbers():
    first, second = mf.sentences(mf.fetch(_get(), "2026-12-24", TODAY))
    assert first == "12/24 全市場法人：外資買超 253 億元、投信賣超 50 億元、自營商買超 21 億元。"
    assert second.startswith("12/22 美債 2 年期 4.85%，近 5 個交易日升 18bp；10 年期比 2 年期高 17bp。") and "2.86%，近 5 個交易日升 9bp" in second


@pytest.mark.parametrize("get, session, count", [
    (_get(_bfi(date="20261223")), "2026-12-24", 1), (_get(_bfi(total="99,000,000,000")), "2026-12-24", 1), (_get({"stat": "很抱歉"}), "2026-12-24", 1),
    (_get(), "", 1), (_get(rates="<html>busy</html>"), "2026-12-24", 1), (_get(rates=CSV.replace("2026-12-", "2026-11-")), "2026-12-24", 1),
])
def test_anything_doubtful_is_left_out(get, session, count):
    assert len(mf.sentences(mf.fetch(get, session, TODAY))) == count


def test_a_failing_site_costs_one_sentence_not_the_letter():
    def broken(url, **_):
        raise OSError("timeout")
    assert mf.fetch(broken, "2026-12-24", TODAY) == {} and mf.sentences(None) == [] and mf.prompt_note({}) == ""


def test_reader_and_model_see_the_same_sentences():
    quotes = {"MARKET_FACTS": mf.fetch(_get(), "2026-12-24", TODAY), "MACRO": {"VIX": {"close": 14.8, "prev_close": 15.0}}}
    page = market_table.render(quotes, reading="先看利率。", facts=mf.sentences(quotes["MARKET_FACTS"]))
    assert page.index("先看利率") < page.index("外資買超 253 億元") < page.index("<table") and "外資買超 253 億元" in mf.prompt_note(quotes)


def test_foreign_dealers_are_already_counted_as_dealers():
    """證交所附註:外資自營商已計入自營商,不納入合計;那一列不是 0 時,合計仍等於另外四列。"""
    first = mf.sentences(mf.fetch(_get(_bfi(foreign_dealer="800,000,000")), "2026-12-24", TODAY))[0]
    assert first == "12/24 全市場法人：外資買超 253 億元、投信賣超 50 億元、自營商買超 21 億元。"


@pytest.mark.parametrize("said, missing", [
    ("外資單日買超 253 億元，投信賣超 50 億元。", False), ("美債 2 年期殖利率 4.85%，近 5 日升 18bp，比 10 年期低 17bp。", False),
    ("外資單日賣超 253 億元。", True), ("外資單日買超 420 億元。", True), ("美債 2 年期殖利率近 5 日升 45bp。", True),
])
def test_official_numbers_given_to_the_model_are_not_flagged(said, missing):
    """照提示詞引用官方數字,不可被寄出前的核對標成未核實;寫錯的照樣要抓(外審 PR #125)。"""
    import legacy_evidence as lev
    lev.reset()
    tag = lev.tag({"title": "台股收盤上漲", "summary": "電子股領漲。", "link": "https://news.example/1"}).strip()
    quotes = {"MARKET_FACTS": mf.fetch(_get(), "2026-12-24", TODAY)}
    block = f"**台股資金**：{said}[中央社]{tag}"
    assert bool(lev.checker(quotes)(block)) is missing
    assert (lev.MARK in lev.audit("## 八、科技板塊脈動\n" + block + "\n", quotes)) is missing
