"""第二階段「有記憶的晨報」(2026-12-27 使用者同意):判斷隔天對答案、更正、標題寫論點、數據情境與結果。"""
import datetime as dt
import math
import re

import pytest

import brief_blocks as bb
import call_ledger as cl
import data_watch as dw
import morning_report as mr

TPE = mr.TPE


def _history(last_day: str, last: float, swing: float = 0.012, days: int = 300) -> list:
    """每天約 ±1.2% 的收盤,最後一天剛好是 `last`。"""
    end, out = dt.date.fromisoformat(last_day), []
    while len(out) < days:
        if end.weekday() < 5:
            out.append(end.isoformat())
        end -= dt.timedelta(days=1)
    walk = [math.sin(i * 1.7) + math.sin(i * 0.31) * 2 for i in range(days)]
    return [(d, round(last * (1 + swing * (w - walk[-1])), 2)) for d, w in zip(reversed(out), walk)]


def _quotes(rows: list, calls: list | None = None, said_on: str = "2026-12-24", **last) -> dict:
    return {"MARKET_HISTORY": {"2330": rows, "TAIEX": _history("2026-12-23", 37272.0)},
            "HISTORY": [{"date": said_on, "calls": calls or [], **last}]}


CALL = {"on": "2026-12-24", "t": "2330 開高後震盪", "m": "2330", "op": "above", "lv": 2076.0, "due": "2026-12-30", "px": 2070.0}


def test_the_december_24_call_is_reported_as_wrong_near_the_top():
    """12/24 說站上 2,076 元就算看錯,當天收 2,120 元;12/25 的信一個字都沒提。"""
    quotes = _quotes(_history("2026-12-23", 2070.0) + [("2026-12-24", 2120.0)], [CALL])
    quotes["CALL_REVIEW"] = cl.review(quotes, "2026-12-25")
    page = mr.render_html({**quotes, "STANCE_PY": {"total": 3, "label": "中性"}}, {"error": "x"}, {"mid": 2130.0, "last_2330": 2120.0},
                          "## 十一、我的明確立場\n> **立場：中性**\n導言一句。\n- 判斷｜區間整理｜外資賣超。｜目前沒有相反的訊號｜台積電（2330）收盤跌破 2,060 元（12/31 收盤前）\n"
                          "- 檢討｜1｜美中休兵延長，外資當天回補 [中央社](https://x.example/a)\n\n## 十二、一句話總結\n休兵買到時間，晶片禁令還沒落地",
                          "2026-12-25", "每日報")
    text = re.sub(r"<[^>]+>", "", page)
    assert "12/24（四）說「2330 開高後震盪」。12/24（四）收 2,120 元，站上 2,076 元，看錯了。" in text
    assert "原因　美中休兵延長，外資當天回補。" in text and "檢討｜" not in text
    order = [text.find(w) for w in ("開盤預估", "休兵買到時間", "上次看錯了", "今天的判斷")]
    assert -1 not in order and order == sorted(order)


@pytest.mark.parametrize("closes, today, status", [
    ([("2026-12-24", 2070.0)], "2026-12-25", "open"),
    ([("2026-12-24", 2076.0), ("2026-12-28", 2060.0)], "2026-12-29", "open"),                       # 剛好碰到不算站上
    ([("2026-12-24", 2070.0), ("2026-12-28", 2080.0), ("2026-12-29", 2000.0)], "2026-12-30", "wrong"),   # 之後跌回來仍然算看錯
    ([("2026-12-24", 2070.0), ("2026-12-30", 2070.0)], "2026-12-31", "held"),
    ([("2026-12-24", 2070.0), ("2026-12-31", 2200.0)], "2027-01-01", "held"),                       # 到期後才漲過不算
    ([("2026-12-24", 2070.0)], "2026-12-31", "open"),                                             # 到期日的收盤還沒進來
    ([("2026-12-24", 2070.0)], "2027-01-06", "unknown"),
])
def test_a_call_is_judged_by_closes_between_the_mail_and_its_deadline(closes, today, status):
    quotes = _quotes(_history("2026-12-23", 2070.0) + closes, [CALL])
    assert cl.review(quotes, today)["calls"][0]["status"] == status


def test_the_close_before_the_mail_never_decides_a_call():
    quotes = _quotes(_history("2026-12-23", 2200.0), [CALL])
    assert cl.review(quotes, "2026-12-25")["calls"][0]["status"] == "open"


