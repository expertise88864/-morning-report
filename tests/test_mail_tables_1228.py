"""寄出那一份的表格重排:數字與字都要還在,配對不可錯,認不得就保持原樣(2026-12-28 第五輪改版)。"""
import re

import pytest

import email_inline
import mail_design
import mail_spec
import mail_tables


def _run(name: str, html: str) -> str:
    return "".join(email_inline.dump(b) for b in mail_tables.rearrange(name, email_inline.parse(html).tags()))


def _rows(page: str) -> list:
    """每一列每一格的字;格子裡換行用 / 隔開。"""
    out = []
    for row in email_inline.parse(page).all("tr"):
        out.append(["/".join(x for x in re.sub(r"<(?:br|/?div)[^>]*>", "\n", re.sub(r"</?(?:b|a|span)\b[^>]*>", "", "".join(
            k if isinstance(k, str) else email_inline.dump(k) for k in cell.kids))).split("\n") if x.strip()) for cell in row.tags()])
    return out


MARKET = ('<table><tr><th></th><th>收盤</th><th>1 日</th><th>5 日</th><th>今年</th></tr><tr><td colspan=5>股市</td></tr>'
          '<tr><td>韓國 KOSPI<div>12/24 收盤</div></td><td>5,246</td><td><span>+0.4%</span></td><td><span>-1.8%</span></td><td><span>+24.5%</span></td></tr>'
          '<tr><td>美債10年期</td><td>5.03%</td><td>0bp</td><td><span>+6bp</span></td><td><span>+86bp</span></td></tr></table>')


def test_market_units_are_written_once_and_every_number_stays_in_its_column():
    page = _run("市場數字", MARKET)
    assert _rows(page)[2:] == [["韓國 KOSPI/12/24 收盤", "5,246", "+0.4", "-1.8", "+24.5"], ["美債10年期", "5.03%", "0bp", "+6bp", "+86bp"]]
    assert "漲跌單位：%" in page and "<b>+0.4</b>" in page and re.search(r"color:#1c7a4a[^>]*>-1.8<", page) and "<b>0bp</b>" in page


def test_the_same_day_is_written_once_with_the_time_below():
    page = _run("接下來的日子", '<table><tr><th>日期</th><th>事件</th></tr><tr style="background:#edf3fa"><td><b>1/8（五）</b></td><td>台灣 CPI<div>16:00　12 月數據</div></td></tr>'
                '<tr><td><b>1/8（五）</b></td><td>美國非農<div>21:30　前值 減少 0.6 萬人</div></td></tr><tr><td><b>1/18（一）</b></td><td>美股休市</td></tr></table>')
    assert _rows(page)[1:] == [["1/8（五）/16:00", "台灣 CPI/12 月數據"], ["21:30", "美國非農/前值 減少 0.6 萬人"], ["1/18（一）", "美股休市"]]
    assert page.count("background:#edf3fa") == 1


def _poly(month: str, *odds: str) -> str:
    return f'<tr><td><a href="https://p.example/{month}">Fed 2027年{month}決議</a></td><td>{"<br>".join(odds)}</td></tr>'


def test_fed_meetings_line_up_by_outcome():
    page = _run("預測市場觀點", "<table>" + _poly("1月", "升息1碼 91.5%(↑3pp)", "利率不變 7.5%(↓3pp)", "升息2碼+ 0.7%(↓0.15pp)")
                + _poly("4月", "利率不變 64.5%(0pp)", "升息1碼 25.5%(0pp)", "降息1碼 8.5%(0pp)")
                + '<tr><td><a href="https://p.example/ai">年底最佳 AI 模型</a></td><td>OpenAI 91.75%(↓0.35pp)<br>Google 6.85%(↑0.2pp)</td></tr></table>'
                '<div>括號為較昨日變化，pp 代表百分點。</div>')
    assert _rows(page) == [["Fed 決議/2027 年", "降息/1碼", "利率/不變", "升息/1碼", "升息/2碼+"], ["1月", "–", "7.5%/↓3", "91.5%/↑3", "0.7%/↓0.15"],
                           ["4月", "8.5%/持平", "64.5%/持平", "25.5%/持平", "–"], ["年底最佳 AI 模型"], ["OpenAI", "91.75%", "↓0.35"], ["Google", "6.85%", "↑0.2"]]
    assert page.count("https://p.example/") == 3 and "機率較低、沒有列出" in page


