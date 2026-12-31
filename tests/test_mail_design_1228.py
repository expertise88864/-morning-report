"""手機閱讀版型、樣式全寫行內、兩張小圖、連結縮短(2026-12-28 使用者:「在手機gmail上不好閱讀…前端UIUX全面優化」)。"""
import html as htmllib
import re

import pytest

import brief_blocks as bb
import brief_theme
import deep_read
import email_content_audit as audit
import email_inline
import link_shorten
import mail_charts
import mail_design
import mail_tidy
import market_table
import morning_report as mr
import report_polish as polish

GOOGLE = "https://news.google.com/rss/articles/CBMi" + "A" * 300 + "?oc=5"
DEEP = """- 重點｜晶片法案待簽｜設備維修也被納入，中國反制清單待公布。
  發生什麼｜眾院以 331 票通過。川普表態將簽署。
  為什麼重要｜影響從新機採購延伸到既有產線。對台積電來說，受壓縮的是評價。
  市場反映了多少｜只反映一部分。費半跌 0.90%，加權漲 2.06%。
  另一種可能｜細則最多可延後 90 天。
  接下來看｜若 1/1 前簽署，設備股就先動。 [中央社](https://a.example/1) **[A 級・信心:低]**"""


def _story(title: str, extra: str = "") -> str:
    return (f"<p><strong>{title}</strong>：第一段先說發生了什麼事，誰做了什麼，數字是 12%，這一段要夠長才會被當成新聞處理。{extra}"
            f' **[B 級・信心:中]** <a href="https://a.example/2">路透</a> <a href="{GOOGLE}">鉅亨網</a></p>')


def _mail(forecast_note: str = "近 145 個交易日，平均誤差 0.81%。直接拿昨收當預測，平均誤差是 0.70%。") -> str:
    table = market_table.table(("12/28 開盤預估", "預估", "較昨收"), [("<b>加權指數</b>", "<b>37,889</b>", "-0.4%")], "46%")
    small = 'style="font-size:13px;line-height:1.6;color:#5b6675;margin-top:8px;"'
    front = f"{table}<div {small}>{forecast_note}</div><div {small}>夜盤台指期 37,988（-0.78%）</div>"
    _, items = deep_read.take("## 七、昨夜三大重點\n" + DEEP + "\n")
    news = "".join(f"<h2>{name}</h2>{_story(f'{name}第一則擴大投資 3 億元')}{_story(f'{name}第二則下修財測 5%')}" for name in ("世界大事速覽", "科技板塊脈動", "其他類股資訊", "台灣本地動態"))
    body = (bb.header("2026-12-28 (Mon)", "", "06:19")
            + bb.lead("晶片法案待簽，上漲還缺確認", "上週四加權上漲 2.06%。\n夜盤台指期跌 0.78%。", "開盤偏弱（估加權 -0.4%）", front)
            + deep_read.one_minute(items)
            + bb.calls([("開盤先測 37,900 點", "夜盤跌 0.78%。", "外資買超 253 億元。", "加權指數收盤跌破 37,900 點")])
            + deep_read.render(items, lambda url: url)
            + "<h2>市場數字</h2>" + '<div style="font-size:17px;line-height:1.7;margin:0 0 16px;">近 5 日費半跌 4.29%。</div>'
            + market_table.table(("", "收盤", "1 日", "5 日", "今年"), [("股市",), ("加權指數", "38,040", "+2.1%", "-0.6%", "+31.3%")], "30%", even=True)
            + bb.reading(news))
    page = f'<!DOCTYPE html><html><head><title>x</title></head><body><table role="presentation"><tr><td lang="zh-Hant-TW">{body}</td></tr></table></body></html>'
    return audit.build("", brief_theme.apply(page), {}, mr.compact_inline_styles)


def _words(page: str) -> str:
    return re.sub(r"\s", "", htmllib.unescape(re.sub(r"<title.*?</title>|<[^>]+>", "", page, flags=re.S)))


# ---------- 樣式全寫行內 ----------