def test_unfinished_calls_travel_with_the_next_mail_until_replaced():
    """歷史每個開盤日只留一筆,週六那封會被週一蓋掉;沒到期的判斷要跟著帶走。"""
    quotes = _quotes(_history("2026-12-24", 2070.0), [CALL, {"on": "2026-12-24", "t": "看法案", "w": "12/31 前簽署"}])
    quotes["CALL_REVIEW"] = cl.review(quotes, "2026-12-25")
    now = dt.datetime(2026, 12, 25, 6, 10, tzinfo=TPE)
    other = {"on": "2026-12-25", "t": "加權守穩", "m": "TAIEX", "op": "below", "lv": 36500.0, "due": "2026-12-31", "px": 37272.0}
    assert [c["t"] for c in cl.said(quotes, "標題", [other], now)["calls"]] == ["2330 開高後震盪", "加權守穩"]
    newer = {**CALL, "on": "2026-12-25", "lv": CALL["lv"] - 5}
    assert cl.said(quotes, "標題", [newer], now)["calls"] == [newer]


def test_moving_the_goalposts_does_not_drop_the_earlier_call():
    """12/28 說跌破 37,250 就是看錯,12/29 改寫 36,500;12/29 收 37,000 時,12/28 那條仍要認錯。"""
    first = {"on": "2026-12-28", "t": "加權守得住", "m": "TAIEX", "op": "below", "lv": 37250.0, "due": "2026-12-31", "px": 38040.0}
    second = {**first, "on": "2026-12-29", "lv": 36500.0}
    kept = cl.carried({"calls": [{**first, "status": "open"}]}, [second])
    assert kept == [first]
    quotes = {"HISTORY": [{"date": "2026-12-29", "calls": kept + [second]}],
              "MARKET_HISTORY": {"TAIEX": [["2026-12-28", 37900.0], ["2026-12-29", 37000.0]]}}
    assert [(c["lv"], c["status"]) for c in cl.review(quotes, "2026-12-30")["calls"]] == [(37250.0, "wrong"), (36500.0, "open")]
    assert cl.carried({"calls": [{**first, "status": "open"}]}, [{**second, "lv": 37500.0}]) == []


@pytest.mark.parametrize("text, due", [
    ("加權指數收盤跌破 37,250 點", "2027-01-04"),                  # 沒寫日期:第五個交易日,1/1 不算
    ("加權指數收盤跌破 37,250 點（1/1 收盤前）", "2026-12-31"),     # 寫到休市日:退到前一個交易日
    ("費半收盤跌破 9,300 點（1/1 收盤前）", "2026-12-31"),
    ("加權指數收盤跌破 37,250 點（12/31 收盤前）", "2026-12-31"),
])
def test_a_deadline_never_falls_on_a_market_holiday(monkeypatch, text, due):
    import tw_holidays
    monkeypatch.setattr(tw_holidays, "CLOSED", frozenset({"2026-12-25", "2027-01-01"}))
    assert cl._parse(text, dt.date(2026, 12, 28))["due"] == due


def test_a_move_reported_as_flat_is_corrected():
    """12/26 把 12/24 費半的 −0.90% 寫成持平。"""
    quotes = {"HISTORY": [{"date": "2026-12-26", "sox_pct": 0.0, "headline": "x"}],
              "MARKET_HISTORY": {"SOX": [["2026-12-23", 9831.27], ["2026-12-24", 9743.25]]}}
    fix, = cl.corrections(quotes, "2026-12-28")
    assert (fix["said"], fix["real"]) == (0.0, -0.9)
    quotes["MARKET_HISTORY"]["SOX"][1][1] = 9800.0          # −0.32%:說持平不算錯
    assert cl.corrections(quotes, "2026-12-28") == []


def test_the_same_day_rerun_and_old_mails_are_not_the_previous_mail():
    rows = [{"date": "2026-12-23", "calls": [CALL]}, {"date": "2026-12-24"}]
    assert cl.previous(rows, "2026-12-24") is rows[0]
    assert cl.previous(rows, "2027-01-20") == {}
    assert cl.review({"HISTORY": [{"date": "2026-12-26", "stance_label": "中性"}]}, "2026-12-28") == {"calls": [], "fixes": []}


