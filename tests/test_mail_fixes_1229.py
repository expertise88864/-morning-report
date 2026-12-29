"""2026-12-29 實信的缺陷:每一條都用信裡(或日誌裡)的原句重現。"""
import datetime as dt

import pytest

import ahead
import brief_blocks
import econ_dates
import figure_wording as fw
import index_drivers
import journal_selection
import legacy_actor_guard
import legacy_evidence
import mail_figures
import mail_tables
import news_display_quality
import one_event
import plain_terms
import source_link_policy
from email_inline import parse

DAY = dt.date(2026, 12, 29)


@pytest.mark.parametrize("said, left", [
    ("AI 相關發債 2027 年約 9,400 億美元，高於今年約 6,500 億美元，增幅約 25%。", "AI 相關發債 2027 年約 9,400 億美元，高於今年約 6,500 億美元。"),
    ("目標價由 3,300 元上修至 3,500 元（漲幅 12%）。", "目標價由 3,300 元上修至 3,500 元。"),
    ("目標價由 3,300 元上修至 3,500 元（漲幅 12%，維持買進）。", "目標價由 3,300 元上修至 3,500 元（維持買進）。"),
    ("目標價由 3,300 元上修至 3,500 元，漲幅 12%，維持買進。", "目標價由 3,300 元上修至 3,500 元，維持買進。"),
    ("營收由 900 增至 1,200 億元，增幅 80%。", "營收由 900 增至 1,200 億元。"),
    ("（目標價由 3,300 元上修至 3,500 元，漲幅 12%）。", "（目標價由 3,300 元上修至 3,500 元）。"),
])
def test_wrong_percentage_is_removed(said, left):
    assert fw.percents(said) == left


@pytest.mark.parametrize("right", [
    "目標價由 280 美元下修至 180 美元，降幅 36%，仍維持買進",
    "從 22.83 美元跌到 9.38 美元，跌幅約 59%。",
    "道瓊大漲 1,186 點至 39,381.46 點、漲幅 3.11%。",
    "營收由 900 增至 1,200 億元，增幅 33%。",             # 單位只寫一次
    "資本支出從 6,500 上修至 9,400 億美元，增幅約 45%。",
    "營收由 9,000 萬元增至 1.2 億元，增幅 33%。",
    "營收由 100 億美元增至 3,300 億元，增幅 5%。",      # 幣別不同,不能算
    "2027 年 9,400 億美元，高於今年 6,500 億美元，增幅約 45%。",
])
def test_right_percentage_stays(right):
    assert fw.percents(right) == right


def test_days_are_a_span_unless_they_may_be_a_date():
    assert fw.spans("外資 30 日仍賣超 2330 達 16.4 萬張", DAY) == "外資近 30 日仍賣超 2330 達 16.4 萬張"
    assert fw.spans("外資 30 日仍賣超", dt.date(2026, 12, 31)) == "外資 30 日仍賣超"
    assert fw.spans("外資 28 日賣超 5 億", DAY) == "外資 28 日賣超 5 億"


def test_adr_direction_needs_a_move():
    said = "2330 能否在 5 日內站上 2,155 元，確認 ADR 偏多傳導（觀察期：5 天內）"
    assert fw.adr(said, -0.02) == "2330 能否在 5 日內站上 2,155 元（觀察期：5 天內）"
    assert fw.adr(said, 1.8) == said and fw.adr(said, None) == said
    assert fw.apply(said, {"REPORT_DAY": "2026-12-29", "TSM": {"change_pct": -0.02, "stale": True}}) == said


def test_market_section_keeps_sentences_and_line_breaks():
    """日誌:`mail_table_kept:市場數字:TypeError`,整段退回舊版面。"""
    html = ("<div><table><tr><th>收盤</th><th>1 日</th><th>5 日</th><th>今年</th></tr><tr><td>加權指數</td><td>37,870</td><td>-0.5%</td><td>-1.5%</td><td>+30.8%</td></tr></table>"
            "<div data-chart=1><div>成交金額 <b>5,467 億</b><br>融資餘額 <b>4,177.3 億</b>（-26.6 億）<br>加權跌 171 點，台積電平盤，沒有影響指數；其他股票合計下跌約 0.8%。"
            "<br>市場規則：上市股票目前不能在平盤以下放空（0050 不受限）。</div></div>"
            "<p><b>長線趨勢參考(200 日均線)</b><br>00662 富邦NASDAQ 站上 <span>+1.4%</span><br>2330 台積電 跌破 <span>-6.5%</span></p></div>")
    blocks = parse(html).tags()[0].tags()
    out = mail_tables.rearrange("市場數字", blocks)
    text = "".join(b.text() for b in out)
    assert "漲跌單位：%" in text
    assert "加權跌 171 點" in text and "0050 不受限" in text and "富邦NASDAQ" in text
    assert sum(b.name == "table" or bool(b.all("table")) for b in out) == 3