def test_meetings_of_different_years_and_the_sunday_review_are_not_squeezed_into_one_table():
    two = "<table>" + _poly("12月", "利率不變 60%") + _poly("1月", "利率不變 70%").replace("2027年", "2028年") + "</table>"
    page = _run("預測市場觀點", two)
    assert "Fed 2027年12月決議" in page and "Fed 2028年1月決議" in page
    review = "<table>" + _poly("1月", "升息1碼 91.5%(↑3pp)", "本週回顧（較週一 2026-12-21）：升息1碼 88.5%(↑3pp)") + "</table>"
    assert _run("預測市場觀點", review) == email_inline.dump(email_inline.parse(review))


SCORES = ('<div style="font-size:13px">例行賽・已完賽</div><table><tr><td>12/27 04:30</td><td><b>夏洛特黃蜂</b></td><td>111:107</td><td>亞特蘭大老鷹</td></tr>'
          "<tr><td>12/27 08:00</td><td>多倫多暴龍</td><td>84:94</td><td><b>奧蘭多魔術</b></td></tr></table>")
FIXTURES = ("<div><span>12/28 07:00</span>　<b>華盛頓巫師 @ 克里夫蘭騎士</b><div>賭盤：克里夫蘭騎士 77%・華盛頓巫師 23%</div></div>"
            "<div><span>12/29 09:00</span>　<b>猶他爵士 @ 丹佛金塊</b><div>賭盤：丹佛金塊 40%・猶他爵士 60%</div></div>")


def test_scores_and_fixtures_share_one_grid_and_odds_follow_their_own_team():
    page = _run("體育快訊", SCORES)
    assert _rows(page)[1:] == [["04:30", "夏洛特黃蜂", "111:107", "亞特蘭大老鷹"], ["08:00", "多倫多暴龍", "84:94", "奧蘭多魔術"]]
    assert page.count("12/27") == 1 and "<b>111</b>:107" in page and "84:<b>94</b>" in page
    page = _run("體育快訊", FIXTURES)                  # 跨日:日期自己一列;賭盤主隊寫在前面,要對回客隊在左
    assert _rows(page)[1:] == [["12/28"], ["07:00", "華盛頓巫師", "23:77", "克里夫蘭騎士"], ["12/29"], ["09:00", "猶他爵士", "60:40", "丹佛金塊"]]


def test_an_even_match_favours_neither_side():
    page = _run("體育快訊", FIXTURES.replace("40%", "50%").replace("60%", "50%"))
    last = page[page.index("猶他爵士") - 16:]             # 前一格的時間本來就是灰字
    assert last.startswith("<td align=right>") and "50:50" in last and "<b>" not in last and "color:" not in last


def test_fed_table_stands_when_no_other_topic_says_year(capsys):
    page = _run("預測市場觀點", "<table>" + _poly("1月", "升息1碼 91.5%(↑3pp)") + _poly("4月", "利率不變 64.5%(0pp)") + "</table><div>括號為較昨日變化，pp 代表百分點。</div>")
    assert "2027 年" in page and len(_rows(page)) == 3 and "mail_table_kept" not in capsys.readouterr().out


def test_a_sector_level_with_the_market_is_not_called_weak():
    row = "<tr><td>{}</td><td><b>{}%</b><div>{}</div></td><td>2/3</td><td>1.9%<div>法人 +18 億</div></td></tr>"
    table = ("<h4>近 5 日資金輪動（各類股中位漲幅 vs 大盤中位 -0.6%；▲ 強勢 / ▼ 轉弱）</h4><table><tr><th>類股</th><th>5 日</th><th>上漲/檔</th><th>占比</th></tr>"
             + row.format("<span>▲</span> 甲業", "+2.0", "+2.6") + row.format("<span>▲</span> 乙業", "-0.6", "+0.0") + row.format("丙業", "-0.6", "+0.0")
             + row.format("<span>▼</span> 丁業", "-0.6", "-0.0") + row.format("戊業", "-3.0", "-2.4") + "</table>")
    page = _run("台股關注名單", table)
    order = ["比大盤強", "甲業", "乙業", "與大盤差不多", "丙業", "比大盤弱", "丁業", "戊業"]
    assert [page.index(x) for x in order] == sorted(page.index(x) for x in order)


def test_a_fixture_whose_odds_name_another_team_is_left_alone():
    odd = FIXTURES.replace("賭盤：克里夫蘭騎士", "賭盤：克里夫蘭")
    assert "克里夫蘭 77%" in _run("體育快訊", odd)


