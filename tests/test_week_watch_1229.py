"""週日「下週關注」:預測市場的門檻、一週行事曆、下週日對答案(2026-12-28 使用者同意)。"""
import datetime as dt
import json
import pathlib
import re

import pytest

import econ_dates
import mail_design
import mail_figures
import morning_report as mr
import sunday_page as sp
import week_watch as ww

TPE = econ_dates._TPE
SUNDAY = dt.date(2027, 1, 3)
NOW = dt.datetime(2027, 1, 3, 6, 30, tzinfo=TPE)
JOBS = dt.datetime(2027, 1, 8, 21, 30, tzinfo=TPE)
UPCOMING = [
    {"date": dt.date(2027, 1, 6), "time": "21:15", "title": "美國民間就業（ADP）", "code": "ADP", "note": "前值 新增 7.6 萬人", "impact": "medium"},
    {"date": dt.date(2027, 1, 8), "time": "13:30", "title": "台積電 12 月營收", "note": "", "impact": "high"},
    {"date": dt.date(2027, 1, 8), "time": "21:30", "title": "美國非農就業與失業率", "code": "JOBS", "note": "前值 減少 0.6 萬人、失業率 4.0%", "impact": "high"},
    {"date": dt.date(2027, 1, 13), "time": "21:30", "title": "美國CPI", "code": "CPI", "note": "", "impact": "high"},
    {"date": dt.date(2027, 1, 14), "title": "台積電法說會", "note": "", "impact": "high"}]
ODDS = {"KXPAYROLLS": [(-25000, .97), (0, .83), (25000, .70), (75000, .52), (125000, .29), (200000, .05)], "KXU3": [(3.8, .97), (3.9, .82), (4.0, .30), (4.1, .05)],
        "KXCPIYOY": [(3.1, .95), (3.2, .85), (3.3, .37), (3.4, .08)], "KXCPICORE": [(0.0, .98), (0.1, .85), (0.2, .35), (0.3, .06)]}


class _Reply:
    def __init__(self, data):
        self.data, self.text = data, data if isinstance(data, str) else ""

    def json(self):
        return self.data

    def raise_for_status(self):
        pass


def _get(odds=ODDS, spread=.02, volume=9000, month="26DEC", fred="observation_date,x\n2026-12-01,40", revenue=None):
    def get(url, **kw):
        if "kalshi" in url:
            series = kw["params"]["series_ticker"]
            rows = [{"strike_type": "greater", "floor_strike": k, "yes_bid_dollars": str(p - spread / 2), "yes_ask_dollars": str(p + spread / 2), "volume_fp": str(volume)}
                    for k, p in odds.get(series, [])]
            return _Reply({"events": [{"event_ticker": f"{series}-{month}", "markets": rows}]})
        return _Reply(fred if "stlouisfed" in url else revenue or [])
    return get


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_the_thresholds_come_from_the_prediction_market():
    tsmc, jobs = ww.events(_get(), SUNDAY, UPCOMING)
    assert (tsmc["title"], jobs["title"]) == ("台積電 12 月營收", "美國 12 月非農就業")
    assert jobs["watch"] == {"lo": 2.6, "hi": 12.5, "unit": " 萬人", "series": "Non-Farm Employment Change"} and jobs["bet"] == "8 萬"
    assert [s[:2] for s in jobs["scenes"]] == [("高於 12.5 萬", "機率約三成"), ("2.6～12.5 萬", "機率約四成"), ("2.5 萬以下", "機率約三成")]
    text = _text(ww.item_html(jobs))
    assert "上次 減少 0.6 萬人、失業率 4.0%｜預測市場押約 8 萬人、失業率 4.0%" in text and "經濟學家" not in text
    assert "這是聯準會 1/28 決定利率之前，最後一份就業報告。" in text
    cpi, = ww.events(_get(), dt.date(2027, 1, 10), UPCOMING)
    assert cpi["bet"] == "3.3%" and [s[0] for s in cpi["scenes"]] == ["3.4% 以上", "3.3%", "3.2% 以下"] and "核心月增 0.2%" in cpi["facts"]


