"""週日的「市場已經押多少」「本週最重要的一個風險」「總經五面向」(2026-12-28 使用者同意)。離線。"""
import datetime as dt
import json

import pytest

import macro_board as mb
import priced_in as pi
import week_outlook as wo
import week_risk as wr

MEET = (dt.date(2026, 12, 9), dt.date(2027, 1, 27), dt.date(2027, 3, 17), dt.date(2027, 4, 28), dt.date(2027, 6, 9), dt.date(2027, 7, 28), dt.date(2027, 9, 15), dt.date(2027, 11, 17))
PRICES = dict(zip([(2026, 12)] + [(2027, m) for m in range(1, 13)],
                  (95.9325, 95.83, 95.645, 95.56, 95.455, 95.37, 95.30, 95.27, 95.24, 95.235, 95.235, 95.26, 95.29)))
FUTURES = {k: {"2026-12-16": v, "2026-12-23": v} for k, v in PRICES.items()}
SUNDAY = dt.date(2026, 12, 27)


def _days(count, value, end=dt.date(2026, 12, 24)):
    return [((end - dt.timedelta(days=count - 1 - i)).isoformat(), value(i)) for i in range(count)]


def _data(sox=100.0):
    return {"SOX": [*_days(300, lambda i: 100 + i % 3, dt.date(2026, 12, 23)), ("2026-12-24", sox)], "2330": _days(300, lambda i: 2000.0),
            "0050": _days(300, lambda i: 80.0), "HY": _days(300, lambda i: 3 + (i % 5) / 100), "TSM": _days(300, lambda i: 340.0)}


# ---------- 市場已經押多少 ----------

def test_futures_give_the_known_answer_and_skip_the_month_with_a_past_meeting():
    rows = pi.path(FUTURES, "2026-12-23", MEET)
    assert rows[0]["meeting"] == dt.date(2027, 1, 27) and 20.5 < rows[0]["bp"] < 22 and 17 < rows[1]["bp"] < 20
    assert pi.path({(2026, 12): {"2026-12-23": 95.93}}, "2026-12-23", MEET) == []
    gap = {k: v for k, v in FUTURES.items() if k not in ((2027, 2), (2027, 3))}      # 1 月合約一條式子解不出會前會後兩個利率
    assert pi.path(gap, "2026-12-23", MEET) == []
    assert pi.path({k: v for k, v in FUTURES.items() if k != (2027, 5)}, "2026-12-23", MEET)[0]["bp"] > 20


def test_the_december_meeting_is_known_so_new_year_odds_are_not_overstated():
    """少了 12/9 那次會議,1 月升息會從 85% 變成超過一碼(12-28 用真實行情試跑時發現)。"""
    assert wo.fomc_calendar.LAST_2026 == dt.date(2026, 12, 9)


@pytest.mark.parametrize("bp, said", [(21.3, "升一碼約 85%"), (25.0, "幾乎確定升一碼"), (31, "升超過一碼（31 個基點）"), (0.5, "幾乎沒有押"), (-5, "降一碼約 20%")])
def test_basis_points_become_plain_words(bp, said):
    assert pi.odds(bp) == said


def test_fed_rows_show_both_markets_only_when_they_disagree():
    kalshi = {"27JAN": {"hike": 84, "hold": 16, "cut": 0}, "27MAR": {"hike": 50, "hold": 45, "cut": 5}}
    rows = pi.fed_rows(FUTURES, kalshi, MEET, SUNDAY)
    assert [r[0] for r in rows] == ["1/27 聯準會", "3/17 聯準會", "到 2027 年 9 月"]
    assert "一週前是升一碼約 85%" in rows[0][1] and "預測市場" not in rows[0][1] and rows[0][2].startswith("不升息才算意外")
    assert "預測市場押升息 50%、不動 45%、降息 5%" in rows[1][1] and "累計升 2.5 碼（一碼" in rows[2][1]
    assert pi.fed_rows(FUTURES, {}, MEET, dt.date(2027, 1, 10)) == []           # 價格太舊


def test_unreliable_or_missing_quotes_are_left_out():
    class Reply:
        def json(self):
            return {"events": [{"event_ticker": "KXFEDDECISION-27JAN", "markets": [
                {"yes_bid_dollars": "0.5", "yes_ask_dollars": "0.7", "yes_sub_title": "Hike 25bps", "volume_fp": "99999"}]}]}

    def broken(*a, **k):
        raise OSError
    assert pi.fetch_kalshi_fed(lambda *a, **k: Reply()) == {} == pi.fetch_kalshi_fed(broken)
    assert pi.fetch_poly(broken, "x") == [] and pi.render([]) == "" == pi.render([("1/27", "", "x")])


