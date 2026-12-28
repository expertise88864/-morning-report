"""信裡的圖(2026-12-28 使用者看過整封樣張後同意):資料要對、缺資料就不放、不動文字、不把信撐過大小。"""
import datetime as dt
import json
import re

import pytest

import mail_figures as mf
import mail_tables
import outlook_2027
import podcast_stance
import report_polish as polish
import weather_card
from email_inline import dump, parse
from tests.test_mail_design_1228 import _mail, _words

DAY = dt.date(2026, 12, 28)


@pytest.fixture(autouse=True)
def _clean():
    mf._KEPT.clear()
    yield
    mf._KEPT.clear()


def _page(body: str, day: str = "2026-12-28 (Mon)"):
    """排好版的信:信頭、內容。"""
    root = parse(f"<table><tr><td lang=zh-Hant-TW><div>{day}</div>{body}</td></tr></table>")
    return root, root.all("td")[0]


def _place(body: str, only: str, **data):
    root, cell = _page(body)
    before = cell.text()
    shown = mf.place(root, cell, {"today": DAY, **data})
    return dump(root), only in shown, before


def _text(html: str) -> str:
    return re.sub(r"<[^>]+>", "|", html)


# ---------- 天氣 ----------

def _weather(place):
    """天氣那一塊排好版的樣子。"""
    box = parse(weather_card.render([place], [], [], "", "長袖加外套。", "", lambda url: url))
    return "".join(dump(k) for k in mail_tables.weather([box.tags()[0]]))


def _week(highs, lows, rain):
    days = [{"date": (DAY + dt.timedelta(days=i)).isoformat(), "wd": "一二三四五六日"[(DAY + dt.timedelta(days=i)).weekday()], "t_max": h, "t_min": lo, "rain_prob": r}
            for i, (h, lo, r) in enumerate(zip(highs, lows, rain))]
    return {"name": "彰化市", "t_min": lows[0], "t_max": highs[0], "label": "晴", "rain_prob": rain[0], "week": days}


COLD = _week([21, 22, 24, 27, 20, 19, 21, 22], [11, 15, 16, 15, 13, 13, 12, 12], [15, 56, 16, 10, 2, 21, None, 3])


def test_weekly_weather_adds_the_lows_and_says_what_changes():
    page, shown, _ = _place(_weather(COLD), "weather", weather=[COLD])
    assert shown and "週五變冷：最高 20 度、最低 13 度；週二可能下雨" in page
    assert "白天高溫" not in page and "長袖加外套" in page and "11–21°" in page
    bars = re.findall(r">(\d+)<div style=\"width:14px;height:(\d+)px;[^>]*></div>(\d+)<", page)
    assert [(int(h), int(low)) for h, _, low in bars] == list(zip([22, 24, 27, 20, 19, 21, 22], [15, 16, 15, 13, 13, 12, 12]))
    assert int(bars[2][1]) > int(bars[4][1])                                  # 溫差大的那一條比較長
    assert ">–</td>" in page                                                  # 沒有降雨機率的那一天寫「–」


@pytest.mark.parametrize("highs, lows, rain, said", [
    ([34] * 8, [26] * 8, [80] * 8, "週二最熱，最高 34 度；幾乎天天可能下雨"),
    ([25] * 8, [20] * 8, [10] * 8, "未來一週 20 到 25 度"),
    ([20] * 8, [14, 14, 9, 14, 14, 14, 14, 14], [0] * 8, "週三最冷，最低 9 度")])
def test_weather_title_follows_the_numbers(highs, lows, rain, said):
    assert mf._week_title(mf.week_days([_week(highs, lows, rain)])) == said


def test_weather_keeps_the_old_table_when_a_low_is_missing():
    broken = {**COLD, "week": [{k: v for k, v in d.items() if k != "t_min"} if i == 3 else d for i, d in enumerate(COLD["week"])]}
    page, shown, _ = _place(_weather(broken), "weather", weather=[broken])
    assert not shown and "白天高溫" in page


# ---------- 大漲後隔天 ----------