def test_every_calendar_title_has_a_short_name():
    titles = [row[0] for row in econ_dates.RELEASES.values()] + [row["title"] for row in ahead._DEADLINES]
    today = dt.date(2027, 1, 4)
    bad = [t for t in titles if mail_figures.events([("1/5", t)], today)[dt.date(2027, 1, 5)][0][0] == "見下表"]
    assert not bad, bad


def test_flat_tsmc_is_said_plainly():
    said = index_drivers.text({"drivers": {"points": -171, "tsmc": 0, "rest": -0.8}})
    assert said == "加權跌 171 點，台積電平盤，沒有影響指數；其他股票合計下跌約 0.8%。"


def test_sentence_title_is_not_a_name():
    assert not brief_blocks.name_only("日本教育大臣因募款爭議請辭，替高市內閣拆彈")
    assert brief_blocks.name_only("台積電（2330）")


def test_lede_drops_the_format_label():
    for label in ("理由｜", "**理由**｜", "**理由**：", "理由：", "**理由：**", "**理由｜**"):
        assert ">錢的方向" in brief_blocks.lead("標題", f"{label}錢的方向與夜盤方向相反。")
    for whole in ("**理由｜錢的方向與夜盤方向相反。**", "**理由｜偏多。**"):
        assert "**" not in (out := brief_blocks.lead("標題", whole)) and "理由" not in out


def test_term_with_its_full_name_is_not_explained_again():
    text = "上海出口集裝箱運價指數（SCFI，反映貨櫃現貨運價）連五週上揚。\n接下來看下週 SCFI 是否續漲。"
    assert plain_terms.explain(text) == (text, [])
    assert "SCFI（上海出口貨櫃運價指數）" in plain_terms.explain("下週 SCFI 是否續漲。")[0]


def test_local_topics():
    ok = news_display_quality.relevant
    assert not ok("疫情", "【品傳媒・人物深度專訪】段體佩勾勒文明友善城市願景")
    assert ok("疫情", "台中40多歲民眾沒咳嗽卻驗出潛伏結核感染") and ok("疫情", "彰化新增腸病毒重症")
    assert not ok("建設", "役起精彩人生！北屯51位役男入營 北屯區公所暖心叮嚀")


def test_item_that_says_nothing_new_is_skipped_only_when_enough_remain():
    def items(count):
        return ["**第%d則標題寫一件不同的事%s**：內文第%d件事情的經過與數字各自不同。" % (n, chr(0x4e00 + n) * 6, n) for n in range(count)]
    old = "**台積電 CoPoS 供應鏈成形（延續昨日報導）**：昨日已報導台積電正就 CoPoS 測試。今日無新增事實；接下來看：設備訂單。"
    assert "CoPoS" not in one_event.apply("## 八、科技板塊脈動\n" + "\n\n".join([*items(4), old]))
    assert "CoPoS" in one_event.apply("## 八、科技板塊脈動\n" + "\n\n".join([*items(2), old]))


def test_supplementary_sources_are_linkable():
    quotes = {"EXTRA_NEWS": {"world": [{"link": "https://a.example/1", "zh": {"link": "https://b.example/2"}}, {"link": ["x"]}], "cdc": []}}
    registry = {"N1": {"link": "https://openrouter.ai/x"}, "N2": {"link": "https://unused.example/"}}
    source_link_policy.note_cited(quotes, "Kimi 上架 [OpenRouter](https://openrouter.ai/x)", registry)
    assert source_link_policy.collected_urls(quotes) == {"https://a.example/1", "https://b.example/2", "https://openrouter.ai/x"}


def test_cited_items_reach_the_link_list_through_the_real_path():
    legacy_evidence.reset()
    try:
        number = legacy_evidence.tag({"link": "https://openrouter.ai/x", "title": "Kimi K3.2 Flash 上架", "source_name": "OpenRouter"}).strip()
        quotes = {"REPORT_DAY": "2026-12-29"}
        out = legacy_actor_guard.correct_reader_claims(f"## 八、科技板塊脈動\n**Kimi 上架**：Kimi K3.2 Flash 上架。[OpenRouter]{number}",
                                                       [], origin=next(iter(legacy_actor_guard._LEGACY)), manifest={}, quotes=quotes)
        assert "](https://openrouter.ai/x)" in out and quotes["CITED_URLS"] == ["https://openrouter.ai/x"]
    finally:
        legacy_evidence.reset()


def test_survival_after_cancer_diagnosis():
    assert journal_selection.clean_zh("挪威 1983-2019 年黑色素瘤診斷後的 survival：依腫瘤厚度分層") == "挪威 1983-2019 年黑色素瘤診斷後的存活：依腫瘤厚度分層"
    assert "drug survival" in journal_selection.clean_zh("乾癬生物製劑的 drug survival")