@pytest.mark.parametrize("get", [_get(spread=.3), _get(volume=10), _get(month="26NOV"), _get(odds={}),
                                 _get(odds={"KXPAYROLLS": [(0, .5), (1, .9), (2, .1), (3, .05)]}), _get(odds={"KXPAYROLLS": [(0, .8), (1, .48), (2, .52), (3, .2)]}),
                                 _get(odds={"KXPAYROLLS": [(0, .91), (1, .99), (2, .6), (3, .3), (4, .05)]})])
def test_a_thin_market_gives_no_threshold(get):
    jobs = ww.events(get, SUNDAY, UPCOMING)[1]
    assert "沒有可靠的市場預期" in jobs["facts"] and "watch" not in jobs and "scenes" not in jobs


def test_only_the_volume_of_usable_quotes_counts():
    """外審 PR #147:成交都在價差太大、已經排除的合約時,不算有流動性。"""
    rows = [{"strike_type": "greater", "floor_strike": k, "yes_bid_dollars": str(p - w / 2), "yes_ask_dollars": str(p + w / 2), "volume_fp": v}
            for k, p, w, v in ((0, .8, .02, 10), (1, .6, .02, 10), (2, .4, .02, 10), (3, .2, .02, 10), (4, .1, .2, 900000))]
    get = lambda *a, **k: _Reply({"events": [{"event_ticker": "KXU3-26DEC", "markets": rows}]})      # noqa: E731
    assert ww.ladder(get, "KXU3", dt.date(2026, 12, 1)) == []
    odd = {"strike_type": "greater", "floor_strike": -1, "yes_bid_dollars": ".77", "yes_ask_dollars": ".79", "volume_fp": 900000}
    rows.append(odd)                                                          # 機率倒掛而沒用到的報價也不算
    assert ww.ladder(get, "KXU3", dt.date(2026, 12, 1)) == []
    rows.remove(odd)
    rows[0]["volume_fp"] = 900000
    assert len(ww.ladder(get, "KXU3", dt.date(2026, 12, 1))) == 4


def test_small_jumps_at_the_ends_are_left_out():
    odds = {"KXU3": [(3.6, .96), (3.7, .98), (3.8, .9), (3.9, .82), (4.0, .3), (4.1, .05), (4.2, .02), (4.3, .04)]}
    rows = ww.ladder(_get(odds=odds), "KXU3", dt.date(2026, 12, 1))
    assert [k for k, _ in rows] == [3.7, 3.8, 3.9, 4.0, 4.1, 4.2]


def test_only_the_yearly_cpi_row_matches_when_the_official_dates_are_missing():
    day = dt.date(2027, 1, 10)
    outside = [{"date": dt.date(2027, 1, 13), "title": t, "note": "前值 0.3%", "impact": "high"} for t in ("[USD] Core CPI m/m", "[USD] CPI m/m", "[USD] CPI y/y")]
    items = ww.events(_get(), day, [])
    assert [bool(ww._item_of(r, items)) for r in outside] == [False, False, True]
    assert ww._numbers(outside[2], items[0]) == "<b>市場押年增 3.3%</b>" and "市場押" not in ww._numbers(outside[0], None)
    jobs = ww.events(_get(), SUNDAY, [])
    others = [{"date": dt.date(2027, 1, 8), "title": t} for t in ("[USD] ADP Non-Farm Employment Change", "[USD] Unemployment Rate")]
    assert not any(ww._item_of(r, jobs) for r in others)


def test_cpi_is_compared_with_last_years_rate_only():
    day = dt.date(2027, 1, 10)
    row = dict(UPCOMING[3], note="前值 月增 0.3%、年增 3.1%")
    items = ww.events(_get(), day, [row])
    text = _text(ww.calendar([row], items, [], day))
    assert "上次年增 3.1% 市場押年增 3.3%" in text and "0.3%" not in text
    text = _text(ww.calendar([dict(row, note="前值 月增 0.3%")], items, [], day))
    assert "上次" not in text and "市場押年增 3.3%" in text