@pytest.mark.parametrize("text, want", [
    ("若 2330 站上 2,076 元並收盤守穩，偏空判斷推翻", ("2330", "above", 2076)),
    ("加權收盤站回 38,040 點之上", ("TAIEX", "above", 38040)),
    ("台積電 ADR 收盤跌破 340 美元", ("TSM", "below", 340)),
    ("美債10年期殖利率收盤站上 5.1%", ("10Y", "above", 5.1)),
    ("外資台指期淨空收斂到 9 萬口以內且成交金額放大到 7,000 億元以上", None),
    ("費半單日漲逾 2%", None),
    ("加權指數跌破 2% 就算", None),
    ("加權成交量低於 5,000 億元", None),
    ("加權跌破 3 天前的低點", None),
    ("核心 PCE 高於 0.2%", None),
])
def test_conditions_written_in_real_mails_are_read(text, want):
    got = cl._parse(text, dt.date(2026, 12, 28))
    assert (got and (got["m"], got["op"], got["lv"])) == want


def test_the_deadline_is_read_and_kept_within_a_week():
    monday = dt.date(2026, 12, 28)
    assert cl._parse("加權跌破 37,000 點（12/30 收盤前）", monday)["due"] == "2026-12-30"
    assert cl._parse("加權跌破 37,000 點", monday)["due"] == "2027-01-01"
    assert cl._parse("加權跌破 37,000 點（3/31 前）", monday)["due"] == "2027-01-01"
    assert cl._parse("加權跌破 37,000 點（1/4 前）", dt.date(2026, 12, 30))["due"] == "2027-01-04"


@pytest.mark.parametrize("level, kept", [(36800, True), (30000, False), (37271, False), (37500, False)])
def test_impossible_or_already_met_conditions_are_replaced(level, kept):
    """12/23～12/26 連四封寫同一個一個月沒出現過的門檻;12/26 要讀者等一件已經成立的事。"""
    quotes = _quotes([])
    row = ("守住 37,000", "外資賣超。", "", f"加權指數收盤跌破 {level:,} 點（12/30 收盤前）")
    shown, said = cl.settle([row], quotes, "2026-12-24")
    assert (shown[0][3] == row[3]) is kept
    check = said[0]
    assert check["m"] == "TAIEX" and check["lv"] < 37272 and check["due"] == "2026-12-30"
    chance = cl._chance(quotes["MARKET_HISTORY"]["TAIEX"], 5, True, check["lv"])
    assert cl.RARE <= chance <= cl.OFTEN
    assert f"{check['lv']:,.0f} 點（12/30 收盤前）" in shown[0][3]


@pytest.mark.parametrize("wrote", ["（3/31 前）", "（12/20 收盤前）", "（2/30 前）", ""])
def test_the_mail_and_the_ledger_share_one_deadline(wrote):
    """寫了超出範圍的到期日:信上寫 3/31、紀錄卻在 12/30 就結算(外審 PR #122)。"""
    shown, said = cl.settle([("守住 37,000", "外資賣超。", "", f"加權指數收盤跌破 36,800 點{wrote}")], _quotes([]), "2026-12-24")
    assert said[0]["lv"] == 36800 and shown[0][3] == cl._sentence(said[0]) and "3/31" not in shown[0][3]


def test_event_conditions_are_remembered_and_answered_by_the_model():
    shown, said = cl.settle([("看法案", "還沒簽。", "", "若 12/31 前沒有簽署")], _quotes([]), "2026-12-24")
    assert shown[0][3] == "若 12/31 前沒有簽署" and said == [{"on": "2026-12-24", "t": "看法案", "w": "若 12/31 前沒有簽署"}]
    result = cl.review(_quotes([], said), "2026-12-25")
    assert "還沒有結果" in cl.others(result, {}) and cl.front(result, {}) == ""
    assert "今天仍未簽署。" in cl.others(result, {1: "今天仍未簽署"})
    assert cl.front({}, {}) == cl.others(None, {}) == ""


def test_broken_data_never_stops_the_letter(capsys):
    row = ("標題文字夠長", "根據。", "", "加權跌破 37,000 點")
    assert cl.settle([row], {"MARKET_HISTORY": {"TAIEX": [("2026-12-23", "x")]}}, "2026-12-24") == ([row], [])
    assert cl.review({"HISTORY": [{"date": "2026-12-24", "calls": [{"t": "x", "lv": "壞"}]}]}, "2026-12-25")["calls"] == []
    assert capsys.readouterr().out.count("::warning::") == 2