def test_earnings_day_move_and_capex_odds():
    assert 3.8 < pi.event_move((15, .3732), (22, .4265)) < 4.3 and pi.event_move((15, .4), (22, .4)) is None
    said, odd = pi.capex_row([{"name": f"${n}B", "p": p, "volume": 5000, "spread": 0.02} for n, p in ((77, 82), (80, 60), (85, 40), (89, 8))])
    assert said == "資本支出押在 825 億美元附近" and "低於 770 億美元（市場給 18%）" in odd and "高於 890 億美元（8%）" in odd
    for weak in ({"volume": 10}, {"spread": 0.3}, {"spread": None}):        # 夾著 50% 的選項沒有人成交或價差太大
        rows = [{"name": f"${n}B", "p": p, "volume": 5000, "spread": 0.02} | (weak if n > 77 else {}) for n, p in ((77, 82), (80, 60), (85, 40))]
        assert pi.capex_row(rows) == ("", "")
    assert pi.capex_row([]) == ("", "") and pi.tsmc_row(None, None, 340.0, SUNDAY, dt.date(2027, 4, 15)) is None


# ---------- 風險 ----------

class _Archive:
    rows = [{"day": dt.date(2026, 12, 22 + n), "title": f"眾院通過晶片管制法案第 {n} 天 - 中央社", "row": {"source": "中央社"}} for n in range(4)]


def _section(tmp_path, data, ledger=(), today=SUNDAY, upcoming=(), monkeypatch=None):
    monkeypatch.setattr(wr.macro_board, "fetch", lambda *a, **k: {"HY": data["HY"]})
    monkeypatch.setattr(wr, "prices", lambda *a: [])
    return wr.section(None, data, _Archive, list(upcoming), list(ledger), today)


def test_the_risk_has_five_fields_and_a_date_to_check(tmp_path, monkeypatch):
    dated = {"date": dt.date(2027, 1, 10), "title": "中國暫停稀土管制到期", "note": ""}
    page, left = _section(tmp_path, _data(), upcoming=[dated], monkeypatch=monkeypatch)
    assert all(f"<b>{name}</b>" in page for name in wr.FIELDS) and "沒有成交夠多的預測市場可以參考" in page
    assert "這週有 4 天出現相關報導，最近一則是12/25「眾院通過晶片管制法案第 3 天」（中央社）。接下來 1/10：中國暫停稀土管制到期。" in page
    assert left == [{"key": "export", "written": "2026-12-27", "due": "2027-01-11"}] and "1/11 對答案" in page


def test_no_risk_when_the_news_or_the_numbers_are_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(_Archive, "rows", [])
    assert _section(tmp_path, _data(), monkeypatch=monkeypatch) == ("", [])
    assert wr.build("ai_credit", {}, [], dt.date(2027, 1, 29), "x") == {} and wr.render({}) == ""


@pytest.mark.parametrize("low, said", [(85.0, "費半碰到當時寫的門檻"), (100.0, "費半沒有碰到當時寫的門檻")])
def test_an_expired_risk_is_answered_with_the_numbers(low, said):
    data, row = _data(low), {"key": "export", "written": "2026-12-13", "due": "2026-12-24"}
    lines, left = wr.settle([row], data, SUNDAY)
    assert left == [] and said in lines[0] and "12/13 說的風險" in lines[0]
    waiting = {"key": "export", "written": "2026-12-20", "due": "2027-01-03"}
    assert wr.settle([waiting, "壞資料", {"key": "export"}], data, SUNDAY) == ([], [waiting])


def test_a_miss_is_only_declared_when_prices_reach_the_due_date():
    row = {"key": "export", "written": "2026-12-06", "due": "2026-12-24"}
    data = _data()
    data["SOX"] = data["SOX"][:-4]                                    # 行情只到 12/20
    assert wr.settle([row], data, SUNDAY) == ([], [row])
    data["SOX"][-1] = (data["SOX"][-1][0], 85.0)                      # 已經碰過就不必等
    assert "費半碰到當時寫的門檻" in wr.settle([row], data, SUNDAY)[0][0]


def test_a_risk_without_news_does_not_hide_one_that_has_it():
    days = {"ai_credit": {dt.date(2026, 12, 22 + n): ("題", "社") for n in range(4)}}
    assert wr.pick(days, {"export": 3.0}, {"export": {"date": SUNDAY}}) == "ai_credit" and wr.pick({}, {"export": 3.0}, {}) == ""