def _history(moves):
    """連續平日的收盤;`moves` 是每天漲跌 %。"""
    day, close, out = dt.date(2026, 5, 4), 100.0, []
    for move in [0, *moves]:
        close *= 1 + move / 100
        out.append({"target_session_date": day.isoformat(), "actual_taiex_prev_close": close})
        day += dt.timedelta(days=3 if day.weekday() == 4 else 1)
    return out


def test_every_outcome_after_a_big_move_is_one_bar():
    history = _history([x for i in range(20) for x in (2.5, 1.0 if i % 4 else -1.5)])
    said = "以上共 20 次，隔天上漲 15 次"
    page, shown, before = _place(f"<h2>今天的判斷</h2><div><h3>1. 甲</h3><p>歷史對照　{said}。</p><div>看錯的條件</div></div>", "after", history=history, pct=2.06)
    assert shown and "大漲後隔天，20 次有 15 次續漲" in page
    assert "沒漲 5 次，最差 −1.5%" in page and "漲 15 次，最好 +1.0%" in page
    assert page.count("background:#b4232a></div>") == 15 and page.count("background:#1c7a4a></div>") == 5
    assert page.index(said) < page.index("大漲後隔天") < page.index("看錯的條件")


@pytest.mark.parametrize("next_day, title", [(1.0, "大跌後隔天，16 次有 16 次反彈"), (-0.5, "大跌後隔天，16 次有 16 次續跌")])
def test_title_after_a_fall(next_day, title):
    history = _history([x for _ in range(16) for x in (-2.5, next_day)])
    page, shown, _ = _place("<h2>今天的判斷</h2><div><p>以上共 16 次</p></div>", "after", history=history, pct=-2.4)
    assert shown and title in page


def test_no_outcome_chart_without_the_sentence_or_enough_samples():
    history = _history([x for _ in range(20) for x in (2.5, 1.0)])
    assert not _place("<h2>今天的判斷</h2><div><p>沒有歷史對照</p></div>", "after", history=history, pct=2.06)[1]
    assert not _place("<h2>今天的判斷</h2><div><p>以上共 20 次</p></div>", "after", history=history[:10], pct=2.06)[1]


# ---------- 月曆 ----------

def _dates(*rows):
    body = "".join(f"<tr><td>{f'<b>{when}</b>' if when else ''}<div>16:00</div></td><td>{what}<div>說明</div></td></tr>" for when, what in rows)
    return f"<h2>接下來的日子</h2><div>未來三週</div><table><tr><th>日期、時間</th><th>事件</th></tr>{body}</table>"


def test_calendar_shows_short_names_on_the_right_day():
    page, shown, _ = _place(_dates(("12/28（一）", "台灣景氣燈號"), ("1/1（五）", "台股與美股休市（中華民國開國紀念日）"), ("1/8（五）", "台灣消費者物價指數（CPI）"), ("", "美國非農就業與失業率"),
                                   ("1/10（日）", "中國暫停稀土管制到期"), ("1/14（四）", "台積電法說會"), ("1/15（五）", "川普須決定是否簽署某法案")), "calendar")
    figure = page[:page.index("未來三週")]
    assert shown and "1/8 事情最多；1/1 休市" in figure
    cells = {m[0]: re.sub("<[^>]+>", " ", m[1]).split() for m in re.findall(r"<td[^>]*><(?:span|b) style=color:#\w+>([^<]+)</(?:span|b)>(.*?)</td>", figure)}
    assert cells["今天"] == ["景氣燈號"] and cells["8"] == ["台灣", "CPI", "美國非農"] and cells["14"] == ["台積法說"] and cells["15"] == ["見下表"]
    assert "1/10（日）" in figure and "<b>稀土管制</b>" in figure                 # 週末有事才多一列
    assert "1/9（六）" not in figure and page.count("美國非農就業與失業率") == 1


def test_the_busiest_day_is_the_one_with_the_most_events():
    """外審 PR #144:原本先比大事的件數,兩件大事會贏過三件事。"""
    day, other = dt.date(2027, 1, 5), dt.date(2027, 1, 8)
    found = {day: [("美國職缺", False), ("美國零售", False), ("台灣出口", False)], other: [("台灣 CPI", True), ("美國非農", True)]}
    assert mf._date_title(found, [day, other]) == "1/5 事情最多"


