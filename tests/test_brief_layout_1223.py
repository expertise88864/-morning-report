"""2026-12-23 實信回歸:三個判斷擠成一般文字、來源名稱突然出現、段落停在分號、天氣整塊不見。"""
import re

import brief_blocks as bb
import brief_theme as bt
import market_table as mt
import polymarket_local_elections as pe
import pytest
import weather_dedupe as wd

LEAD = ("台股昨日跌 853.2 點、跌幅 2.16%，收 38,667.49 點，主因是眾院通過晶片出口管制法案後費半 -4.57% 與 ADR -3.06% 同步走弱。"
        "夜盤台指期再跌 0.86%，與美股訊號同向；但外資台指期淨空擴至 105,166 口，追蹤池現貨卻合計買超 23.8 萬張，兩份籌碼資料無法互相確認方向。"
        "類股分布上，半導體與電子零組件法人淨賣超，賣壓集中在權值股的格局與偏空訊號一致。　[自由財經](https://x.example/a)")
CALLS = ["- 加權與 2330 今日位置｜加權下探 38,230 點，2330 合理價 2,107 元｜費半 -4.57% 與夜盤 -0.86% 同向，權值股估值先被打折；"
         "模型估計開盤 38,230 點｜加權開盤站回 38,900 點上方且成交金額放大至 8,000 億元以上",
         "- **今晚事件**｜核心 PCE 高於 0.2% 則成長股再承壓｜市場已估 1 月升息機率近 83%。｜PCE 低於 0.2% 且川普未簽署法案 [鉅亨](https://x.example/b)",
         "3. 籌碼與利率風險｜反彈宜減碼、不宜擴張槓桿｜融資餘額 4,243.3 億元仍增加。｜外資台指期淨空收斂至 9 萬口以內"]
CROSS = "- 跨市場｜費半五日 +9.3%｜加權 +7.1%｜落差仍在｜尚未收斂。　[鉅亨](https://x.example/c)"


def _text(page):
    return re.sub(r"<[^>]+>", "", page)


def test_calls_are_recognised_when_the_model_writes_its_own_topic():
    parts = bb.split_stance("\n".join([LEAD, *CALLS, CROSS]))
    assert [c[0] for c in parts["calls"]] == ["加權與 2330 今日位置：加權下探 38,230 點，2330 合理價 2,107 元",
                                              "今晚事件：核心 PCE 高於 0.2% 則成長股再承壓", "籌碼與利率風險：反彈宜減碼、不宜擴張槓桿"]
    assert parts["calls"][0][2].startswith("加權開盤站回 38,900 點") and parts["rest"] == LEAD
    assert parts["cross"].startswith("費半五日") and "鉅亨" not in parts["cross"]
    page = bb.lead("中性", parts["rest"], []) + bb.calls(parts["calls"])
    assert "｜" not in page and "今天的三個判斷" in page and page.count("什麼情況代表看錯") == 3
    assert not re.search(r">\s*[-*•] ", page) and "模型估計開盤 38,230 點。</div>" in page and "83%。</div>" in page


def test_a_call_without_any_label_and_the_echoed_format_are_handled():
    assert bb.split_stance("- 降低槓桿｜期貨淨空單增加。｜降到 10 萬口以下")["calls"] == [("降低槓桿", "期貨淨空單增加。", "降到 10 萬口以下")]
    echoed = bb.split_stance("- 主題｜結論｜理由｜看錯條件")
    assert echoed["calls"] == [] and echoed["rest"] == ""


@pytest.mark.parametrize("line", ["加權 38,230｜2330 2,107｜0050 89.27", "| 加權 | 38,230 | -1.1% | 中性 |", "外資買超。"])
def test_ordinary_lines_are_not_mistaken_for_calls(line):
    assert bb.split_stance(line) == {"calls": [], "cross": "", "rest": line}


def test_incomplete_calls_read_as_sentences_without_marks():
    page = _text(bb.lead("", bb.split_stance("導言。\n- 今晚事件｜核心 PCE 公布")["rest"], []))
    assert page == "導言。今晚事件。核心 PCE 公布。"