def test_no_style_sheet_is_needed_and_inherited_styles_are_not_repeated():
    page = email_inline.apply('<head><style>.a{color:red}</style></head><div style="color:#111111;font-size:17px;"><p class="a" style="color:#111111;margin:0 0 8px;margin-top:4px;">甲'
                              '<b style="font-weight:600;color:#111111">乙</b><a href="https://a.example/?x=1&amp;y=2" style="color:#111111">丙</a></p></div>')
    assert "<style" not in page and "class" not in page
    assert '<p style="margin:4px 0 8px">' in page                              # 顏色和外層相同就不重寫,兩個 margin 併成一個
    assert '<b style=font-weight:700>' in page or "<b>乙</b>" in page
    assert 'style=color:#111111>丙</a>' in page and "x=1&amp;y=2" in page        # 連結有自己的預設色,一定要寫
    assert email_inline.apply(page) == page


def test_list_items_may_omit_their_end_tag_but_other_tags_may_not():
    assert email_inline.apply("<ul><li>甲<li>乙</ul>") == "<ul><li>甲</li><li>乙</li></ul>"
    with pytest.raises(ValueError):
        email_inline.apply("<div><p>甲</div>")


def test_broken_markup_still_goes_out_the_old_way(capsys):
    page = '<html><head></head><body><div data-brief="1"><p style="color:#111111">甲</div></body></html>'
    manifest: dict = {}
    assert "甲" in audit.build("", page, manifest, mr.compact_inline_styles)
    assert "inline_styles_failed:ValueError" in capsys.readouterr().err and "styles" not in manifest["llm"]["email_html"]


# ---------- 版型 ----------

def test_the_sent_mail_keeps_every_word_and_link():
    plain = bb.plain_headings(_mail())
    sent = polish.display_pass(_mail())
    assert "<style" not in sent and "class=" not in sent
    bare = lambda page: re.sub(r"[-−()（）%、]", "", _words(page))   # noqa: E731  單位移到表頭、負號加寬、夜盤移進表格、開頭的目錄改排成段號
    left = list(bare(sent))
    missing = [c for c in bare(plain) if c not in left or left.remove(c)]
    assert not missing
    links = lambda page: sorted(re.findall(r'href="?([^"\s>]+)', page))   # noqa: E731
    assert links(plain) == links(sent)


def test_each_kind_of_block_is_told_apart():
    sent = polish.display_pass(_mail())
    assert sent.count("<h2") == 8 == len(re.findall(r"<h2[^>]*border-top:4px solid #12305a;background:#edf3fa", sent))      # 每段標題同一個樣子
    assert re.search(r"<p[^>]*><b style=color:#8a5200>反面證據</b>　外資買超 253 億元。</p>", sent)
    warn = re.search(r"background:#fcf4e6[^>]*>(.*?)</div>", sent)[1]
    assert "看錯的條件" in warn and "37,900" in warn
    assert re.search(r"background:#edf3fa[^>]*><p[^>]*><b[^>]*>為什麼重要</b>　影響從新機採購延伸到既有產線。</p></div>", sent)
    assert "把握：<b style=color:#8a5200>低</b>" in sent


def test_only_the_first_story_of_world_and_tech_gets_the_big_title():
    sent = polish.display_pass(_mail())
    big = re.findall(r"<h3[^>]*font-size:22px[^>]*>([^<]+)</h3>", sent)
    assert [b for b in big if "第" in b and "則" in b] == ["世界大事速覽第一則擴大投資 3 億元", "科技板塊脈動第一則擴大投資 3 億元"]


def test_the_one_minute_part_ends_with_one_headline_per_section():
    sent = polish.display_pass(_mail())
    minute = sent[sent.index("先看這裡"):sent.index("今天的判斷</h2>")]
    rows = re.findall(r"<td[^>]*>(世界|科技|類股|台灣)</td><td[^>]*>([^<]+)</td>", minute)
    assert [r[0] for r in rows] == ["世界", "科技", "類股", "台灣"] and all("第一則" in r[1] for r in rows)


