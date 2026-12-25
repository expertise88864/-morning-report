"""2026-12-25(行憲紀念日,週五休市)實信:當天寫成開盤日、「九」整段寫兩遍、內部編號外露、誤標未核實。"""
import datetime as dt

import pytest

import brief_blocks as bb
import evidence_context as ec
import evidence_units as eu
import legacy_evidence as le
import morning_report as mr
import report_polish as rp
import report_tidy as rt
import session_wording as sw
import tw_holidays as th

_NEXT_YEAR = [{"Name": "中華民國開國紀念日", "Date": "1160101"}, {"Name": "春節", "Date": "1160205"}]
_THIS_YEAR = {"stat": "ok", "data": [["2026-01-01", "中華民國開國紀念日", ""], ["2026-01-02", "國曆新年開始交易日", ""],
                                     ["2026-12-25", "行憲紀念日", "依規定放假1日。"]]}


class _R:
    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    monkeypatch.setattr(th, "CLOSED", frozenset())
    monkeypatch.setattr(th, "NAMES", {})


def _get(year_body, calls=None):
    def get(url, **_):
        if calls is not None:
            calls.append(url)
        if url == th.URL:
            return _R(_NEXT_YEAR)
        if isinstance(year_body, Exception):
            raise year_body
        return _R(year_body)
    return get


def test_this_years_holidays_come_from_the_exchange_site_once_openapi_rolls_over():
    calls = []
    assert th.target_session("2026-12-25", _get(_THIS_YEAR, calls)) == "2026-12-28"
    assert calls == [th.URL, th.YEAR_URL.format(2026)], calls      # 2027 已在表裡,不重查
    assert th.closure_note("2026-12-25 (Fri)", "2026-12-28") == "今天台股休市（行憲紀念日），以下預估是 12/28（週一）開盤"
    assert th.previous_session(dt.date(2026, 12, 28)) == dt.date(2026, 12, 24)
    assert th.target_session("2026-12-31", _get(_THIS_YEAR)) == "2026-12-31"
    assert th.target_session("2027-01-01", _get(_THIS_YEAR)) == "2027-01-04"


def test_the_fixed_statutory_days_are_the_last_resort():
    other_year = {"data": [["2027-01-01", "開國紀念日", ""]]}      # 端點回了別的年份:不可當成今年
    for body in (ConnectionError("x"), other_year, {"stat": "no data"}, {"data": [[None]]}, {"data": [[]]}):
        assert th.target_session("2026-12-25", _get(body)) == "2026-12-28", body
        assert th.target_session("2026-12-24", _get(body)) == "2026-12-24", body

    def down(url, **_):
        raise TimeoutError
    assert th.target_session("2026-12-25", down) == "2026-12-28"


def test_closure_note_is_only_for_a_weekday_closure(monkeypatch):
    monkeypatch.setattr(th, "CLOSED", frozenset({"2026-12-25", "2026-02-12"}))
    assert th.closure_note("2026-12-26 (Sat)", "2026-12-28") == ""
    assert th.closure_note("2026-12-24 (Thu)", "2026-12-24") == ""
    assert th.closure_note("bad", "2026-12-24") == ""
    monkeypatch.setattr(th, "NAMES", {"2026-02-12": "市場無交易，僅辦理結算交割作業"})
    assert th.closure_note("2026-02-12", "2026-02-23") == "今天台股休市，以下預估是 2/23（週一）開盤"
    html = bb.header("2026-12-25 (Fri)", "", "06:18", "今天台股休市")
    assert "今天台股休市</div>" in html and html.count("<div") == html.count("</div>")
    assert "休市" not in bb.header("2026-12-24 (Thu)", "", "06:18")


FRI = {"TARGET_SESSION": "2026-12-28", "LAST_TRADING_SESSION": "2026-12-24", "QQQ": {"date": "2026-12-24"}}


def test_holiday_and_the_saturday_after_name_the_right_days():
    assert sw.rewrite("台股今開盤偏弱,昨日台股收紅。", FRI, today="2026-12-25") == "台股週一開盤偏弱,昨日台股收紅。"
    # 週六:最近一次收盤是週四,「昨日台股」是錯的
    assert sw.yesterday(FRI, today="2026-12-26") == "週四" and sw.yesterday(FRI, today="2026-12-25") == "昨日"
    out = sw.rewrite("昨日台股收紅,昨夜美股收高,今日開盤偏弱。", FRI, today="2026-12-26")
    assert out == "週四台股收紅,週四美股收高,週一開盤偏弱。"
    note = sw.prompt_note(FRI, today="2026-12-26")
    assert "下一交易日是 12/28（週一）" in note and "寫「週四台股」" in note
    assert sw.yesterday(FRI, today="2026-12-28") == "上週四"
    # 一般週六(週五有開盤)不變
    sat = {"TARGET_SESSION": "2026-12-21", "LAST_TRADING_SESSION": "2026-12-18", "QQQ": {"date": "2026-12-18"}}
    assert sw.yesterday(sat, today="2026-12-19") == "昨日"


