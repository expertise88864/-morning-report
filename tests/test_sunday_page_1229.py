"""週日的「一週總覽」、新順序與寄出前核對(2026-12-28 使用者看過整封樣張同意)。全部離線。"""
import datetime as dt
import pathlib
import re

import morning_report as mr
import mail_design
import mail_figures
import period_card
import pytest
import sunday_page as sp
import week_checks as wc
import week_data as wd
import week_figures as wf
import week_overview as wo
import week_themes

SUNDAY = dt.date(2026, 12, 27)
MONDAY = dt.date(2026, 12, 21)
NOW = dt.datetime(2026, 12, 27, 6, 30, tzinfo=dt.timezone(dt.timedelta(hours=8)))
OFF = {"2026-12-25", "2027-01-01"}
TAIEX = {"2026-12-17": (38267.23, 7000e8, 1400.71), "2026-12-18": (38437.38, 10000e8, 170.15), "2026-12-21": (39520.69, 7500e8, 1083.31),
         "2026-12-22": (38667.49, 7300e8, -853.20), "2026-12-23": (37271.13, 7300e8, -1396.36), "2026-12-24": (38040.02, 5900e8, 768.89)}


def _text(page):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


def _closed(day):
    return str(day) in OFF


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(wd.tw_holidays, "CLOSED", frozenset(OFF))
    monkeypatch.setattr(period_card, "_SEEN", {})
    sp._NOW.clear()
    yield
    sp._NOW.clear()


# ---------- 證交所資料 ----------
class Reply:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def _roc(day):
    return f"{int(day[:4]) - 1911}/{day[5:7]}/{day[8:]}"


def _exchange(rows=TAIEX, broken=()):
    """假的證交所:只有每日成交、融資與櫃買有資料,其餘端點都壞掉。"""
    asked = []

    def get(url, params=None, **_):
        asked.append(url)
        params = params or {}
        if any(b in url for b in broken):
            raise OSError("307")
        if url == wd.DAILY:
            month = f"{params['date'][:4]}-{params['date'][4:6]}"
            data = [[_roc(d), "0", f"{v[1]:,.0f}", "0", f"{v[0]:,.2f}", f"{v[2]:,.2f}"] for d, v in rows.items() if d.startswith(month)]
            return Reply({"stat": "OK", "data": data} if data else {"stat": "很抱歉，沒有符合條件的資料!"})
        if url == wd.MARGIN:
            amount = {"20261224": "400,000,000", "20261218": "401,600,000"}[params["date"]]
            return Reply({"stat": "OK", "date": params["date"], "tables": [{"data": [["融資金額(仟元)", "0", "0", "0", "0", amount]]}]})
        if url == wd.index_drivers.TPEX:
            return Reply([{"Date": "20261218", "Close": "300.0"}, {"Date": "20261224", "Close": "291.0"}])
        raise OSError("down")
    get.asked = asked
    return get