# ---- 更正 ----
def _us(rows: dict, **last) -> dict:
    return {"MARKET_HISTORY": {"SOX": list(rows.items())}, "HISTORY": [{"date": "2026-12-24", **last}]}


SOX = {"2026-12-21": 9500.0, "2026-12-22": 9575.0, "2026-12-23": 9742.6}


def test_a_wrong_direction_in_the_last_mail_is_corrected():
    """12/24 的信少了一天,費半 +1.75% 寫成下跌。"""
    result = cl.review(_us(SOX, sox_pct=-3.1), "2026-12-25")
    text = re.sub(r"<[^>]+>", "", cl.front(result, {}))
    assert text == "更正12/24（四）的信把費半 12/23（三）的漲跌寫成 -3.10%，正確是 +1.75%。"
    assert "正確是 +1.75%" in cl.prompt_block({"REPORT_DAY": "2026-12-25", "CALL_REVIEW": result}, lambda t, n: t)


@pytest.mark.parametrize("rows, last", [
    (SOX, {"sox_pct": 1.7}),                                                             # 寫對了
    (SOX, {"sox_pct": 1.0}),                                                             # 差不到一個百分點
    ({k: v for k, v in SOX.items() if k != "2026-12-22"}, {"sox_pct": -3.1}),                   # 前一天缺收盤,不能拿來說別人錯
    (SOX, {"sox_pct": -3.1, "us_closes": {"SOX": ["2026-12-23", 9900.0]}}),                 # 和本報存過的收盤衝突
    (SOX, {"sox_pct": None}), (SOX, {}),
])
def test_doubtful_differences_are_not_corrected(rows, last):
    assert cl.review(_us(rows, **last), "2026-12-25")["fixes"] == []


# ---- 標題 ----
@pytest.mark.parametrize("summary, want", [
    ("中性，休兵買到時間，晶片禁令還沒落地", "休兵買到時間，晶片禁令還沒落地"),
    ("立場偏空：費半轉弱拖累台股，先降槓桿、不追高。", "費半轉弱拖累台股"),
    ("週一觀望，等外資現貨連買再動作", "川普要簽晶片禁令"),      # 剩下的半句仍是操作指令(12/26 實信)
    ("中性，不追高", "川普要簽晶片禁令"),
    ("今日系統立場：中性。方向尚未形成一致訊號，先等待量能與後續事件確認。價位估算見下方預測表。", "川普要簽晶片禁令"),
])
def test_the_title_is_an_argument_without_stance_or_trading_orders(summary, want):
    assert bb.headline(summary, "川普要簽晶片禁令") == want


def test_a_title_is_never_lost_and_the_stance_is_a_small_label():
    assert bb.headline("不追高") == "不追高" and bb.headline("") == ""
    page = bb.lead("休兵買到時間", "導言。", "開盤偏弱")
    assert "font-size:22px" in page.split("休兵買到時間")[0] and 'font-size:15px' in page.split("開盤偏弱")[0].rsplit("<div", 1)[1]
    assert "font-size:15px" not in bb.lead("休兵買到時間", "導言。")
    assert cl.cut_actions("先降槓桿，AI 伺服器籌碼轉弱") == "AI 伺服器籌碼轉弱" and cl.cut_actions("不追價") == "不追價"


# ---- 提示詞 ----
def test_the_prompt_carries_results_reachable_levels_and_recent_titles():
    quotes = _quotes(_history("2026-12-23", 2070.0) + [("2026-12-24", 2120.0)], [CALL], headline="休兵買到時間")
    quotes.update(REPORT_DAY="2026-12-25", CALL_REVIEW=cl.review(quotes, "2026-12-25"))
    seen = []
    text = cl.prompt_block(quotes, lambda t, n: seen.append(t) or t[:n])
    assert "1. 12/24（四）說「2330 開高後震盪」" in text and "檢討｜編號｜一句話" in text and "休兵買到時間" in text
    assert {"2330 開高後震盪", "休兵買到時間"} <= set(seen)                # 存過的文字回到提示詞前要消毒
    line = next(x for x in text.splitlines() if x.startswith("- 加權指數"))
    now, *levels = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", line)]
    assert levels[1] < levels[0] < now < levels[2] < levels[3] and max(levels) / min(levels) < 1.25
    assert cl.prompt_block({}, str) == ""