_A = "**【航運｜台灣】全球貨櫃與散裝運價**：方向不同，歐洲線運價升至每 FEU 4,859 美元，美西線持平，長榮與陽明的長約談判年後展開，市場先看紅海航線何時恢復通行 [鉅亨][N9]。[B 級・信心:中]"
_B = "**【生技｜台灣】某皮膚科新藥**：乾癬新藥三期臨床收案完成，預計明年第二季公布主要療效指標，公司同時洽談日本與東南亞授權，現金可支應到 2028 年 [工商][N8]。[B 級・信心:低]"


def test_a_section_written_twice_is_kept_once():
    again = _A.replace("方向不同", "走勢方向不同").replace("何時恢復通行", "恢復通行的時間")
    twice = f"## 九、其他類股資訊\n{_A}\n\n{_B}\n\n"
    for text in (twice + f"{again}\n\n{_B}\n", twice + f"## 九、其他類股資訊\n{again}\n\n{_B}\n\n## 十、台灣本地動態\n- 甲\n"):
        out = rt.tidy(text)
        assert out.count("全球貨櫃") == 1 and out.count("乾癬新藥") == 1, out
        assert out.count("## 九") == 1 and "走勢方向不同" not in out
    # 同樣句型、不同公司不是重複
    other = _A.replace("全球貨櫃與散裝運價", "油輪").replace("歐洲線運價升至每 FEU 4,859 美元，美西線持平", "波羅的海原油油輪指數單日上漲 7.2%，VLCC 日租金突破 9 萬美元"
                                                       ).replace("長榮與陽明的長約談判年後展開，市場先看紅海航線何時恢復通行", "裕民與慧洋沒有油輪船隊，受惠的是台塑海運")
    assert "油輪指數" in rt.tidy(twice + other + "\n")


def test_repeats_and_open_bold_are_fixed_in_section_ten_on_any_day():
    local = "**【營建｜台灣】六都移轉**：" + _A.split("**：")[1]
    text = f"## 十、台灣本地動態\n台股收紅 [中央社]。\n\n{local}\n\n{local.replace('何時恢復通行', '恢復通行')}\n"
    for big in (False, True):
        assert rt.tidy(text, big_move=big).count("六都移轉") == 1, big
    bold = "**外銷訂單：" + "十一月外銷訂單年增兩成，電子產品與資通訊是主力，傳產仍在衰退，主計總處預估明年第一季維持成長 [中央社] [A 級・信心:中]**"
    assert "**外銷訂單**：十一月" in rt.tidy(f"## 十、台灣本地動態\n{bold}\n")


def test_an_item_wrapped_in_bold_renders_balanced():
    long = "停火四十八小時自深夜生效，前線大致平靜。" * 8
    for raw, title in ((f"<p><strong>俄烏停火：{long}[C 級・信心:中]</strong> 中央社</p>", True),
                       (f"<p><strong>俄烏停火</strong>：{long}<strong>重點 [B 級・信心:中]</strong></p>", True),
                       (f"<p><strong>{long}[B 級・信心:中]</strong></p>", False)):
        out = bb.reading(raw)
        assert out.count("<strong") == out.count("</strong>") and out.count("<div") == out.count("</div>"), out
        assert ("font-weight:700" in out and "俄烏停火</div>" in out) is title, out
        assert out.count("margin-top:14px") >= 2 and "級・信心:中" in out and "[" not in out   # 仍會分段


def test_a_whole_item_in_bold_shows_no_markup():
    text = ("## 九、其他類股資訊\n**【營建房市｜台灣】台經院：央行第四季放寬限貸令，但 11 月六都建物買賣移轉月減 8%，"
            "新青安新制上路前買方觀望，建商推案遞延到明年第一季，短期成交量仍低 [鉅亨][N3] [B 級・信心:中]**\n")
    out = rt.tidy(text)
    assert "**【營建房市｜台灣】台經院**：央行" in out and out.rstrip().endswith("**[B 級・信心:中]**")
    assert rt.tidy(f"## 九、其他類股資訊\n{_A}\n").count("**") == 2      # 正常的條目不動