def test_the_outside_calendar_does_not_hide_the_official_rows():
    """外審 PR #147:當週日曆也有非農時,圖上仍要有星號、上次與市場押多少。"""
    outside = [{"date": dt.date(2027, 1, 8), "time": "21:30", "title": t, "note": "預期 50K、前值 -6K", "impact": "high"}
               for t in ("[USD] Non-Farm Employment Change", "[USD] Unemployment Rate", "[USD] Average Hourly Earnings m/m")]
    official = [r for r in UPCOMING if r.get("code")]
    calendar = econ_dates.official_first(official, outside)
    assert [r["title"] for r in calendar] == ["[USD] Average Hourly Earnings m/m"]
    rows = mr._days_ahead_rows({"EVENT_CALENDAR": calendar, "ECON_DATES": official}, [], str(SUNDAY))
    figure = _text(ww.calendar(rows, ww.events(_get(), SUNDAY, rows), [], SUNDAY))
    assert "★ 美國非農就業與失業率 21:30 上次 −0.6 萬 市場押 8 萬" in figure and "Non-Farm" not in figure
    only_outside = ww.calendar(outside[:1], ww.events(_get(), SUNDAY, []), [], SUNDAY)            # 官方日程抓不到時也對得上
    assert "★" in only_outside and "市場押 8 萬" in only_outside
    source = pathlib.Path(mr.__file__).read_text(encoding="utf-8")
    assert "econ_dates.official_first(econ_rows, calendar)" in source


def test_the_preview_and_the_answer_use_the_same_edges():
    for value, verdict in ((125, "在範圍內"), (126, "高於範圍"), (26, "在範圍內"), (25, "低於範圍")):
        rows = [r for r in ww.record([], ww.events(_get(), SUNDAY, UPCOMING), [], SUNDAY) if r["code"] == "JOBS"]
        done, _ = ww.settle(rows, NOW + dt.timedelta(days=7), _get(fred=f"observation_date,x\n2026-12-01,{value}"))
        assert done[0][3] == verdict


def test_a_market_that_times_out_is_tried_again():
    calls = []

    def flaky(url, **kw):
        calls.append(1)
        if len(calls) < 3:
            raise TimeoutError
        return _get()(url, **kw)
    assert len(ww.ladder(flaky, "KXPAYROLLS", dt.date(2026, 12, 31))) == 6
    calls.clear()
    assert ww.ladder(lambda *a, **k: calls.append(1) or 1 / 0, "KXPAYROLLS", dt.date(2026, 12, 31)) == [] and len(calls) == 3


def test_the_week_calendar_marks_only_what_is_explained_below():
    items = ww.events(_get(), SUNDAY, UPCOMING)
    figure = ww.calendar(UPCOMING, items, [], SUNDAY)
    text = _text(figure)
    assert "1/8（五）最重要：台積電營收、非農就業" in text and text.count("★") == 3
    assert "上次 5,619 億" in text and "上次 −0.6 萬 市場押 8 萬" in text and "上次 7.6 萬" in text
    assert text.count("沒有排定的大事") == 3 and "1/9" not in text and "1/13" not in text      # 平日空的照列,週末空的不列
    assert ww.later(UPCOMING, SUNDAY) == "<p><b>之後兩週</b>：1/13 美國消費者物價指數（CPI）；1/14 台積電法說會。</p>"
    assert "：1/8 台積電 12 月營收、美國非農就業與失業率；1/13" in ww.later(UPCOMING, SUNDAY - dt.timedelta(days=7))
    assert ww.calendar([], [], [], SUNDAY) == "" and "沒有會改變看法" in ww.calendar(UPCOMING[:1], [], [], SUNDAY)
    ten = [{"date": dt.date(2027, 1, 10), "title": "稀土管制到期", "impact": "high"}]
    assert "★" in ww.calendar(ten, [], ["1/10（日）稀土"], SUNDAY) and "★" not in ww.calendar(ten, [], ["1/1（五）休市"], SUNDAY)