def test_a_forecast_that_loses_to_yesterdays_close_says_so_under_the_table():
    sent = polish.display_pass(_mail())
    table_end = sent.index("</table>", sent.index("開盤預估"))
    under, later = sent[table_end:sent.index("晶片法案待簽")], sent[sent.index("開盤預估怎麼算"):]
    assert "直接拿昨收當預測，平均誤差是 0.70%。" in under
    assert re.search(r"<b>夜盤台指期</b></td><td><b>37,988</b></td><td style=color:#1c7a4a>−0.78%</td></tr></table>", sent)      # 夜盤是表格最後一列
    assert "近 145 個交易日" not in under and "近 145 個交易日，平均誤差 0.81%。" in later
    assert sent.index("看錯的條件") < sent.index("開盤預估怎麼算") < sent.index("深度解讀</h2>")


def test_the_warning_stays_under_the_table_when_the_forecast_is_worse():
    """12-28 複查:輸給昨收時寫的是「直接用昨收」,曾對不上而被搬走。"""
    sent = polish.display_pass(_mail("近 145 個交易日，平均誤差 0.81%。加權指數的平均誤差高於直接用昨收，點位只供參考。"))
    table_end = sent.index("</table>", sent.index("開盤預估"))
    assert "加權指數的平均誤差高於直接用昨收，點位只供參考。" in sent[table_end:sent.index("晶片法案待簽")]


def test_the_last_row_of_a_list_keeps_its_space_above():
    rows = mail_design._close(mail_design._links(mail_design.parse("<a href=/1>甲</a><a href=/2>乙</a>").tags()))
    assert rows[-1].css["padding"] == "6px 0 0" and "border-bottom" not in rows[-1].css and "border-bottom" in rows[0].css


def test_falls_and_rises_are_coloured_and_zero_is_not():
    kids = mail_design._colour(["費半跌 4.29%、加權漲 2.06%，00662 +0.0%，日期 12-28，近 2.66% 漲幅"])
    assert [(k.text(), k.css["color"]) for k in kids if not isinstance(k, str)] == [
        ("4.29%", brief_theme.DOWN), ("2.06%", brief_theme.UP), ("2.66%", brief_theme.UP)]
    assert [k.text() for k in mail_design._colour(["分別漲 3.26% 與 2.18%，占 5%"]) if not isinstance(k, str)] == ["3.26%", "2.18%"]


def test_a_section_that_would_lose_text_is_left_alone(monkeypatch, capsys):
    monkeypatch.setattr(mail_design, "_news", lambda name, blocks: blocks[:-1])
    page = _mail()
    capsys.readouterr()                      # 量大小時已經套過一次
    sent = polish.display_pass(page)
    assert "台灣本地動態第二則" in sent and "科技板塊脈動第二則" in sent
    assert capsys.readouterr().out.count("mail_design_section_kept") == 4


def test_a_section_that_fails_does_not_stop_the_others(monkeypatch, capsys):
    monkeypatch.setattr(mail_design, "_argument", lambda *a: 1 / 0)
    sent = polish.display_pass(_mail())
    assert "看錯的條件" in sent and "ZeroDivisionError" in capsys.readouterr().out and sent.count("background:#edf3fa;font-size:22px") == 8


def test_other_pages_and_unreadable_pages_go_out_unchanged():
    assert mail_design.apply("<p>極簡信</p>") == "<p>極簡信</p>"
    broken = '<div data-brief=1><p>甲</div>'
    assert mail_design.apply(broken) == broken


def test_scores_line_up_and_the_bookmaker_is_named_once():
    box = email_inline.parse('<div style="margin:8px 0"><b>NBA 近期賽程</b><div style="border-bottom:1px dashed #c5ced8"><span>12/28 07:00</span>　<b>甲 @ 乙</b>'
                             '<div>賭盤：乙 77%(DraftKings 運彩)</div></div><div style="border-bottom:1px dashed #c5ced8"><span>12/28 08:00</span>　<b>丙 @ 丁</b>'
                             "<div>賭盤：丁 60%(DraftKings 運彩)</div></div></div>").tags()
    page = "".join(email_inline.dump(b) for b in mail_design._sports(box))
    assert page.count("DraftKings") == 1 and "乙 77%" in page and "丁 60%" in page
    done = email_inline.parse('<div style="margin:8px 0"><b>最新賽況</b><div><span>12/27 04:30</span> <b>黃蜂</b> 111:107 老鷹</div></div>').tags()
    assert re.search(r"<td align=right width=35%><b>黃蜂</b></td><td align=center width=17%><b>111:107</b></td><td width=35%>老鷹</td>",
                     "".join(email_inline.dump(b) for b in mail_design._sports(done)))


