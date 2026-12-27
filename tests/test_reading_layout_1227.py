# -*- coding: utf-8 -*-
"""第四階段版面:預估表往前、標題寫出發生什麼、核心分界、結構樣式留在行內(2026-12-27 使用者核可)。"""
import re

import pytest

import brief_blocks as bb
import email_content_audit as ea
import email_mobile
import email_style_dictionary as styles
import morning_report as mr
import render_utils as ru
import report_polish as polish


@pytest.mark.parametrize("title, expected", [
    ("台積電（2330）", True), ("【汽車｜台灣】和泰車（2207）", True), ("台股 AI 伺服器與載板族群", True), ("電動車供應鏈", True),
    ("AI 模型競賽（推論成本曲線）", False), ("輝達占台積電營收 22%", False), ("美參院通過晶片管制法案", False),
    ("伊朗指責美國空襲伊拉克", False), ("中信金（2891）擬發行次順位債", False), ("", False),
])
def test_titles_that_only_name_a_company_are_recognised(title, expected):
    assert bb.name_only(title) is expected


def _news(title, first, rest="董事會將在 1 月討論，核准後才會認列在資本支出。供應商的營收要等設備進廠。"):
    return f'<p><strong>{title}</strong>：{first}{rest}　<a href="https://a.example/1">中央社</a></p>'


def test_the_first_sentence_becomes_the_headline_without_losing_a_word():
    page = bb.reading(_news("台積電（2330，全球晶圓代工龍頭）", "公司宣布在台中再蓋兩座廠。"))
    head = re.search(r'font-weight:700[^>]*>([^<]+)</div>', page)[1]
    assert head == "公司宣布在台中再蓋兩座廠"
    assert page.index("台積電（2330）") < page.index("公司宣布") and "全球晶圓代工龍頭" in page
    assert page.count("公司宣布在台中再蓋兩座廠") == 1 and "供應商的營收要等設備進廠" in page


def test_the_only_sentence_before_what_to_watch_stays_in_the_body():
    """兩句的新聞:第一句搬走後只剩「接下來看」,連它的小標都會不見(外審 PR #124)。"""
    page = bb.reading(_news("台積電（2330）", "公司宣布在台中再蓋兩座廠。", "接下來看：1 月董事會的核准進度，以及後續資本支出怎麼規劃，供應商何時開始認列營收。"))
    assert re.search(r'font-weight:700[^>]*>([^<]+)</div>', page)[1] == "台積電（2330）"
    assert "公司宣布在台中再蓋兩座廠。" in page and ">接下來看</b>　1 月董事會" in page
    longer = bb.reading(_news("台積電（2330）", "公司宣布在台中再蓋兩座廠。", "供應商的營收要等設備進廠。接下來看：1 月董事會的核准進度，以及後續資本支出怎麼規劃。"))
    assert re.search(r'font-weight:700[^>]*>([^<]+)</div>', longer)[1] == "公司宣布在台中再蓋兩座廠"
    assert "供應商的營收要等設備進廠。" in longer and ">接下來看</b>" in longer


@pytest.mark.parametrize("title, first", [
    ("台積電（2330）擴大投資", "公司宣布在台中再蓋兩座廠。"),                      # 已經寫了變化
    ("台積電（2330）", "公司宣布在台中再蓋兩座廠，" + "並把原本規劃的時程往前移動兩季，" * 3 + "以因應需求。"),   # 太長
    ("台積電（2330）", '公司<a href="https://a.example/2">宣布</a>再蓋兩座廠。'),            # 含連結
])
def test_other_titles_stay_as_written(title, first):
    page = bb.reading(_news(title, first))
    assert re.search(r'font-weight:700[^>]*>([^<]+)</div>', page)[1] == title


def _letter(sections):
    return '<html><head></head><body><div data-brief="1">12/28</div><h1>台股晨報</h1>' + "".join(
        f"<h2>{name}</h2>{body}" for name, body in sections) + "</body></html>"


CORE = [("一分鐘版", "字" * 300), ("今天的判斷", "字" * 600), ("昨夜三大重點", "字" * 600), ("市場數字", "字" * 300)]
REST = [("世界大事速覽", '<div data-item="1">' + "字" * 300 + "</div>" + '<div data-item="1">' + "字" * 300 + "</div>"),
        ("科技板塊脈動", '<div data-item="1">字</div>'), ("體育快訊（NBA）", "字" * 300)]


def test_the_core_ends_with_a_divider_that_lists_what_follows():
    page = bb.plain_headings(_letter(CORE + REST))
    assert "重點約 1 分　核心約 6 分　全部約 9 分" in page
    assert page.index("市場數字") < page.index("核心到這裡") < page.index("<h2>世界大事")
    assert "挑想看的讀：世界大事 2 則、科技、體育快訊。" in page
    assert bb.plain_headings(page).count("核心到這裡") == 1