def test_citation_variants_become_one_id_per_bracket():
    known = {f"N{i}" for i in (1, 60, 105, 167, 168, 169, 201)}.__contains__
    assert ec.citations("收高 [鉅亨美股][N1／N168]。", known) == "收高 [鉅亨美股][N1][N168]。"
    assert ec.citations("宣布 [N105／台視]。", known) == "宣布 [台視][N105]。"
    assert ec.citations("[N1／鉅亨、N60／東森]", known) == "[鉅亨／東森][N1][N60]"
    assert ec.citations("收高 [鉅亨]（N167）／（N169）。", known) == "收高 [鉅亨][N167][N169]。"
    assert ec.citations("收高 [鉅亨][N1]、[N168]。", known) == "收高 [鉅亨][N1][N168]。"
    assert ec.citations("[OpenRouter][ N201 ]", known) == "[OpenRouter][N201]"
    for ok in ("台積電 2 奈米（N2）量產", "N2/A16 製程", "[鉅亨／經濟日報]", "[A 級・信心:中]", "[N2／A16]",
               "[鉅亨][N1](https://a.b/N1)", "- [ ] 待辦", "[經濟日報]（N2）是下一代製程"):
        assert ec.citations(ok, known) == ok, ok


def _q(text):
    return le._quantities(text)


def test_currency_named_in_the_headline_covers_the_item():
    item = "**地方債**：全年發行 1.3 兆元人民幣。第一批額度 7,336 億元，其中廣東 1,200 億元。"
    assert ec.headline_currency(item, eu._FOREIGN, _q) == "cny"
    assert ec.headline_currency(item + "換算新台幣 3 兆元。", eu._FOREIGN, _q) is None
    assert ec.headline_currency(item + "另有 5 億美元。", eu._FOREIGN, _q) is None
    assert ec.headline_currency("**地方債**：第一批額度 7,336 億元。全年 1.3 兆元人民幣。", eu._FOREIGN, _q) is None


def test_house_lots_need_the_same_stock_and_side():
    quotes = {"TW_UNIVERSE_SNAPSHOT": [{"code": "1301", "foreign_30d_lot": -131000.0, "foreign_lot": 0.0}]}
    text = "台塑（1301）外資 30 日累積賣超 13.1 萬張。"
    assert ec.lots(text, quotes) == "外資賣超 131,000 張"
    assert ec.lots(text.replace("賣超", "買超"), quotes) == "" and ec.lots(text.replace("1301", "1303"), quotes) == ""
    assert ec.lots(text.replace("30 日累積", "昨日"), quotes) == "" and ec.lots(text, {}) == ""


def test_the_real_paragraphs_pass_the_audit():
    le.reset()
    try:
        quotes = {"TW_UNIVERSE_SNAPSHOT": [{"code": "1301", "foreign_30d_lot": -131000.0}]}
        news = {"title": "地方債 明年提前批額度下達", "link": "https://e.example/1", "source_name": "經濟日報",
                "summary": "全年新增地方債人民幣1.3兆元，第一批人民幣7,336億元。"}
        code = le.tag(news).strip(" []")
        item = f"**地方債**：全年新增 1.3 兆元人民幣。第一批額度 7,336 億元 [經濟日報][{code}]。[B 級・信心:中]"
        assert "未核實" not in le.audit(f"## 九、其他類股資訊\n{item}\n", quotes)
        wrong = item.replace("7,336", "9,336")
        assert "未核實" in le.audit(f"## 九、其他類股資訊\n{wrong}\n", quotes)
        lots = f"**台塑（1301）**：外資 30 日累積賣超 13.1 萬張，本業轉盈 [經濟日報][{code}]。[B 級・信心:中]"
        assert "未核實" not in le.audit(f"## 九、其他類股資訊\n{lots}\n", quotes)
        for bad in (lots.replace("13.1", "15.1"), lots.replace("賣超", "買超"), lots.replace("1301", "1303")):
            assert "未核實" in le.audit(f"## 九、其他類股資訊\n{bad}\n", quotes), bad
    finally:
        le.reset()


def test_breadth_label_and_number_formats():
    assert rp.breadth_label(59.8)[1] == "漲多跌少" and rp.breadth_label(42)[1] == "跌多漲少"
    assert [rp.breadth_label(x)[1] for x in (60, 55, 45, 40)] == ["普漲（強勢）", "多空均衡", "多空均衡", "普跌（弱勢）"]
    assert [rp.price(x) for x in (37988.0, 2265.72, 2120.0, 96.5, None)] == ["37,988", "2,265.72", "2,120", "96.5", "None"]
    assert rp.normalize_terms("加權收 37,888.74 點，道瓊 137,888.74 點，漲 768.12 點") == "加權收 37,889 點，道瓊 137,888.74 點，漲 768.12 點"


def test_clothing_advice_on_a_cold_morning():
    def advice(lo, hi):
        return mr._weather_advice([{"t_min": lo, "t_max": hi, "rain_prob": 0}])
    assert "短袖" not in advice(12, 23) and "短袖加薄外套" in advice(18, 24)