# ---------- 五面向與接線 ----------

def test_facets_rank_within_one_year_and_skip_missing_series():
    data = {"VIX": _days(300, lambda i: 40 - i / 10), "HY": _days(300, lambda i: 2 + i / 200), "2Y": _days(3, lambda i: 4.0)}
    names = {name: [r[0] for r in rows] for name, rows in mb.facets(data)}
    assert names == {"資金": ["高收益債利差"], "風險偏好": ["VIX"]} and mb.rank(data["HY"]) == 100
    page = mb.render(data)
    assert "<h2>總經五面向</h2>" in page and "3.50%" in page and mb.render({}) == ""


def _add(monkeypatch, tmp_path, today, html="<h2>一週總覽</h2>甲<h2>這週改變看法的三件事</h2>乙<h2>本週成績單</h2>丙"):
    monkeypatch.setattr(wo.priced_in, "load", lambda *a: [("1/27 聯準會", "期貨押升一碼約 83%", "不升息才算意外")])
    monkeypatch.setattr(wo.week_risk, "section", lambda *a: ("<h2>本週最重要的一個風險</h2>", [{"key": "export"}]))
    monkeypatch.setattr(wo.week_review, "open_archive", lambda *a: _Archive)
    monkeypatch.setattr(wo.macro_board, "fetch", lambda *a, **k: {"HY": _days(300, lambda i: 2 + i / 200)})
    return wo.add(html, None, None, _data(), [], dt.datetime.combine(today, dt.time(6)), tmp_path, tmp_path / "week_risk.json")


def test_the_sections_sit_right_before_the_scorecard(monkeypatch, tmp_path):
    page, left = _add(monkeypatch, tmp_path, dt.date(2027, 1, 3))
    order = [page.index(x) for x in ("這週改變看法的三件事", "市場已經押多少", "本週最重要的一個風險", "總經五面向", "本週成績單")]
    assert order == sorted(order) and left == [{"key": "export"}] and wo.has_fed(page)
    assert "總經五面向" not in _add(monkeypatch, tmp_path, dt.date(2027, 1, 10))[0]
    assert "市場已經押多少" in _add(monkeypatch, tmp_path, dt.date(2027, 1, 10), "")[0]          # 回顧寫不出來時仍在


def test_one_broken_section_does_not_stop_the_others(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(wo, "week_risk", None)
    monkeypatch.setattr(wo.priced_in, "load", lambda *a: [("1/27 聯準會", "甲", "乙")])
    page, left = wo.add("", None, None, {}, [], dt.datetime(2027, 1, 10, 6), tmp_path, tmp_path / "x.json")
    assert "市場已經押多少" in page and left is None and "week_outlook_risk" in capsys.readouterr().out
    wo.save(tmp_path / "x.json", None, lambda *a: 1 / 0)                                          # 沒算出來就不動帳本


def test_the_prediction_market_table_drops_only_the_three_meetings():
    rows = [{"label": "Fed 2027年1月決議"}, {"label": "2028 美國總統大選執政黨"}, {"label": "2027 全年升息次數"}]
    assert [r["label"] for r in wo.without_fed(rows)] == ["2028 美國總統大選執政黨", "2027 全年升息次數"]
    assert not wo.has_fed("<h2>市場已經押多少</h2><b>1/14 台積電法說</b><h2>本週回顧</h2><b>聯準會</b>")


def test_an_unreadable_ledger_is_never_overwritten(monkeypatch, tmp_path, capsys):
    path = tmp_path / "week_risk.json"
    assert wr.load_open(path) == []
    wo.save(path, [{"key": "export"}], lambda p, text: p.write_text(text, encoding="utf-8"))
    assert json.loads(path.read_text(encoding="utf-8")) == wr.load_open(path) == [{"key": "export"}]
    monkeypatch.setattr(wo.priced_in, "load", lambda *a: [])
    monkeypatch.setattr(wo.week_review, "open_archive", lambda *a: _Archive)
    for broken in ("{", '{"key": 1}'):
        path.write_text(broken, encoding="utf-8")
        page, left = wo.add("", None, None, _data(), [], dt.datetime(2027, 1, 10, 6), tmp_path, path)
        wo.save(path, left, lambda *a: 1 / 0)
        assert page == "" and left is None and path.read_text(encoding="utf-8") == broken and "week_outlook_risk" in capsys.readouterr().out