# ---------- 兩張小圖 ----------

def _groups(days=252, **close):
    return [("", [{"key": k, "close": v, "rate": k == "10Y", "window": (days, 100.0, 200.0)} for k, v in close.items()])]


def test_the_year_position_chart_states_its_conclusion():
    page = mail_charts.position(_groups(TAIEX=199.0, SOX=150.0, VIX=101.0, **{"10Y": 200.0}))
    assert "美債 10 年、加權指數接近一年高點，VIX接近一年低點" in page
    assert [r[0] for r in mail_charts.places(_groups(TAIEX=199.0, SOX=150.0, VIX=101.0))] == ["加權指數", "費半", "VIX"]
    assert "-25.0%" in page and "一年最高" in page and "<img" not in page and "position:" not in page
    assert mail_charts.position(_groups(days=200, TAIEX=199.0, SOX=150.0, VIX=101.0)) == ""


@pytest.mark.parametrize("up, flat, down, said", [
    (660, 120, 323, "漲的家數是跌的 2.0 倍"), (300, 100, 700, "跌的家數是漲的 2.3 倍"), (500, 50, 480, "漲跌家數差不多"), (900, 0, 0, "幾乎全面上漲")])
def test_the_breadth_bar_states_its_conclusion(up, flat, down, said):
    page = mail_charts.breadth(up, flat, down, "12/24", "成交金額 <b>5,883 億</b>")
    assert said in page and "12/24 收盤" in page and "成交金額" in page
    assert 98 <= sum(map(int, re.findall(r"<td data-chart width=(\d+)%", page))) <= 102
    assert mail_charts.breadth(0, 0, 0, "") == ""