def test_no_divider_when_there_is_little_after_the_core():
    for page in (_letter(CORE + REST[:1]), _letter([("本週回顧", "字"), *REST]), _letter(CORE + REST).replace(' data-brief="1"', "")):
        assert "核心到這裡" not in bb.plain_headings(page)


def test_the_sunday_digest_has_no_core_and_keeps_its_structure():
    """週日第一段就是「接下來的日子」,本週回顧不是可以跳過的部分(外審 PR #124)。"""
    page = mr.render_weekend_digest_html("2026-12-27 (Sun)", "", "<h2>體育快訊</h2>" + "字" * 90, "<h2>Podcast</h2>" + "字" * 90, "<h2>醫學新知</h2>字",
                                         "<h2>接下來的日子</h2>字", week_review_html="<h2>本週預測回顧</h2>字<h2>本週回顧與下週展望</h2>" + "字" * 90)
    shown = polish.display_pass(page)
    assert "本週回顧與下週展望" in shown and "核心到這裡" not in shown and "重點約" not in shown
    assert mr._RUN_MANIFEST["llm"]["email_html"]["structure_inline"] == "structural"
    heads = re.findall(r"<h2\b[^>]*>", _no_sheet(page))
    assert len(heads) >= 5 and all("font-weight:700" in h for h in heads)


def test_a_minus_sign_never_starts_a_line():
    assert email_mobile.full_width("<b>費半近 5 日 -4.43%</b>") == "<b>費半近 5 日\u00a0-4.43%</b>"
    assert email_mobile.full_width("<i title='漲 -1'>A - B</i>") == "<i title='漲 -1'>A - B</i>"


STYLE = "margin:0 0 20px;border-bottom:1px solid #c5ced8;color:#b4232a;font-weight:700;padding:2px 3px 4px;letter-spacing:0;"


def _page(count):
    return "<html><head></head><body>" + f'<div style="{STYLE}">上漲</div>' * count + "</body></html>"


def _no_sheet(page):
    return re.sub(r"<style.*?</style>", "", page, flags=re.S)


def test_structure_survives_when_the_mail_app_drops_the_stylesheet():
    manifest = {}
    page = _no_sheet(ea.build("", _page(40), manifest, ru.compact_inline_styles))
    for kept in ("font-weight:700", "color:#b4232a", "border-bottom:1px solid #c5ced8", "margin:0 0 20px"):
        assert page.count(kept) == 40, kept
    assert manifest["llm"]["email_html"]["structure_inline"] == "structural"


def test_a_long_letter_keeps_less_inline_so_gmail_does_not_clip_it(monkeypatch):
    sizes = {n: len(ea.finalize("", ru.compact_inline_styles(_page(400), keep=k), {}, k).encode())
             for n, k in (("structural", styles.structural), ("headings_only", styles.headings_only), ("", None))}
    assert sizes["structural"] > sizes["headings_only"] > sizes[""]
    monkeypatch.setattr(ea, "INLINE_LIMITS", (("structural", 10**9), ("headings_only", 10**9)))
    page = ea.build("", _page(400), {}, ru.compact_inline_styles, sizes[""] + 1)     # 會刪內容的模式:先放棄行內樣式
    assert len(page.encode()) == sizes[""]
    for limits, expected in (((sizes["structural"] - 1, sizes["headings_only"]), "headings_only"),
                             ((1, 1), "")):
        manifest = {}
        monkeypatch.setattr(ea, "INLINE_LIMITS", tuple(zip(("structural", "headings_only"), limits)))
        page = ea.build("", _page(400), manifest, ru.compact_inline_styles)
        assert manifest["llm"]["email_html"]["structure_inline"] == expected and len(page.encode()) == sizes[expected]
        assert _no_sheet(page).count("上漲") == 400


@pytest.mark.parametrize("summary, want", [
    ("中性，2330 近 2,042 元不追高、槓桿先降", "第一則重點的標題"),                 # 曾印成「2330 近 2」
    ("中性，2330 收在 2,042 元、外資回補，槓桿先降", "2330 收在 2,042 元、外資回補"),
    ("立場資料不足：週一觀望，等外資現貨連買再動作。", "第一則重點的標題"),
])
def test_the_headline_never_breaks_a_number_or_keeps_half_a_sentence(summary, want):
    assert bb.headline(summary, "第一則重點的標題") == want


def test_long_local_links_stay_clickable_and_missing_ones_are_plain_text():
    url = "https://news.google.com/rss/articles/" + "A" * 900 + "?oc=5"
    out = mr._render_local_news_html({"建設": [{"title": "長網址", "link": url}, {"title": "壞網址", "link": "javascript:1"}]})
    assert f"href='{url}'" in out and "href=''" not in out and "壞網址" in out