def test_the_five_stock_record_becomes_three_rows():
    text = ("五檔成績（追蹤前五檔，不只上面列出的）：2026 年 7 月 20 日到 12 月 24 日共 104 個交易日，開盤買進、當天收盤賣出，平均輸大盤 0.45%，只有 38% 的日子贏。"
            "持有 5 日平均輸大盤 0.22%（77 期，51% 贏）；持有 20 日平均贏大盤 1.15%（39 期，41% 贏）。這份名單是「今天哪些股票值得看新聞」，不是買進名單。")
    page = _run("台股關注名單", f"<div>{text}</div><table><tr><td>x</td></tr></table>")
    assert _rows(page)[1:4] == [["當天收盤", "輸 0.45%", "38%", "104 日"], ["持有 5 日", "輸 0.22%", "51%", "77 期"], ["持有 20 日", "贏 1.15%", "41%", "39 期"]]
    assert "不是買進名單。" in page


def test_each_watched_stock_says_why_it_is_listed():
    import top5_readout as t5
    stock = {"code": "0000", "name": "某公司", "close": 5570.0, "day_pct": 1.2, "rev_yoy_pct": 103.9, "pct_5d": 12.64,
             "eps_percentile": 85, "invest_streak": 3, "foreign_streak": 1, "industry": "半導體業"}
    assert t5.why(stock) == "營收年增 104%、5 日漲 12.6%"
    assert t5.why(stock | {"rev_yoy_pct": 3, "pct_5d": -1, "eps_percentile": 40}) == "投信連 3 天買超"
    assert t5.why({"industry": "金融保險業", "rev_yoy_pct": 80}) == ""             # 金融股的營收年增不可比
    page = _run(t5.TITLE, "<p>三大法人</p>" + t5.rows([stock, {"code": "1111", "name": "乙公司", "close": 10.0}]))
    assert _rows(page)[1] == ["0000 某公司/營收年增 104%/5 日漲 12.6%", "5,570", "+1.2%", "連1買", "連3買"]
    assert _rows(page)[2][0] == "1111 乙公司"


def test_the_same_day_record_is_recomputed_from_the_ledger():
    import top5_readout as t5
    days = [f"2026-{m:02d}-{d:02d}" for m in (8, 9) for d in range(1, 16)]
    by_date = {d: {"taiex_close": 100.0, "stocks": {"0000": {"open": 11.0, "close": 10.0}}} for d in days}
    ledger = [{"type": "top5", "status": "entered", "target_session": d, "entry": {"0000": 11.0}, "taiex_entry": 101.0} for d in days]
    got = t5.same_day(ledger, by_date)
    assert got["day"]["n"] == 30 and (got["day"]["since"], got["day"]["until"]) == (days[0], days[-1])
    assert round(got["day"]["mean"], 2) == round((10 / 11 - 100 / 101) * 100, 2) and round(got["night"]["mean"], 2) == 9.0
    assert t5.same_day(ledger[:10], by_date) == {} and t5.same_day([{"type": "top5", "status": "void"}], {}) == {}
    page = _run(t5.TITLE, "<p>三大法人</p>" + t5.track(got | {"5": {"mean_all_pct": -0.2, "win_rate_all": 51, "n_all": 77}}) + t5.rows([{"code": "0000", "name": "甲", "close": 1.0}]))
    assert ["當天收盤", "輸 8.10%", "0%", "30 日"] in _rows(page) and "好消息多半已經在開盤價裡" in page


def test_the_night_session_becomes_the_last_row_of_the_forecast():
    page = _run("先看這裡", '<table><tr><th>12/28 開盤預估</th><th>預估</th><th>較昨收</th></tr><tr><td><b>加權指數</b></td><td><b>37,889</b></td><td>-0.4%</td></tr></table>'
                "<div>夜盤台指期 37,988（-0.78%）　加權訊號共識：全部偏空</div>")
    assert _rows(page)[1:] == [["加權指數/訊號共識：全部偏空", "37,889", "-0.4%"], ["夜盤台指期", "37,988", "-0.78%"]]