def test_the_official_days_decide_the_week_and_broken_parts_are_left_out():
    naps = []
    got = wd.load(_exchange(), SUNDAY, naps.append)
    assert (got["base"], got["last"], list(got["days"])) == ("2026-12-18", "2026-12-24", ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"])
    assert got["margin"] == [-16.0, None] and got["otc"][0] == pytest.approx(-3.0) and got["otc"][1] is None
    assert got["flow"] == {} and "move" not in got and "swap" not in got
    assert naps.count(wd.WAIT) == wd.RETRIES and set(naps) == {wd.PAUSE, wd.WAIT}      # 每次之間都要停,證交所會擋;補抓有上限


def test_half_a_week_of_official_days_is_not_used(monkeypatch):
    """跨月的那一週,第二個月沒抓到就分不出是休市還是缺資料。"""
    monkeypatch.setattr(wd.tw_holidays, "CLOSED", frozenset())
    assert wd.load(_exchange(), dt.date(2027, 1, 3), lambda s: None) == {}


def test_a_refused_request_is_asked_once_more(monkeypatch):
    monkeypatch.setattr(wd, "RETRIES", 20)
    get, failed = _exchange(), []

    def flaky(url, params=None, **k):
        if url == wd.MARGIN and not failed:
            failed.append(url)
            raise ValueError("307")
        return get(url, params=params, **k)
    assert wd.load(flaky, SUNDAY, lambda s: None)["margin"] == [-16.0, None] and failed


def test_a_changed_format_only_drops_its_own_part(capsys):
    assert wd._tried("swap", wd.swaps, [["1", "股"]], {"1": 1.0}) == {} and "week_data_swap:IndexError" in capsys.readouterr().err


def test_a_month_that_has_not_opened_is_not_asked():
    get, months = _exchange(), []
    wd.load(lambda url, params=None, **k: (months.append(params["date"]) if url == wd.DAILY else None, get(url, params=params, **k))[1], dt.date(2027, 1, 3), lambda s: None)
    assert set(months) == {"20261201"}


def test_no_official_days_or_days_that_do_not_add_up_give_nothing():
    assert wd.load(_exchange(broken=("FMTQIK",)), SUNDAY, lambda s: None) == {}
    wrong = TAIEX | {"2026-12-22": (38667.49, 1e11, -800.0)}
    assert wd.load(_exchange(wrong), SUNDAY, lambda s: None) == {}


def test_a_typhoon_day_is_closed_even_when_the_calendar_says_open():
    stormy = {k: v for k, v in TAIEX.items() if k != "2026-12-22"} | {"2026-12-23": (37271.13, 7300e8, -2249.56)}
    got = wd.load(_exchange(stormy), SUNDAY, lambda s: None)
    assert wd.shut(got, dt.date(2026, 12, 22)) and not wd.shut(got, dt.date(2026, 12, 23))
    friday = {k: v for k, v in TAIEX.items() if k != "2026-12-24"}             # 最後一天臨時停市
    got = wd.load(_exchange(friday), SUNDAY, lambda s: None)
    assert wd.shut(got, dt.date(2026, 12, 24)) and got["last"] == "2026-12-23"
    assert wo.Overview(_closes(), got, [], SUNDAY, _closed).stocks[0]["last"] == "2026-12-23"
    assert not wd.shut({}, dt.date(2026, 12, 22)) and wd.shut({}, dt.date(2026, 12, 25))


def _companies(n=900):
    return [{"公司代號": "2330", "產業別": "24", "已發行普通股數或TDR原股發行股數": "1000"}] + [
        {"公司代號": str(3000 + i), "產業別": "28" if i % 2 else "17", "已發行普通股數或TDR原股發行股數": "1"} for i in range(n)]


def test_sector_points_add_up_to_the_index_or_are_not_used(capsys):
    before = {c["公司代號"]: 100.0 for c in _companies()}
    after = before | {"2330": 110.0} | {str(3000 + i): 90.0 for i in range(1, 900, 2)}
    total = 1900 * 100
    end = 1000 * (1 + (1000 * 10 - 450 * 10) / total)
    got = wd.contribution(_companies(), before, after, 1000.0, end)
    points = {name: p for name, p, *_ in got["sectors"]}
    assert sum(points.values()) == pytest.approx(end - 1000) and points["半導體"] == pytest.approx(got["tsmc"]) and (got["up"], got["down"]) == (1, 450)
    assert wd.contribution(_companies(), before, after, 1000.0, end + 20) == {} and "對不上" in capsys.readouterr().out
    assert wd.contribution(_companies(100), before, after, 1000.0, end) == {}


def test_foreign_buying_that_mirrors_the_trusts_is_called_a_swap():
    def row(code, foreign, trust):
        return [code, f"股{code} ", "0", "0", str(foreign), "0", "0", "0", "0", "0", str(trust)]
    close = {str(i): 100.0 for i in range(1, 8)}
    rows = [row("1", 9e8, -9e8), row("2", 8e8, -8e8), row("3", 7e8, -7e8), row("4", 6e8, 1e8), row("5", 5e8, 0), row("6", -1e8, 0)]
    got = wd.swaps(rows, close)
    assert got["side"] == "買" and got["names"] == ["股1", "股2", "股3"] and got["foreign"] == pytest.approx(2400)
    assert "外資買超不等於看好" in _text(wo.swap(got)) and wd.swaps(rows[2:], close) == {}


# ---------- 總覽 ----------
def _long(end, last, count=300, base=100.0):
    """`count` 個平日,最後一天是 `end`、收 `last`。"""
    day, out = dt.date.fromisoformat(end), []
    while len(out) < count:
        if day.weekday() < 5 and str(day) not in OFF:
            out.append((str(day), base + len(out) % 3))
        day -= dt.timedelta(days=1)
    return sorted(out)[:-1] + [(end, last)]


def _closes():
    closes = {k: _long("2026-12-24", 104.0) for k in ("2330", "0050", "GSPC", "NDX", "SOX", "TSM", "10Y", "WTI", "GOLD")}
    closes["USDTWD"] = [*_long("2026-12-24", 33.0, base=32.0), ("2026-12-26", 40.0)]                # 週六的報價不能當收盤
    closes["TAIEX"] = [r for r in _long("2026-12-24", 1.0, base=38000.0) if r[0] < "2026-12-17"]     # 日線來源漏了整週
    return closes


def _view(week=None, closes=None):
    week = wd.load(_exchange(), SUNDAY, lambda s: None) if week is None else week
    return wo.Overview(closes or _closes(), week, [], SUNDAY, _closed)


def test_official_closes_replace_the_missing_ones():
    view = _view()
    row = next(r for r in view.stocks if r["key"] == "TAIEX")
    assert row["shown"] == "38,040.02" and row["week"] == -1.03 and (row["base"], row["last"]) == ("2026-12-18", "2026-12-24")
    assert next(r for r in view.others if r["key"] == "USDTWD")["shown"] == "33.00"
    assert view.note() == "12/21～12/24，台股、美股各 4 個交易日；12/25 休市"


def test_a_missing_base_day_prints_a_dash_instead_of_using_the_day_before():
    closes = _closes()
    closes["GSPC"] = [r for r in closes["GSPC"] if r[0] != "2026-12-18"]
    view = _view(closes=closes)
    assert next(r for r in view.stocks if r["key"] == "GSPC")["week"] is None
    assert "標普 500：12/24 收 104，一週漲跌沒有資料" in "\n".join(view.facts())
    assert "104<" in dict(view.figures())["股市這一週"] and ">—<" in dict(view.figures())["股市這一週"]      # 換成圖之後那一列還在
    closes["10Y"] = [r for r in closes["10Y"] if r[0] != "2026-12-18"]
    assert "美債 10 年期" in dict(_view(closes=closes).figures())["利率、匯率、油金"]
    closes["GSPC"] = closes["GSPC"][:-1]                                    # 最後一天沒有收盤:整列不寫
    assert not [r for r in _view(closes=closes).stocks if r["key"] == "GSPC"]


def test_the_week_across_new_year_is_measured_in_the_old_year():
    rows = [("2025-12-31", 100.0), *_long("2026-12-31", 160.0, 200, 150.0), ("2027-01-02", 320.0)]
    got = wo.measure(rows, "2026-12-24", "2026-12-31", 2026, False)
    assert got["close"] == 160.0 and got["ytd"] == pytest.approx(60.0)
    view = wo.Overview({"GSPC": rows}, {}, [], dt.date(2027, 1, 3), _closed)
    assert view.label == "2026 年" and "12/28～12/31，台股、美股各 4 個交易日；1/1 休市" == view.note()


def test_the_page_has_every_part_and_the_figures_replace_the_plain_ones():
    view = _view()
    page = view.render("<h3>這週推動市場的事</h3><p>甲</p>")
    text = _text(page)
    for part in ("台股一週跌 1.0%（−397 點）", "12/23（三）−3.6%（−1,396 點）", "每天平均成交", "融資餘額增減 −16 億", "櫃買指數（中小型） −3.0%", "放遠看", "台股收盤後才發生的", "12/28 開盤才會反映"):
        assert part in text
    figures = view.figures()
    assert [n for n, _ in figures] == ["股市這一週", "加權每天的漲跌", "利率、匯率、油金"]
    assert "4 天都漲跌超過 2%，一週合計只跌 1.0%" in figures[1][1] and "休市" in figures[1][1]
    raw = mr.render_weekend_digest_html("2026-12-27 (Sun)", "", "", "", "", "", week_review_html=page)
    mail_figures.forget()
    mail_figures.remember({}, "2026-12-27", week=figures)
    out = mail_design.apply(raw)
    mail_figures.forget()
    assert out.count("加權每天的漲跌幅與點數") == 1 and "12/23（三）−3.6%" not in out and "股市這一週" not in out and "這週推動市場的事" in out
    assert "股市這一週" in mail_design.apply(raw)                             # 沒有圖就留原本的表格


def test_without_official_data_the_prices_still_make_a_page():
    view = _view(week={})
    page = _text(view.render(""))
    assert "一週總覽" in page and "台積電" in page and "每天平均成交" not in page and view.big_days() == []
    assert wo.Overview({}, {}, [], SUNDAY, _closed).render("") == ""


def test_the_size_sentence_compares_with_the_last_year():
    calm = [(str(dt.date(2025, 11, 3) + dt.timedelta(days=7 * w + d)), 100 + (w % 2) * 2 + d * .1) for w in range(59) for d in range(5)]
    before = [r for r in calm if r[0] < "2026-12-21"]
    wild = [("2026-12-21", 110.0), ("2026-12-22", 100.0), ("2026-12-23", 109.0), ("2026-12-24", before[-1][1] + .1)]
    said = wo.size(before + wild, MONDAY)
    assert said.startswith("整週的漲跌幅不大") and "但每天的震盪很大" in said and "異常" not in said
    assert wo.size(before[-60:] + wild, MONDAY) == ""                         # 不到 40 週不比


def test_titles_follow_the_numbers():
    rows = {"sectors": [("半導體", 300.0, 50.0, 2.0), ("航運", -30.0, 2.0, -3.0)], "tsmc": 250.0, "up": 400, "down": 600}
    assert "加權漲 270 點，半導體占 300 點，台積電一檔 250 點" in wf.sectors(rows, 270.0)
    assert "下跌的股票其實比較多：400 檔漲、600 檔跌。指數上漲，主要是半導體拉高。" == wo.breadth(rows, 270.0)
    assert wf._daily_title({"a": (1.0, 10), "b": (.5, 5)}, 100, 115) == "2 天都漲，一週合計漲 15 點"


# ---------- 寄出前核對 ----------
FACTS = ["加權指數：12/24 收 38,040.02，一週 −1.0%，今年 +31.3%", "加權指數一週合計：−397 點", "加權每天：12/22（二）−2.2%（−853 點）；12/23（三）−3.6%（−1,396 點）",
         "費半：12/24 收 9,743，一週 −4.4%，今年 +37.6%", "費半每天（美國日期，台股要隔天才反應）：12/22（二）−4.6%"]


@pytest.mark.parametrize("sentence, bad", [
    ("台股 12/22 跌 853 點，費半當晚跌 4.6%。", ""), ("費半一週跌 8.8%。", "8.8%"), ("台股 12/23 漲 3.6%。", "3.6%"), ("費半跌 12%。", "12%"),
    ("若費半跌破 5%，要小心。", ""), ("台股大跌，主計總處說今年成長率 13.54%。", ""), ("加權指數 5 日平均誤差 1.4%。", ""), ("費半跌 3.1%。", ""), ("加權一週跌 397.36 點。", "")])
def test_market_numbers_must_match_the_program(sentence, bad):
    assert wc.wrong_number(sentence, wc.known_numbers(FACTS), "費半盤中一度跌 3.1%\n台股跌 3.6%\n加權漲 12%") == bad


@pytest.mark.parametrize("said, bad", [("台股漲 9.9%。", "9.9%"), ("費半漲 9.9%。", ""), ("台股跌 8.8%。", ""), ("費半跌 8.8%。", "8.8%"), ("費半漲 7.7%。", "7.7%")])
def test_each_number_in_a_headline_belongs_to_the_nearest_market(said, bad):
    """外審第二輪:同一個標題寫兩個市場,漲跌不可以互相借用;標題看不出方向的也不放行。"""
    assert wc.wrong_number(said, {}, "台股跌 8.8% 費半漲 9.9%\n費半震盪 7.7%") == bad


def test_the_taiwan_dollar_moves_against_the_quote():
    facts = wc.known_numbers(["美元兌台幣：12/25 收 32.94，一週 +0.3%，今年 +4.8%"])
    said = {t: wc.wrong_number(t, facts, "") for t in ("台幣本週貶 0.3%。", "美元兌台幣本週升 0.3%。", "台幣本週升 0.3%。", "台幣收 32.94 元，今年貶 4.8%。")}
    assert [k for k, v in said.items() if v] == ["台幣本週升 0.3%。"]


def test_a_reversed_move_is_caught_even_though_the_prompt_holds_the_number(monkeypatch):
    sp._NOW["view"] = _view()
    prompt = "<UNTRUSTED_SOURCE_DATA>\n  ・費半跌 9.9%\n" + "\n".join(f"  ・{f}" for f in sp.facts()) + "\n</UNTRUSTED_SOURCE_DATA>"
    said = sp.checked("### 改變看法的三件事\n- **甲**：加權 12/23 上漲 3.6%。台股漲 9.9%。加權 12/23 跌 3.6%。", prompt, SUNDAY)
    assert "上漲 3.6%" not in said and "9.9%" not in said and "跌 3.6%" in said


def test_the_usual_day_is_not_zero_when_history_is_short():
    closes = [(str(i), 100.0 * (1.01 if i % 2 else 1)) for i in range(150)]
    assert wf.usual_day(closes) == pytest.approx(1.0, abs=.02) and wf.usual_day(closes[:50]) is None


def test_only_the_wrong_sentence_is_dropped(capsys):
    text = "- **晶片法案**：眾院通過。費半一週跌 8.8%。川普說會簽。\n- **費半跌 9.9%**：整條不要。\n- **只有錯的**：費半跌 8.8%。（來源：鉅亨）"
    assert wc.numbers(text, FACTS, "") == "- **晶片法案**：眾院通過。川普說會簽。" and "對不上" in capsys.readouterr().out


def test_release_weekdays_come_from_the_official_calendar(monkeypatch):
    when = dt.datetime(2026, 12, 23, 21, 30, tzinfo=dt.timezone(dt.timedelta(hours=8)))
    monkeypatch.setattr(wc.econ_dates, "_table", lambda: [("CPI", when)])
    assert wc.releases("週五公布的 CPI 高於預期，週五台股休市。", SUNDAY) == "週三公布的 CPI 高於預期，週五台股休市。"
    assert wc.releases("週五美國公布 CPI；週五美國勞工部發布 12 月 CPI。", SUNDAY) == "週三美國公布 CPI；週三美國勞工部發布 12 月 CPI。"
    same = "週四台股消化昨晚公布的 CPI 後反彈，市場週一等待 CPI 公布。"
    assert wc.releases(same, SUNDAY) == same                                  # 市場反應的日子不改
    assert wc.releases("上週五的 CPI；台灣 CPI 週五公布。", SUNDAY) == "上週五的 CPI；台灣 CPI 週五公布。"


def _archive():
    rows = [{"title": t, "source": s, "published_at": f"{d}T03:00:00+00:00", "evidence_id": f"{i:020d}", "url": ""} for i, (d, s, t) in enumerate((
        ("2026-12-22", "鉅亨網", "美國眾議院通過晶片管制法案"), ("2026-12-22", "CNBC Tech", "House passes chip bill"), ("2026-12-10", "舊報", "日本地震影響晶圓廠停工")))]
    return week_themes.Archive(rows, SUNDAY)


def test_a_cause_needs_a_report_from_this_week():
    text = ("- **晶片管制法案過關**：美國眾議院 12/22 通過晶片管制法案，加權跌 853 點。（來源：鉅亨、CNBC、不存在日報）\n"
            "- **日本地震**：日本地震影響晶圓廠停工。（來源：舊報）\n")
    items, missed = wc.drivers(text, _archive(), ["2026-12-22", "2026-12-23"])
    assert [(t, m) for t, _, m in items] == [("晶片管制法案過關", ["鉅亨", "CNBC"])] and missed == ["2026-12-23"] and "來源" not in items[0][1]
    items, _ = wc.drivers(text.replace("鉅亨、CNBC、不存在日報", "不存在日報"), _archive(), [])
    assert items[0][2] == ["鉅亨網"]


# ---------- 組裝 ----------
ANSWER = """### 這週推動市場的事
- **晶片管制法案過關**：美國眾議院 12/22 通過晶片管制法案，加權跌 853 點。費半跌 88.8%。（來源：鉅亨）
### 我們這週說了什麼
- **開盤**：漏看期貨反彈。
### 改變看法的三件事
- **晶片管制**：原本只管晶片。現在 <b>設備</b> 也納入，見[鉅亨](https://example.com/a)。
### 下週關注
- **12/31（四）會議紀要**：看委員分歧。若費半跌 5% 以上要留意。意外：多數想先停。
再下一週：1/8 非農就業。
"""


UPCOMING = [{"date": dt.date(2026, 12, 31), "time": "03:00", "title": "FOMC 會議紀要（台北時間）", "note": "", "impact": "high"},
            {"date": dt.date(2027, 1, 8), "time": "21:30", "title": "美國非農就業與失業率", "code": "JOBS", "note": "", "impact": "high"}]


def _page(monkeypatch, text=ANSWER, archive=_archive, ledger=None):
    monkeypatch.setattr(sp.period_card, "fetch", lambda yf: _closes())
    monkeypatch.setattr(sp.week_review, "open_archive", lambda *a: archive())
    sp.gather(None, _exchange(), NOW, [], _closed, UPCOMING, ledger or pathlib.Path("沒有這個檔.json"), load=lambda get, day: wd.load(get, day, lambda s: None))
    fixed = sp.checked(text, "<UNTRUSTED_SOURCE_DATA>x</UNTRUSTED_SOURCE_DATA>", SUNDAY)
    return sp.page(fixed, UPCOMING, lambda t, title: f"<h2>{title}</h2><p>{t}</p>" if t.strip() else "", None, [], NOW)


def test_the_order_is_the_one_the_user_approved(monkeypatch):
    page = _page(monkeypatch)
    order = [page.index(x) for x in ("<h2>一週總覽", "這週推動市場的事", "<h2>下週關注", "<h3>下週行事曆", "多數想先停", "之後兩週", "<h2>這週改變看法的一件事")]
    assert order == sorted(order)
    text = _text(page)
    assert "晶片管制法案過關 美國眾議院 12/22 通過" in text and "88.8%" not in text                     # 對不上的數字拿掉
    assert "還沒有答案 12/21 加權漲 1,083 點（+2.8%）；12/23 加權跌 1,396 點（−3.6%）；12/24" in text       # 沒寫到的大漲跌日由程式列出
    assert "費半跌 5% 以上要留意" in text and "意外 ：多數想先停" in text and "之後兩週 ：1/8 美國非農就業與失業率。" in text and "再下一週" not in text
    assert "&lt;b&gt;設備" in page and '<a href="https://example.com/a">鉅亨</a>' in page


def test_a_failed_answer_says_so_and_keeps_the_numbers(monkeypatch):
    page = _page(monkeypatch, "")
    assert sp.FAILED in page and "一週總覽" in page and "<h3>下週行事曆</h3>" in page and "之後兩週" in page

    def broken():
        raise OSError("disk")
    assert sp.FAILED in _page(monkeypatch, ANSWER, broken)                    # 核對不了來源就不寫原因


def test_text_in_another_shape_is_still_shown(monkeypatch):
    page = _page(monkeypatch, "### 別的標題\n一段話。\n### 下週關注\n沒有條列的一段話。")
    assert "### 別的標題\n一段話。" in page and "<p>沒有條列的一段話。</p>" in page and page.count("<h2>下週關注</h2>") == 1


def test_nothing_loaded_still_gives_the_model_text(monkeypatch):
    monkeypatch.setattr(sp.period_card, "fetch", lambda yf: {})
    sp.gather(None, _exchange(broken=("http",)), NOW, [], _closed, [], pathlib.Path("沒有這個檔.json"), load=lambda get, day: wd.load(get, day, lambda s: None))
    assert sp.facts() == [] and sp.figures() == []
    assert "88.8%" in sp.checked(ANSWER, "", SUNDAY)                          # 沒有行情可以對,就不刪


def test_the_prompt_gets_the_facts_inside_the_fence(monkeypatch, tmp_path):
    monkeypatch.setattr(mr, "load_history_state", lambda: [{"date": "2026-12-22", "critical_news": ["眾院通過晶片管制"]}])
    monkeypatch.setattr(mr, "NEWS_MEMORY_DIR", tmp_path)
    monkeypatch.setattr(mr, "EVENT_TIMELINE_FILE", tmp_path / "none.json")
    plain = mr._build_week_review_prompt(NOW)
    assert "### 這週推動市場的事" not in plain                                # 沒有行情就不要求寫漲跌
    sp._NOW["view"] = _view()
    fenced, rules = mr._build_week_review_prompt(NOW).split("</UNTRUSTED_SOURCE_DATA>")
    assert "加權每天：12/21（一）+2.8%（+1,083 點）" in fenced and "### 這週推動市場的事" in rules and rules.index("推動市場") < rules.index("### 下週關注")