def test_source_names_get_their_own_labelled_line():
    page = bb.lead("中性", LEAD, [])
    assert "一致。</div>" in page and ">來源：自由財經</div>" in page
    assert ">來源：鉅亨</div>" in bb.calls(bb.split_stance(CALLS[1])["calls"])
    assert "來源：" not in bb.lead("中性", "沒有來源的導言。", [])


def test_paragraphs_never_stop_at_a_semicolon():
    long = "外資台指期淨空單擴大到十萬口以上，" * 5 + "籌碼偏空；" + "追蹤池現貨卻合計買超，兩份資料互相矛盾，" * 4 + "方向未定。"
    cut = bb.paragraphs(long)
    assert len(cut) == 2 and all(p.endswith("。") for p in cut)
    assert "".join(cut).replace("。", "") == long.replace("；", "").replace("。", "")
    for page in (bb.lead("中性", LEAD, []), bb.point(long), bb.reading(f"<p>{long}</p>")):
        assert not re.search("；</(?:div|td|li)>", page)
    assert "同向；但外資" in _text(bb.lead("中性", LEAD, []))       # 一般長度的句子連分號都不動


def test_paragraphs_do_not_cut_inside_brackets_or_quotes():
    inside = "節目談到「AI 泡沫破了嗎？」這個問題，並引用外資報告（目標價上修。評等不變）說明多數公司已經修正。" * 2 + "結論是輪動。"
    cut = bb.paragraphs(inside)
    assert len(cut) >= 2 and all(p.count("「") == p.count("」") and p.count("（") == p.count("）") for p in cut)
    assert "".join(cut) == inside
    assert len(bb.paragraphs("（少了右括號的句子也要能分段，不可整段黏在一起不換行。" + "這是下一句的內容說明文字。" * 12)) >= 2


def test_paragraph_gaps_are_wider_than_the_line_gap_after_theming():
    """17px、行高 1.7 的行距留白約 12px;段距要明顯更大,才看得出分段。"""
    lead = bt.apply(bb.lead("中性", LEAD, []))
    item = bt.apply(bb.reading("<p><strong>標題</strong>：" + "先進封裝的需求下修，時程延後會先反映在稼動率。" * 8 + "</p>"))
    assert "margin-bottom:18px" in lead and "margin-top:14px" in item and "line-height:1.7;" in lead
    assert "color:#12305a" in item and "padding:0 0 24px" in item


def test_market_note_is_split_and_prediction_outcomes_get_their_own_line():
    page = mt.render({"MACRO": {"SPX": {}}, "TAIEX_PRED": {"last_close": 38667.0}}, reading="費半五日大漲，加權落後，顯示權值股尚未跟上美股定價。" * 6)
    assert page.count("怎麼讀") == 1 and page.count("margin-top:16px") >= 2
    row = pe.render_pulse([{"label": "Fed", "detail": "升息1碼 84.5%(0pp)・利率不變 14.5%(0pp)・<b>約翰・史密斯</b> 1%"}])
    assert "84.5%(0pp)<br>利率不變 14.5%(0pp)<br>&lt;b&gt;約翰・史密斯" in row


def test_weather_is_fetched_again_only_when_a_place_is_missing():
    calls = []

    def fetch(result):
        def run():
            calls.append(1)
            if isinstance(result, Exception):
                raise result
            return result
        return run
    both, one = [{"name": "彰化市"}, {"name": "台中北區"}], [{"name": "彰化市"}]
    quotes = {"WEATHER": both}
    wd.refetch(quotes, fetch([]), ["彰化市", "台中北區"])
    assert calls == [] and quotes["WEATHER"] == both
    for before, got, after in ((one, both, both), ([], both, both), (one, [], one), (one, OSError("429"), one)):
        quotes = {"WEATHER": before}
        wd.refetch(quotes, fetch(got), ["彰化市", "台中北區"])
        assert quotes["WEATHER"] == after
    assert len(calls) == 4
