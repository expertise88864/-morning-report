"""外資台指期淨空的方向、等量對作與沒有證據的台股說法(2026-12-28 第三輪研究)。"""
import datetime as dt
import inspect

import figure_guard
import futures_desk as fd
import market_facts as mf
import morning_report as mr
import tw_holidays

DEC16 = {"date": "20261215", "foreign_oi_net": -93429, "foreign_oi_prev": -91932, "invest_oi_net": 90000}
DEC23 = {"date": "2026/12/22", "foreign_oi_net": -105166, "foreign_oi_prev": -107488, "invest_oi_net": 100000}


def test_direction_and_the_fund_side_are_written_by_the_program():
    oi = {"date": "2026/12/24", "foreign_oi_net": -99484, "foreign_oi_prev": -98603, "invest_oi_net": 98617, "dealer_oi_net": -2671}
    assert fd.line(oi) == "外資台指期淨空 99,484 口（12/24），比前一個交易日增加 881 口；投信淨多 98,617 口，兩者合計淨空 867 口。"
    assert "自營商淨空 2,671 口" in fd.prompt_block(oi)
    assert "減少 2,322 口" in fd.line(DEC23)
    assert "前一個交易日是淨多 500 口" in fd.line({"foreign_oi_net": -200, "foreign_oi_prev": 500})
    assert fd.line({}) == "" and "失敗" in fd.prompt_block(None)


def test_previous_position_is_from_another_session():
    """12/25 休市:12/26、12/28 早上拿到的仍是 12/24 的部位,不可和同一天的紀錄相比。"""
    history = [{"taifex_foreign_oi": -98603, "taifex_chip_source_date": "20261223"},
               {"taifex_foreign_oi": -99484, "taifex_chip_source_date": "20261224"}, {"taifex_foreign_oi": None}, "壞資料"]
    assert fd.previous({"date": "2026/12/24"}, history) == -98603
    assert fd.previous({"date": "2026/12/28"}, history) == -99484
    assert fd.previous({}, []) is None


def test_reversed_wording_from_two_real_mails_is_corrected():
    sent = "但外資台指期淨空擴至 105,166 口，追蹤池現貨卻合計買超 23.8 萬張。"
    fixed, log = fd.correct(sent, DEC23)
    assert "淨空減至 105,166 口" in fixed and "23.8 萬張" in fixed and log
    # 這句把兩個交易日前的口數當成昨日,只換動詞會自相矛盾 → 整句換掉,前後不動
    sent = "前文。\n- 降溫：昨日外資台指期淨空 -96,653 口；今日收斂至 -93,429 口，空單減少 1,497 口，判斷被削弱。後文。"
    fixed, _ = fd.correct(sent, DEC16)
    assert "96,653" not in fixed and "增加 1,497 口" in fixed and fixed.startswith("前文。\n- 外資台指期") and fixed.endswith("。後文。")


def test_correct_conditional_and_unrelated_wording_is_left_alone():
    for text in ("外資台指期淨空減至 105,166 口。", "若外資淨空擴大到 105,166 口就要留意。", "外資淨空收斂到 9 萬口以內才算。",
                 "投信持股增加 2,322 口。", "外資台指期淨空 105,166 口。", "未平倉量增至 200,000 口。"):
        assert fd.correct(text, DEC23)[0] == text
    text = "外資台指期淨空擴至 105,166 口。"
    assert fd.correct(text, {**DEC23, "foreign_oi_prev": None})[0] == text
    assert fd.correct(text, {**DEC23, "foreign_oi_prev": -105000})[0] == text
    assert "減至 105,166 口" in figure_guard.safe(text, {"TAIFEX_OI": DEC23})


def _row(name, foreign, fund, close):
    return {"code": name, "name": name, "foreign_lot": foreign, "invest_lot": fund, "close": close}


SWAP = [_row("中信金", 120089, -138133, 70.0), _row("華南金", 127256, -121672, 40.0), _row("兆豐金", 89044, -92017, 50.0),
        _row("南亞", 20219, -23699, 80.0), _row("台塑化", -24194, 24447, 60.0), _row("緯穎", -300, 310, 4000.0)]
FLOWS = {"date": "2026-12-24", "外資": 253.0, "投信": -50.0, "自營商": 21.0}


def test_equal_and_opposite_trades_are_taken_out_of_the_foreign_total():
    pair = mf.offsets([*SWAP, _row("台積電", 5000, 200, 2120.0)])
    assert pair["n"] == 6 and pair["names"][0] == "中信金"
    said = mf.sentences({"flows": FLOWS, "offsets": pair})[0]
    assert "其中 6 檔是外資和投信幾乎等量對作（中信金" in said and f"外資約{'買' if 253 > pair['外資'] else '賣'}超 {abs(253 - pair['外資']):,.0f} 億元" in said
    assert "扣掉後" in mf.backing("扣掉對作,外資買超沒那麼多", {"flows": FLOWS, "offsets": pair})
    note = mf.prompt_note({"MARKET_FACTS": {"flows": FLOWS, "offsets": pair}})
    assert "投信反向等量" in note
    assert mf.mark(SWAP[0]) and not mf.mark(_row("台積電", 5000, 200, 2120.0)) and not mf.mark({"foreign_lot": None})


def test_ordinary_days_say_nothing_extra():
    assert mf.offsets(SWAP[:5]) == {} == mf.offsets(None) == mf.offsets([])
    assert "對作" not in mf.sentences({"flows": FLOWS, "offsets": {}})[0]
    assert "投信反向等量" not in mf.prompt_note({"MARKET_FACTS": {"flows": FLOWS}})


def test_settlement_day_moves_past_a_holiday(monkeypatch):
    """2027/9/15(三)是中秋節。"""
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset({"2027-09-15"}))
    rows = [e for e in mr._rule_based_events(dt.date(2027, 9, 13)) if "結算" in e["title"]]
    assert [e["date"] for e in rows] == [dt.date(2027, 9, 16)] and "急殺" not in rows[0]["note"]
    assert tw_holidays.on_or_after(dt.date(2027, 9, 14)) == dt.date(2027, 9, 14)


def test_untested_taiwan_rules_are_gone_from_the_prompt():
    source = inspect.getsource(mr._build_prompt)
    for text in ("強多 /", "軋空反向指標", "反向偏多訊號", "過熱反向指標"):
        assert text not in source
    assert "_futures.RULE" in source and "_futures.prompt_block(" in source