def test_next_sunday_says_what_really_happened():
    items = ww.events(_get(), SUNDAY, UPCOMING)
    rows = json.loads(json.dumps(ww.record([], items, [("1/10（日）管制到期", "看有沒有延長。")], SUNDAY), ensure_ascii=False))
    assert ww.record([r for r in rows if "lo" in r], items, [], SUNDAY) == rows[:2]                # 同一天重跑不會記兩次
    later = NOW + dt.timedelta(days=7)
    fred = "observation_date,x\n2026-11-01,-6\n2026-12-01,140"
    done, left = ww.settle(rows, later, _get(fred=fred, revenue=[{"公司代號": "2330", "資料年月": "11512", "營業收入-當月營收": "560000000"}]))
    assert [d[1:] for d in done] == [("5,143～5,779 億元", "5,600 億元", "在範圍內"), ("2.6～12.5 萬人", "14.0 萬人", "高於範圍")] and left == []
    assert "上次說要看的事：2 件有結果" in ww.answers(done) and ww.answers([]) == ""
    assert ww.promised(rows, SUNDAY + dt.timedelta(days=7)) == ["1/10（日）管制到期：看有沒有延長。"] and ww.promised(rows, SUNDAY) == []
    done, left = ww.settle(rows, later, _get(fred="observation_date,x\n2026-11-01,-6"))          # 官方還沒更新:說明,留到下週
    assert [d[2] for d in done] == ["還沒更新"] * 2 and len(left) == 2
    assert ww.settle(rows, later + dt.timedelta(days=14), lambda *a, **k: 1 / 0) == ([], [])      # 最多等兩週
    done, left = ww.settle(rows, dt.datetime(2027, 1, 7, 6, tzinfo=TPE), lambda *a, **k: 1 / 0)
    assert done == [] and len(left) == 2                                                          # 還沒公布的不提


@pytest.mark.parametrize("value, verdict", [("3.4", "高於當時押的"), ("3.3", "符合"), ("3.1", "低於當時押的")])
def test_a_single_figure_is_compared_with_the_bet(value, verdict):
    rows = ww.record([], ww.events(_get(), dt.date(2027, 1, 10), UPCOMING), [], dt.date(2027, 1, 10))
    done, _ = ww.settle(rows, NOW + dt.timedelta(days=14), _get(fred=f"observation_date,x\n2026-12-01,{value}"))
    assert done[0][1:] == ("3.3%", f"{value}%", verdict)


def _sunday(monkeypatch, tmp_path, text, rows=None):
    monkeypatch.setattr(sp.week_overview, "Overview", lambda *a: 1 / 0)
    monkeypatch.setattr(sp.period_card, "load", lambda yf: {})
    path = tmp_path / "week_watch.json"
    if rows is not None:
        path.write_text(rows, encoding="utf-8")
    sp.gather(None, _get(), NOW, [], lambda d: False, UPCOMING, path, load=lambda get, day: {})
    return sp.page(text, UPCOMING, lambda t, title: f"<h2>{title}</h2><p>{t}</p>" if t.strip() else "", None, [], NOW), path


def test_items_are_in_date_order_and_saved_after_sending(monkeypatch, tmp_path):
    text = "### 下週關注\n- **1/10（日）管制到期**：看有沒有延長。\n- **1/6（三）某聽證會**：看口氣。\n- **台積電 12 月營收**：重複的。\n"
    page, path = _sunday(monkeypatch, tmp_path, text)
    order = [page.index(x) for x in ("1/6（三）某聽證會", "13:30　台積電 12 月營收", "21:30　美國 12 月非農就業", "1/10（日）管制到期", "之後兩週")]
    assert order == sorted(order) and "重複的" not in page and not path.exists()
    assert sp.writer()["written"] == ["台積電 12 月營收", "美國 12 月非農就業"]
    sp.save(path, "", SUNDAY, mr._atomic_write_text)
    assert not path.exists()                                                    # 整段回顧沒寄出去,帳本不動
    sp.save(path, page, SUNDAY, mr._atomic_write_text)
    assert [r["title"] for r in json.loads(path.read_text(encoding="utf-8"))] == ["台積電 12 月營收", "美國 12 月非農就業", "1/10（日）管制到期", "1/6（三）某聽證會"]


def test_no_model_text_still_shows_the_program_part(monkeypatch, tmp_path):
    page, _ = _sunday(monkeypatch, tmp_path, "")
    assert "<h3>下週行事曆</h3>" in page and "美國 12 月非農就業" in page and "之後兩週" in page