def test_forecast_errors_and_changes_pair_up_by_name():
    said = ('<h4>開盤預估怎麼算、準不準</h4><p>平均誤差 0.81%。上一個交易日的誤差：台積電 -2.8%、加權指數\u00a0-1.0%、0050 -1.9%。加權用 09:01 的指數對答案。</p>'
            "<p>較上次報告預測:2330 +0.00%・0050 -0.24%・加權\u00a0-0.33%<span>(基準 2026-12-26)</span></p>")
    page = "".join(email_inline.dump(b) for b in mail_tables.accuracy(email_inline.parse(said).tags()))
    assert _rows(page)[1:] == [["台積電", "-2.8%", "+0.00%"], ["加權指數", "-1.0%", "-0.33%"], ["0050", "-1.9%", "-0.24%"]]
    assert "平均誤差 0.81%。加權用 09:01" in page and "基準 2026-12-26" in page
    other = email_inline.parse(said.replace("・0050 -0.24%", "")).tags()                # 兩邊項目不同就不硬配
    assert "table" not in "".join(email_inline.dump(b) for b in mail_tables.accuracy(other))


@pytest.mark.parametrize("name,html", [("市場數字", MARKET), ("體育快訊", SCORES), ("接下來的日子", "<table><tr><th>日期</th></tr><tr><td>1/8</td></tr></table>")])
def test_a_table_that_would_lose_a_number_or_break_is_kept(monkeypatch, capsys, name, html):
    real = mail_tables._td
    monkeypatch.setattr(mail_tables, "_td", lambda text, *a: real(re.sub(r"(24\.5|107)", "", text), *a))
    assert _run(name, html) == email_inline.dump(email_inline.parse(html)) and "mail_table_kept" in capsys.readouterr().out


def test_neighbouring_cells_are_not_read_as_one_number():
    before = email_inline.parse("<table><tr><td>38,040</td><td>0.7%</td></tr></table>").tags()
    after = email_inline.parse("<table><tr><td>38,0400</td><td>.7%</td></tr></table>").tags()
    assert mail_tables._facts(before, False)[0] - mail_tables._facts(after, False)[0]


def test_the_spec_rounds_unknown_sizes_and_colours_to_the_nearest_step():
    cell = email_inline.parse('<td><p style="font-size:16px;line-height:1.62;color:#3a4657">甲</p><div style="font-size:1px">藏</div><table><tr><td><b>-4.3</b></td><td>12-28</td></tr></table></td>').tags()[0]
    mail_spec.run(cell)
    page = email_inline.dump(cell)
    assert "font-size:17px;line-height:1.7;color:#16202e" in page and "font-size:1px" in page and "<b>−4.3</b>" in page and "12-28" in page


# ---------- 清單、集名、觀察期、則數 ----------

def test_a_category_at_the_end_of_a_title_moves_to_the_source_line():
    rows = email_inline.parse('<a href=/1>20歲超新星的弱點是什麼？ - NBA - 籃球 - 運動視界（發布 12/28 00:50 台北）</a><a href=/2>川普｜關稅最新進度整理 - 中央社</a>').tags()
    first, second = (b.text() for b in mail_design._links(rows))
    assert first == "20歲超新星的弱點是什麼？運動視界　12/28 00:50　NBA・籃球" and second == "川普｜關稅最新進度整理中央社"


def test_the_episode_name_goes_last_and_nothing_is_lost(capsys):
    block = ('<div style="border-bottom:1px solid #c5ced8"><div style="font-size:13px">科技報橘　【全新一週】2027 趨勢｜EP246 ・ 12/27 發布</div><div style="font-weight:700">模型層已商品化</div><ul><li>重點一</li></ul></div>')
    page = "".join(email_inline.dump(b) for b in mail_design._checked("Podcast 重點", email_inline.parse(block).tags(), "", []))
    assert page.index("科技報橘") < page.index("12/27 發布") < page.index("模型層已商品化") < page.index("重點一") < page.index("本集　【全新一週】2027 趨勢｜EP246")
    assert "section_kept" not in capsys.readouterr().out


def test_deadlines_come_first_in_the_taiwan_watch_list():
    page = "".join(email_inline.dump(b) for b in mail_design._checked("台灣", email_inline.parse("<ul><li>商務部是否公告細則（觀察期：5 天內）</li><li>加權能否守穩</li></ul>").tags(), "", []))
    assert "接下來盯什麼、盯多久" in page and re.search(r"<b[^>]*>5 天內</b>　商務部是否公告細則</p>", page) and "加權能否守穩" in page


def test_section_names_say_how_many_and_how_long():
    items = email_inline.parse("".join(f'<div data-item="1"><p>{"字" * 200}</p></div>' for _ in range(3))).tags()
    assert mail_design._size("科技", items) == "3 則・約 2 分" and mail_design._size("深度解讀", items) == "" and mail_design._size("敘事變化", items[:1]) == ""