def test_calendar_marks_every_day_of_a_long_holiday_and_the_next_year():
    found = mf.events([("12/31（四）到 1/4（一）", "台股休市（連假）")], DAY)
    assert sorted(found) == [dt.date(2026, 12, 31) + dt.timedelta(days=i) for i in range(5)]


def test_calendar_starts_next_monday_on_sunday():
    root, cell = _page(_dates(*((f"1/{d}（一）", "台灣採購經理人指數（PMI）") for d in (4, 5, 6, 7))), "2027-01-03 (Sun)")
    assert "calendar" in mf.place(root, cell, {"today": dt.date(2027, 1, 3)})
    assert "今天" not in _text(dump(root)) and "1/4" in cell.text()


# ---------- 行情表底色、法人 ----------

MARKET = ("<h2>市場數字</h2><p>12/24 全市場法人：外資買超 253 億元、投信賣超 50 億元、自營商買超 21 億元。</p>{more}<table><tr><th>漲跌單位：%</th><th>收盤</th><th>1 日</th><th>5 日</th><th>今年</th></tr>"
          "<tr><td colspan=5>股市</td></tr><tr><td align=left>S&amp;P 500</td><td>7,431</td><td><b>+0.7</b></td><td>+3.3</td><td>+8.6</td></tr>"
          "<tr><td align=left>美債10年期<div>12/24</div></td><td>5.03%</td><td><b>0bp</b></td><td>−30bp</td><td>+86bp</td></tr></table><div>利率的變化以 bp 表示</div>")


def test_only_moves_that_are_large_for_that_market_are_tinted():
    calm = [(f"d{i}", 100 * 1.001 ** (i % 2) * 1.0) for i in range(260)]           # 平常一天約 0.1%
    rates = [(f"d{i}", 4 + .5 * (i % 7 == 0)) for i in range(260)]                  # 平常就常動 50bp
    page, shown, _ = _place(MARKET.format(more=""), "heat", markets={"GSPC": calm, "10Y": rates})
    assert shown and page.count("background:#fbe1e2") == 2 and "background:#e2f1e8" not in page
    assert "有底色的，和自己過去一年比算是大漲跌（前兩成）。利率的變化" in page
    steady = [(f"d{i}", 4 + .01 * (i % 2)) for i in range(260)]                      # 平常只動 1bp:跌 30bp 就算大
    page, _, _ = _place(MARKET.format(more="").replace("利率的變化", "其他"), "heat", markets={"10Y": steady})
    assert page.count("background:#e2f1e8") == 1 and "background:#fbe1e2" not in page and "有底色的，和自己過去一年比" in page
    page, shown, _ = _place(MARKET.format(more=""), "heat", markets={"GSPC": calm[:150]})
    assert not shown and "background:#fbe1e2" not in page                             # 不到一年不判斷


FLOWS = {"flows": {"date": "2026-12-24", "外資": 253.0, "投信": -50.0, "自營商": 21.0}}


def test_flows_draw_the_official_numbers_on_one_scale():
    page, shown, _ = _place(MARKET.format(more=""), "flows", facts=FLOWS)
    assert shown and "外資買超 253 億，投信賣超 50 億" in page and "扣掉" not in page
    bars = [tuple(map(int, m)) for m in re.findall(r"margin-left:(\d+)%;width:(\d+)%;height:16px", page)]
    assert bars == [(17, 83), (0, 17), (17, 7)]                                       # 同一條零線、同一把尺


@pytest.mark.parametrize("pair, title", [({"外資": 227.0, "投信": -239.0}, "外資買超 253 億，扣掉對作後約剩 26 億"),
                                         ({"外資": 300.0, "投信": -310.0}, "外資買超 253 億，扣掉對作後約賣超 47 億"),
                                         ({"外資": -100.0, "投信": 110.0}, "外資買超 253 億，扣掉對作後約買超 353 億")])