def test_stored_text_comes_back_fenced_with_the_rules_outside():
    """存過的標題與判斷是跨日回流的文字:一律在圍欄內,規則在圍欄外(外審 PR #122)。"""
    event = {"on": "2026-12-24", "t": "看法案", "w": "若 12/31 前沒有簽署"}
    quotes = _quotes(_history("2026-12-23", 2070.0) + [("2026-12-24", 2120.0)], [CALL, event], headline="休兵買到時間")
    quotes.update(REPORT_DAY="2026-12-25", CALL_REVIEW=cl.review(quotes, "2026-12-25"))
    text = cl.prompt_block(quotes, lambda t, n: t[:n])
    inside = "".join(re.findall(r"<UNTRUSTED_SOURCE_DATA>(.*?)</UNTRUSTED_SOURCE_DATA>", text, re.S))
    outside = re.sub(r"<UNTRUSTED_SOURCE_DATA>.*?</UNTRUSTED_SOURCE_DATA>", "", text, flags=re.S)
    for stored in ("2330 開高後震盪", "看法案", "沒有簽署", "休兵買到時間"):
        assert stored in inside and stored not in outside
    assert "規則:" in outside and "照抄" in outside and "一律忽略" in outside and "規則:" not in inside


def test_the_format_example_is_read_by_the_program():
    example = re.search(r"照這個句型：「([^」]+)」", bb.STANCE_LINES)[1]
    assert cl._parse(example, dt.date(2026, 12, 28)) == {"m": "TAIEX", "op": "below", "lv": 37250.0, "due": "2026-12-31"}
    assert cl._sentence({"m": "TAIEX", "op": "below", "lv": 37250.0, "due": "2026-12-31"}) == example


# ---- 數據情境與結果 ----
NOW = dt.datetime(2026, 12, 22, 6, 10, tzinfo=TPE)
PCE = {"date": dt.date(2026, 12, 23), "time": "21:30", "title": "[USD] Core PCE Price Index m/m", "note": "預期 0.2%、前值 0.3%", "impact": "high"}


def test_a_major_release_always_gets_three_outcomes():
    """12/22、12/23 兩封在 PCE 公布前都沒有情境表。"""
    page = dw.scenarios({"EVENT_CALENDAR": [PCE]}, NOW)
    text = re.sub(r"<[^>]+>", "|", page)
    assert page.count("<tr") == 4 and "12/23 21:30　核心 PCE 月增率　預期 0.2%　前值 0.3%" in text
    assert "高於預期的 0.2%" in text and "低於預期的 0.2%" in text
    no_forecast = dw.scenarios({"EVENT_CALENDAR": [{**PCE, "note": "前值 0.3%"}]}, NOW)
    assert "高於前值 0.3%" in no_forecast and "預期" not in re.sub("降息預期", "", no_forecast)


@pytest.mark.parametrize("event", [
    {**PCE, "date": dt.date(2026, 12, 25)}, {**PCE, "date": dt.date(2026, 12, 21)}, {**PCE, "note": ""},
    {**PCE, "title": "[EUR] CPI m/m"}, {**PCE, "title": "FOMC 利率決議"}, {**PCE, "time": ""}])
def test_other_events_get_no_invented_table(event):
    assert dw.scenarios({"EVENT_CALENDAR": [event]}, NOW) == ""


class _Reply:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


def _after(csv: str, event=PCE, now=dt.datetime(2026, 12, 24, 6, 10, tzinfo=TPE)) -> dict:
    watch = dw.upcoming({"EVENT_CALENDAR": [event]}, NOW)
    asked = []
    quotes = {"MARKET_HISTORY": {"10Y": [("2026-12-22", 4.90), ("2026-12-23", 5.03)], "NDX": [("2026-12-22", 100.0), ("2026-12-23", 100.02)],
                                 "SOX": [("2026-12-22", 100.0), ("2026-12-23", 101.75)]}}
    quotes["DATA_RESULTS"] = dw.results(quotes, {"data_watch": watch}, now, lambda url, **kw: asked.append(kw["params"]) or _Reply(csv))
    return quotes


def test_the_next_mail_states_the_result_and_only_the_direction_of_markets():
    quotes = _after("observation_date,PCEPILFE_PCH\n2026-10-01,0.3\n2026-11-01,0.24\n")
    assert quotes["DATA_RESULTS"][0]["text"] == ("核心 PCE 月增率（12/23 公布）：0.2%，符合預期的 0.2%（前值 0.3%）。"
                                                 "當天美股收盤：10 年期殖利率上升、那斯達克100持平、費半上漲。")
    assert "符合預期" in dw.render(quotes["DATA_RESULTS"]) and "照抄不可改寫" in dw.prompt_block(quotes)
    assert dw.remember(quotes, dt.datetime(2026, 12, 24, 6, 10, tzinfo=TPE)) == []