def test_a_broken_ledger_is_never_overwritten(monkeypatch, tmp_path):
    page, path = _sunday(monkeypatch, tmp_path, "", rows="{壞掉")
    sp.save(path, page, SUNDAY, mr._atomic_write_text)
    assert "美國 12 月非農就業" in page and path.read_text(encoding="utf-8") == "{壞掉"


def test_answers_that_were_not_sent_stay_in_the_ledger(monkeypatch, tmp_path):
    old = json.dumps([{"code": "JOBS", "title": "美國 11 月非農就業", "at": "2027-01-02T21:30:00+08:00", "lo": 1, "hi": 2, "unit": " 萬人", "series": "Non-Farm Employment Change"}], ensure_ascii=False)
    page, path = _sunday(monkeypatch, tmp_path, "", rows=old)
    assert "上次說要看的事：1 件有結果" in page
    for sent in ("", page.partition("<h2>本週成績單")[0]):
        sp.save(path, sent, SUNDAY, mr._atomic_write_text)
        assert path.read_text(encoding="utf-8") == old
    sp.save(path, page, SUNDAY, mr._atomic_write_text)
    assert [r["title"] for r in json.loads(path.read_text(encoding="utf-8"))] == ["台積電 12 月營收", "美國 12 月非農就業"]


def test_the_calendar_becomes_a_figure_when_the_mail_is_sent(monkeypatch, tmp_path):
    page, _ = _sunday(monkeypatch, tmp_path, "")
    raw = mr.render_weekend_digest_html("2027-01-03 (Sun)", "", "", "", "", "", week_review_html=page)
    assert "沒有排定的大事" not in raw and "1/6（三）" in raw                      # 平常是一般的表格
    mail_figures.forget()
    mail_figures.remember({}, "2027-01-03", week=sp.figures())
    out = mail_design.apply(raw)
    mail_figures.forget()
    assert "沒有排定的大事" in out and "市場押 8 萬" in out and "美國 12 月非農就業" in out and "之後兩週" in out


def test_the_prompt_knows_what_is_written_and_what_was_promised(monkeypatch, tmp_path):
    monkeypatch.setattr(mr, "load_history_state", lambda: [{"date": "2026-12-29", "critical_news": ["甲"]}])
    monkeypatch.setattr(mr, "NEWS_MEMORY_DIR", tmp_path)
    monkeypatch.setattr(mr, "EVENT_TIMELINE_FILE", tmp_path / "none.json")
    sp._NOW.clear()
    assert "最多四件" in mr._build_week_review_prompt(NOW) and "我們這週說了什麼" not in mr._build_week_review_prompt(NOW)
    sp._NOW.update(watch=ww.events(_get(), SUNDAY, UPCOMING), promised=["1/1（五）簽署期限：看有沒有簽。"])
    fenced, rules = mr._build_week_review_prompt(NOW).split("</UNTRUSTED_SOURCE_DATA>")
    assert "最多兩件" in rules
    assert "這幾件由程式寫好了，不要重複：台積電 12 月營收、美國 12 月非農就業。" in rules and "### 我們這週說了什麼" in rules
    assert "■ 上週日說這週要看的事" in fenced and "簽署期限：看有沒有簽。" in fenced
    sp._NOW.clear()


def test_the_ledger_is_pushed_with_the_other_state_files():
    source = pathlib.Path(mr.__file__).read_text(encoding="utf-8")
    assert source.count("str(WEEK_WATCH_FILE)") == 2 and str(mr.WEEK_WATCH_FILE) in mr._state_push_paths()


def test_ism_and_adp_dates_are_in_taipei_time():
    days = {code: [when for name, when in econ_dates._table() if name == code][0] for code in ("ISM", "ISMS", "ADP")}
    assert {k: f"{v:%m/%d %H:%M}" for k, v in days.items()} == {"ISM": "01/05 23:00", "ISMS": "01/07 23:00", "ADP": "01/06 21:15"}
    assert econ_dates._previous("ISM", _get(), SUNDAY) == ""
    assert econ_dates._previous("ADP", _get(fred="observation_date,x\n2026-11-01,76000"), SUNDAY) == "前值 新增 7.6 萬人"