def test_offsetting_trades_are_drawn_separately(pair, title):
    page, shown, _ = _place(MARKET.format(more="<p>其中 13 檔；扣掉後外資約買超 26 億元。</p>"), "flows", facts={**FLOWS, "offsets": {"n": 13, **pair}})
    assert shown and title in page and "等量對作的 13 檔（約）" in page
    assert page.index("扣掉後外資約買超 26 億元") < page.index(title) < page.index("漲跌單位")


# ---------- 升息機率 ----------

URL = "https://polymarket.com/event/fed-decision-in-january"
FED = (f'<h2>預測市場觀點</h2><table><tr><th>Fed 決議<br>2027 年</th><th>利率<br>不變</th><th>升息<br>1碼</th></tr>'
       f'<tr><td><a href="{URL}">1月</a></td><td>7.5%</td><td><b>91.5%</b></td></tr></table>')


def _odds(values, other=7.5):
    return {"days": {(DAY - dt.timedelta(days=7 * (len(values) - 1 - i))).isoformat(): {URL: {"a": other, "b": v}} for i, v in enumerate(values) if v is not None}}


def test_weekly_odds_use_the_same_outcome_as_the_table():
    page, shown, _ = _place(FED, "odds", odds=_odds([54, 54.2, 78, 86, 91.5]))
    assert shown and "1月升息 1 碼的機率，4 週從 54% 到 92%" in page
    assert re.findall(r"<b>(\d+)%</b><div style=height:(\d+)px", page) == [("54", "45"), ("54", "46"), ("78", "66"), ("86", "72"), ("92", "77")]
    assert re.findall(r"<td>(\d+/\d+|今天)</td>", page) == ["11/30", "12/7", "12/14", "12/21", "今天"]


@pytest.mark.parametrize("odds", [_odds([90, 90.5, 91, 91, 91.5])])
def test_flat_odds_are_not_called_a_move(odds):
    assert "1月升息 1 碼的機率，4 週來都在 92% 上下" in _place(FED, "odds", odds=odds)[0]


def test_a_swing_that_ends_where_it_began_is_not_called_flat():
    """外審 PR #144。"""
    assert "1月升息 1 碼的機率 92%，4 週內最低 55%、最高 92%" in _place(FED, "odds", odds=_odds([91, 55, 60, 85, 91.5]))[0]


@pytest.mark.parametrize("odds", [{}, _odds([None, 60, 70, 80, 91.5]), _odds([54, None, None, 80, 91.5]), _odds([54, 60, 70, 80, 90]), _odds([54, 60, 70, 80, 91.5], other=91.5)])
def test_no_odds_chart_when_history_is_short_or_does_not_match(odds):
    assert not _place(FED, "odds", odds=odds)[1]


# ---------- 輪動、週日兩張 ----------

def test_rotation_bars_follow_the_sector_moves():
    body = ("<h2>台股波段觀察名單</h2><h4>近 5 日資金輪動</h4><div>各類股中位漲幅</div><table><tr><th>類股</th><th>5 日</th><th>檔數</th><th>占比</th></tr><tr><td colspan=4>▲ 比大盤強</td></tr>"
            "<tr><td><b>電子通路業</b></td><td><b>+12.0%</b></td><td>2/3</td><td>1.9%</td></tr><tr><td><b>半導體業</b></td><td><b>−6.0%</b></td><td>5/19</td><td>27.7%</td></tr></table>")
    page, shown, _ = _place(body, "rotation")
    assert shown and re.findall(r"width:(\d+)%;height:8px;background:(#\w+)", page) == [("100", "#b4232a"), ("50", "#1c7a4a")]


def test_outlook_ranges_keep_every_word_of_the_table():
    body = outlook_2027.render(outlook_2027.DAY)
    page, shown, before = _place(body, "outlook", markets={"TAIEX": [("2026-12-31", 38040.0)]})
    assert shown and "7 家有 6 家估的低點，比現在還低" in page and "12/31 收盤 38,040" in page
    for row in outlook_2027.HOUSES:
        assert all(part in _text(page) for part in row)
    assert not _place(body, "outlook")[1]