def test_the_chart_and_the_table_use_the_same_year():
    """外審 PR #140:官方收盤是前一天的時候,歷史裡較晚的高點不可算進來,也不可湊成 253 天。"""
    import datetime as dt
    days = [(dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(300)]
    rows = [(d, 100.0 + i / 10) for i, d in enumerate(days)]
    rows[40] = (days[40], 500.0)                                   # 一年以前的高點
    rows[-1] = (days[-1], 900.0)                                   # 收盤那天之後的資料
    got = market_table.measure(rows, 129.8, days[-2])
    assert got["window"] == (252, 100.0 + 47 / 10, 129.8) and got["rank"] == 100


def test_chart_colours_survive_the_mail_theme():
    """外審 PR #140:統一配色逐個標籤換色,漲跌平三塊曾全部變成深藍。"""
    page = brief_theme.apply(mail_charts.breadth(660, 120, 323, "12/24") + mail_charts.position(_groups(TAIEX=199.0, SOX=150.0, VIX=101.0)))
    for colour, count in ((mail_charts.RED, 1), (mail_charts.GREY, 1), (mail_charts.GREEN, 1), (mail_charts.BLUE, 3), (mail_charts.TRACK, 3)):
        assert page.count(f"background:{colour}") == count, colour


# ---------- 大小、日曆、沒有標籤的字 ----------

def test_the_size_check_measures_the_mail_that_is_sent():
    manifest: dict = {}
    page = audit.build("", _mail(), manifest, mr.compact_inline_styles)
    record = manifest["llm"]["email_html"]
    assert record["html_bytes"] == len(polish.display_pass(page).encode()) > record["stored_bytes"] == len(page.encode())


def test_only_today_is_marked_in_the_calendar():
    page = "<table>" + "".join(f"<tr><td>12/{d}（二）</td><td>事</td></tr>" for d in (1, 8, 10, 15)) + "</table>"
    page = mail_design.dump(mail_design._table(mail_design.parse(page).tags()[0], today="12/1"))
    assert re.findall(r"<tr[^>]*background[^>]*><td>([^<]+)", page) == ["12/1（二）"]


def test_loose_text_becomes_a_paragraph():
    cell = mail_design.parse("<h2>甲</h2><!--x-->開頭<b>粗</b>結尾<p>段</p><b>獨立</b>\n").kids
    flat = mail_design._flat(mail_design.Node("td", "", cell))
    assert [(b.name, b.text()) for b in flat] == [("h2", "甲"), ("div", "開頭粗結尾"), ("p", "段"), ("b", "獨立")]


def test_a_mail_that_would_lose_text_goes_out_as_it_was(monkeypatch, capsys):
    page = _mail()
    monkeypatch.setattr(mail_design, "_flat", lambda cell: cell.tags()[:-1])
    assert mail_design.apply(page) == page and "mail_design_failed:ValueError" in capsys.readouterr().out


# ---------- 連結縮短 ----------

def test_long_redirects_become_the_original_address():
    asked = []

    def resolve(items):
        asked.extend(i["link"] for i in items)
        for i in items:
            i["resolved_url"] = "https://a.example/news?id=1&x=2" if i["link"] == GOOGLE else ""
    other = GOOGLE.replace("CBMi", "CBMj")
    links = link_shorten.find({"SPORTS": {"news": {"NBA": [{"title": "甲", "link": GOOGLE}]}}, "LOCAL_NEWS": {"建設": [{"title": "乙", "link": "https://b.example/1"}]}},
                              f"見 [鉅亨網]({other})", [{"link": GOOGLE.replace("CBMi", "CBMk"), "resolved_url": "https://c.example/9"}], resolve)
    assert asked == [other, GOOGLE] and links == {GOOGLE: "https://a.example/news?id=1&x=2", GOOGLE.replace("CBMi", "CBMk"): "https://c.example/9"}
    page = f'<a href="{GOOGLE}">甲</a><a href="{other}">乙</a>'
    assert link_shorten.apply(page, links) == f'<a href="https://a.example/news?id=1&amp;x=2">甲</a><a href="{other}">乙</a>'
    assert link_shorten.apply(page, None) == page


def test_an_unsafe_answer_is_never_used():
    for bad in ('https://a.example/"onload=1', "javascript:alert(1)", "https://news.google.com/x"):
        assert link_shorten.find({}, f"[甲]({GOOGLE})", [], lambda items: items[0].update(resolved_url=bad)) == {}


def test_a_title_on_its_own_line_stays_bold():
    """週日回顧的第一則把標題放在自己的 div,粗體寫在 div 上;套版型後不可變成一般字(12-28 試排時發現)。"""
    block = mail_design.parse('<ul><li data-item="1"><div style="font-weight:700;">晶片管制擴到維修</div><div>原本以為只限新設備。</div></li></ul>')
    page = "".join(mail_design.dump(b) for b in mail_design._news("本週回顧與下週展望", block.tags()))
    assert re.search(r"<b[^>]*>晶片管制擴到維修</b>", page) and not re.search(r"<b[^>]*>原本以為", page)


# ---------- 不同日子、不同大小的信(第五輪實測) ----------

def _dump(blocks) -> str:
    return "".join(b if isinstance(b, str) else email_inline.dump(b) for b in blocks)


def test_the_headline_list_skips_weak_and_name_only_titles():
    def item(title, grade=""):
        return email_inline.parse(f'<div data-item="1"><div style="font-weight:700">{title}</div><div>內文。</div>{grade}</div>').tags()[0]
    low = '<div style="font-size:13px">把握：低</div>'
    sections = [("世界大事", None, [item("運價指數連續五週走高", low), item("塞爾維亞學生名單贏得總統選舉")]),
                ("科技", None, [item("台積電（2330，晶圓代工）"), item("中國半導體設備進口創下新高")]),
                ("其他類股", None, [item("運價指數連續五週走高", low)])]
    page = _dump(mail_design._headlines(sections))
    assert "塞爾維亞學生名單" in page and "設備進口創下新高" in page and "台積電（2330" not in page
    assert page.count("運價指數") == 1 and "white-space:nowrap" in page      # 只有這一則時仍列出;標籤不可直排


def test_sources_keep_the_same_gap_with_or_without_a_link():
    meta = email_inline.parse('<div style="font-size:13px">來源：<a href="https://a.example">經濟日報</a> Axios <a href="https://b.example">Yahoo股市</a></div>').tags()[0]
    assert mail_design._meta(meta).text() == "來源：經濟日報　Axios　Yahoo股市"


def test_a_title_without_an_address_is_not_an_empty_link():
    rows = email_inline.parse('<a href="">沒有網址的標題</a><a href="https://a.example">有網址的標題</a>').tags()
    page = _dump(mail_design._links(rows))
    assert page.count("<a ") == 1 and "沒有網址的標題" in page


def test_sunday_journals_keep_the_original_titles(capsys):
    group = ('<div style="background:#ffffff"><div><div>心臟科</div><ul><li><a href="https://a.example/1">中文標題一</a><div style="color:#94a3b8">Original title one</div></li>'
             '<li><a href="https://a.example/2">中文標題二</a><div>Original title two</div></li></ul></div></div>')
    page = _dump(mail_design._checked("醫學文獻速報", email_inline.parse(group).tags(), "1/3", []))
    assert "section_kept" not in capsys.readouterr().out and "#94a3b8" not in page
    assert page.index("中文標題一") < page.index("Original title one") < page.index("中文標題二") < page.index("Original title two")


def test_an_untranslated_journal_title_keeps_its_hyphens():
    group = ('<div style="background:#ffffff"><div><div>心臟科</div><ul><li><a href="https://a.example/1">Short- and Long-Term Outcomes - a Trial</a></li>'
             '<li><a href="https://a.example/2">中文標題</a><div>Original title</div></li></ul></div></div>')
    page = _dump(mail_design._checked("醫學文獻速報", email_inline.parse(group).tags(), "1/3", []))
    assert ">Short- and Long-Term Outcomes - a Trial</a>" in page


def test_a_name_only_title_does_not_change_the_first_story():
    story = '<div data-item="1"><div style="font-weight:700">台積電（2330，晶圓代工）</div><div>內文。</div></div>'
    assert "font-size:22px" in _dump(mail_design._news("科技", email_inline.parse(story).tags()))


def test_a_broken_weather_block_does_not_undo_the_whole_design(monkeypatch, capsys):
    monkeypatch.setattr(mail_design, "_weather", lambda node: 1 / 0)
    page = mail_design.apply(_mail())
    out = capsys.readouterr().out
    assert "mail_design_failed" not in out and page != _mail()


def test_tidying_writes_repeated_styles_once_and_keeps_every_word():
    cell = email_inline.parse('<td><table role="presentation"><tr><td width="36" style="color:#111111;font-size:15px">一</td><td style="color:#111111;font-size:15px">甲</td></tr></table>'
                              '<table role="presentation"><tr><td width="36" style="color:#111111;font-size:15px">二</td><td style="color:#111111;font-size:15px">乙</td></tr></table>'
                              '<table><tr><td></td></tr></table><div data-item="1">丙</div></td>').tags()[0]
    before = cell.text()
    mail_tidy.run(cell, cell)
    page = email_inline.dump(cell)
    assert cell.text() == before == "一甲二乙丙"
    assert page.count("#111111") == 1 and page.count("<table") == 2 and page.count("<tr") == 2 and "data-item" not in page


def test_a_table_with_a_header_keeps_its_own_cell_styles():
    table = '<table><tr><th style="text-align:right">欄</th></tr><tr><td style="text-align:right">1</td></tr></table>'
    cell = email_inline.parse(table)
    mail_tidy.run(cell, cell)
    assert email_inline.dump(cell).count("text-align:right") == 2


def test_only_a_mail_near_the_limit_drops_optional_end_tags(monkeypatch):
    page = "<table><tr><td>一</td><td>二</td></tr><tr><td><p>三</p><p>四</p></td></tr></table><ul><li>五</li><li>六</li></ul><p>七</p>尾"
    assert mail_tidy.fit(page) == page
    monkeypatch.setattr(mail_tidy, "BUDGET", 10)
    small = mail_tidy.fit(page)
    assert small == "<table><tr><td>一<td>二<tr><td><p>三<p>四</p></table><ul><li>五<li>六</ul><p>七</p>尾"      # 後面是文字時 </p> 不可省