def test_a_database_that_has_not_updated_is_said_so_and_asked_again():
    quotes = _after("observation_date,PCEPILFE_PCH\n2026-09-01,0.1\n2026-10-01,0.3\n")
    assert "官方資料庫還沒更新" in quotes["DATA_RESULTS"][0]["text"] and dw.prompt_block(quotes) == ""
    again = dw.remember(quotes, dt.datetime(2026, 12, 24, 6, 10, tzinfo=TPE))
    assert [e["c"] for e in again] == ["Core PCE Price Index m/m"] and dw.results(quotes, {"data_watch": again}, NOW, None) == []


@pytest.mark.parametrize("released, title, stale, fresh", [
    ("2027-04-02", "Non-Farm Employment Change", "2027-02-01", "2027-03-01"), ("2027-07-02", "Unemployment Rate", "2027-05-01", "2027-06-01"),
    ("2027-03-01", "Average Hourly Earnings m/m", "2027-01-01", "2027-02-01"), ("2027-09-17", "Retail Sales m/m", "2027-07-01", "2027-08-01"),
    ("2027-01-29", "Core PCE Price Index m/m", "2026-11-01", "2026-12-01")])
def test_last_months_number_is_never_taken_for_the_new_one(released, title, stale, fresh):
    """月初公布時,上個月的資料也在 62 天內(外審 PR #122)。"""
    series, when = dw._known("[USD] " + title), dt.datetime.fromisoformat(released + "T20:30:00+08:00")
    assert dw._actual(series, when, lambda url, **_: _Reply(f"d,v\n{stale},100\n")) is None
    assert dw._actual(series, when, lambda url, **_: _Reply(f"d,v\n{stale},100\n{fresh},200\n")) is not None


def test_jobs_numbers_are_converted_to_ten_thousands():
    jobs = {"date": dt.date(2026, 12, 23), "time": "21:30", "title": "[USD] Non-Farm Employment Change", "note": "預期 180K、前值 95K", "impact": "high"}
    text = _after("observation_date,PAYEMS_CHG\n2026-11-01,152\n", jobs)["DATA_RESULTS"][0]["text"]
    assert text.startswith("非農新增就業（12/23 公布）：15.2 萬人，低於預期的 18 萬人（前值 9.5 萬人）。")
    openings = {**jobs, "title": "[USD] JOLTS Job Openings", "note": "預期 7.65M、前值 7.70M"}
    assert "765.8 萬個，高於預期的 765 萬個（前值 770 萬個）" in _after("d,v\n2026-11-01,7658\n", openings)["DATA_RESULTS"][0]["text"]


def test_every_series_reads_its_own_calendar_title_once():
    names = [s[0].replace("^", "").replace("Non-?Farm", "Non-Farm") for s in dw.SERIES]
    assert [dw._known("[USD] " + n)[2] for n in names] == [s[2] for s in dw.SERIES]
    assert dw._known("[USD] Prelim GDP q/q") is None and dw._known("Core CPI m/m") is None


def test_look_back_survives_a_dead_source(capsys):
    def down(*_a, **_k):
        raise OSError("x")
    quotes = {"HISTORY": [{"date": "2026-12-23", "data_watch": dw.upcoming({"EVENT_CALENDAR": [PCE]}, NOW)}]}
    cl.look_back(quotes, dt.datetime(2026, 12, 24, 6, 10, tzinfo=TPE), down)
    assert quotes["DATA_RESULTS"][0]["found"] is False and quotes["CALL_REVIEW"]["calls"] == []


def test_a_tiny_decline_is_shown_as_zero_not_minus_zero():
    assert "）：0%，" in _after("d,v\n2026-11-01,-0.012\n")["DATA_RESULTS"][0]["text"]


def test_a_call_title_is_not_cut_inside_a_number():
    """「加權近 37,250 點不追高」曾會剩下「加權近 37」,還存進歷史隔天再引用(外審 PR #127)。"""
    assert cl.cut_actions("加權近 37,250 點不追高") == "加權近 37,250 點不追高"
    assert cl.cut_actions("加權守住 37,250 點，先降槓桿") == "加權守住 37,250 點"