def _said(day, name, code, direction):
    quote = "這一段是逐字稿裡的原句內容"
    return {"published": f"{day} Dec 2026 08:00:00 +0800", "digest": {"tickers": [{"name": name, "code": code, "direction": direction, "stance_basis": "investment_view",
            "direction_evidence": {"version": 1, "status": "attributed", "quote": quote, "direction": direction}}]}}


def test_podcast_views_count_each_show_once_with_its_latest_word():
    digest = {"a": {"name": "游庭皓的財經皓角", "episodes": [_said("Wed, 16", "Nvidia", "NVDA", "bearish"), _said("Wed, 23", "輝達（NVIDIA）", "NVDA", "neutral")]},
              "b": {"name": "All-In Podcast", "episodes": [_said("Thu, 24", "NVIDIA", None, "bullish")]},
              "c": {"name": "股癌", "episodes": [_said("Sat, 26", "台積電ADR", "TSM", "bullish"), _said("Tue, 01", "輝達", "NVDA", "bearish")]},
              "d": {"name": "M觀點", "episodes": [_said("Mon, 21", "台積電", "2330", "bearish"), _said("Mon, 21", "只有一個節目提到", "9999", "bullish")]}}
    rows, shows = podcast_stance.consensus(digest, DAY)
    assert rows == [("台積電", ["股癌"], [], ["M觀點"]), ("輝達", ["All-In"], ["財經皓角"], [])] and shows == 4


def test_podcast_dates_are_read_in_taipei_time_and_in_both_formats():
    """外審 PR #144:原本不認得 ISO 格式,也沒有換成台北時間。"""
    def show(stamp):
        return {"name": stamp, "episodes": [{**_said("Mon, 21", "台積電", "2330", "bullish"), "published": stamp}]}
    stamps = ("2026-12-27T20:00:00Z", "Sun, 27 Dec 2026 20:00:00 GMT", "2026-12-14T15:00:00+00:00", "2026-12-14T17:00:00+00:00", "2026-12-28T17:00:00Z")
    rows, shows = podcast_stance.consensus({str(i): show(s) for i, s in enumerate(stamps)}, DAY)
    assert shows == 3 and set(rows[0][1]) == {stamps[0], stamps[1], stamps[3]}         # 12/14 17:00 UTC 是台北 12/15,在 14 天內


def test_podcast_views_only_on_sunday():
    rows = [("輝達", ["甲", "乙"], ["丙"], []), ("台積電", ["甲"], [], ["乙"]), ("<b>某公司", ["甲"], ["乙"], [])]
    for day, wanted in ((dt.date(2027, 1, 3), True), (DAY, False)):
        root, cell = _page("<h2>Podcast 重點</h2><div>※ 以下是主持人說法的摘要</div><div>股癌</div>", str(day))
        assert ("views" in mf.place(root, cell, {"today": day, "views": (rows, 11)})) is wanted
    root, cell = _page("<h2>Podcast 重點</h2><div>※ 說明</div><div>股癌</div>", "2027-01-03")
    mf.place(root, cell, {"today": dt.date(2027, 1, 3), "views": (rows, 11)})
    page = dump(root)
    assert "輝達：2 個節目看多，沒有人看空" in page and "&lt;b&gt;某公司" in page and "近 14 天 11 個節目" in page


# ---------- 放進整封信 ----------

def _quotes():
    return {"HISTORY": _history([x for _ in range(20) for x in (2.5, 1.0)]), "TAIEX_SESSION_PCT": 2.06, "MARKET_FACTS": FLOWS,
            "MARKET_HISTORY": {"TAIEX": [(f"d{i}", 100 * 1.001 ** (i % 2)) for i in range(260)]}}


def test_the_mail_gets_figures_only_when_it_is_sent_and_no_word_is_lost(tmp_path):
    plain = polish.display_pass(_mail())
    mf.remember(_quotes(), "2026-12-28 (Mon)", tmp_path / "missing.json")
    page = polish.display_pass(_mail())
    assert "有底色的，和自己過去一年比" in page and "data-chart" not in page
    for word in re.findall(r"[^|]{4,}", _text(plain)):
        assert re.sub(r"\s", "", word) in _words(page)


def test_an_old_mail_never_gets_todays_figures():
    mf.remember(_quotes(), "2026-12-29 (Tue)")
    assert "有底色的" not in polish.display_pass(_mail())


def test_a_broken_figure_is_undone_and_the_rest_still_go_in(monkeypatch, capsys):
    def broken(cell, data):
        cell.kids.clear()
        raise KeyError("x")
    monkeypatch.setattr(mf, "FIGURES", (("bad", broken), ("flows", mf.flows)))
    page, shown, _ = _place(MARKET.format(more=""), "flows", facts=FLOWS)
    assert shown and "S&amp;P 500" in page and "bad 沒有放:KeyError" in capsys.readouterr().out


def test_figures_give_way_when_the_mail_is_too_big(monkeypatch, capsys):
    root, cell = _page(MARKET.format(more=""))
    before = dump(root)
    monkeypatch.setattr(mf, "LIMIT", len(before.encode()) + 200)
    assert mf.place(root, cell, {"today": DAY, "facts": FLOWS}) == [] and dump(root) == before
    assert "flows 沒有放:信太大" in capsys.readouterr().out


def test_remember_survives_bad_input(tmp_path):
    bad = tmp_path / "odds.json"
    bad.write_text("{", encoding="utf-8")
    mf.remember({}, "2026-12-28", bad)
    assert mf._KEPT["odds"] == {}
    mf.remember({}, "沒有日期")
    assert mf._KEPT == {}
    (tmp_path / "p.json").write_text(json.dumps({"a": {"name": "甲", "episodes": "壞"}, "b": 3}), encoding="utf-8")
    mf.remember({}, "2026-12-27", podcasts=tmp_path / "p.json")
    assert mf._KEPT["views"] == ([], 0)


def test_a_broken_podcast_file_does_not_take_the_other_charts_away(monkeypatch, tmp_path):
    """外審 PR #144。"""
    broken = {"a": {"name": "甲", "episodes": [{"published": "Sun, 27 Dec 2026 08:00:00 +0800", "digest": "壞"}]}}
    (tmp_path / "p.json").write_text(json.dumps(broken), encoding="utf-8")
    mf.remember({"WEATHER": [COLD]}, "2026-12-27", podcasts=tmp_path / "p.json")
    assert mf._KEPT["weather"] == [COLD] and mf._KEPT["views"] == ([], 1)

    def fails(*a):
        raise KeyError("x")
    monkeypatch.setattr(mf, "consensus", fails)
    mf.remember({"WEATHER": [COLD]}, "2026-12-27", podcasts=tmp_path / "p.json")
    assert mf._KEPT["weather"] == [COLD] and "views" not in mf._KEPT


def test_the_limit_holds_for_the_page_that_is_really_sent(monkeypatch):
    """外審 PR #144:原本放完圖之後才補最外層的樣式,量到的比寄出的小。"""
    mf.remember(_quotes(), "2026-12-28 (Mon)")
    sizes, real = [], mf.size
    monkeypatch.setattr(mf, "size", lambda root: sizes.append(real(root)) or sizes[-1])
    page = polish.display_pass(_mail())
    assert "有底色的，和自己過去一年比" in page and len(page.encode()) <= sizes[-1]
    monkeypatch.setattr(mf, "LIMIT", sizes[-1] - 1)
    assert len(polish.display_pass(_mail()).encode()) <= mf.LIMIT


def test_the_weekday_mail_hands_over_its_data_without_drawing(monkeypatch):
    import morning_report as mr
    from tests.test_markdown import _full_quotes
    quotes = {**_full_quotes(), "WEATHER": [COLD], "MARKET_FACTS": FLOWS, "HISTORY": _history([1.0] * 5)}
    html = mr.render_html(quotes, {"error": "x"}, {"error": "x"}, "x", "2026-12-28 (Mon)", "每日報")
    assert mf._KEPT["today"] == DAY and mf._KEPT["weather"] == [COLD] and mf._KEPT["facts"] == FLOWS and "views" not in mf._KEPT
    assert "條頂是高溫" not in html and "條頂是高溫" in polish.display_pass(html)      # 存檔的那份不含圖,寄出的才有
