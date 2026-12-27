# -*- coding: utf-8 -*-
"""2026-12-22 使用者選定的新版版面:配色、前段區塊、跨市場表與預測檢討。"""
import datetime as dt
import json
import re

import pytest

import brief_blocks as bb
import brief_theme as bt
import deep_read as dr
import forecast_review as fr
import market_table as mt
import morning_report as mr


def test_theme_maps_every_inline_colour_to_the_palette_and_is_idempotent():
    page = ('<h2 style="background:#e0f2fe;color:#0f172a;font-size:20px;">標題</h2>'
            '<td style="color:#dc2626;font-size:13.5px;border-radius:8px;border:1px solid #bae6fd;">漲</td>'
            '<td style="color:#16a34a;background:linear-gradient(135deg,#0284c7,#0ea5e9);">跌</td>'
            '<div data-chart style="background:#b9c6d8;height:9px;"></div><a href="https://x.example/#fff000">源</a>')
    out = bt.apply(page)
    styles = " ".join(re.findall(r'style="([^"]*)"', re.sub(r"<div data-chart[^>]*>", "", out)))
    assert set(re.findall(r"#[0-9a-f]{6}", styles)) <= bt.PALETTE
    assert f"color:{bt.UP}" in out and f"color:{bt.DOWN}" in out
    assert "border-radius" not in out and "gradient" not in out
    assert "background:#b9c6d8" in out and 'href="https://x.example/#fff000"' in out
    assert bt.apply(out) == out
    assert re.sub(r"<[^>]+>", "", out) == re.sub(r"<[^>]+>", "", page)


def test_theme_keeps_the_hidden_preheader_hidden():
    page = '<div style="display:none;font-size:1px;color:#ffffff;mso-hide:all;">預覽</div>'
    assert "display:none" in bt.apply(page) and "font-size:1px" in bt.apply(page)


STANCE = ("昨天加權上漲 2.82%。\n- 判斷｜開高有限｜ADR 上漲 0.84%。｜站上 2,234 元\n"
          "- **判斷｜看通膨｜理由：核心 PCE 高於預期會壓評價。｜看錯條件：低於 0.2%**\n"
          "- 判斷｜降低槓桿｜期貨淨空單增加。｜降到 10 萬口以下\n- 跨市場｜費半與利率同漲。")


def test_stance_splits_into_lead_three_calls_and_cross_market():
    parts = bb.split_stance(STANCE)
    assert parts["rest"] == "昨天加權上漲 2.82%。" and parts["cross"] == "費半與利率同漲。"
    assert [c[0] for c in parts["calls"]] == ["開高有限", "看通膨", "降低槓桿"]
    assert parts["calls"][1] == ("看通膨", "核心 PCE 高於預期會壓評價。", "", "低於 0.2%")
    page = bb.calls(parts["calls"])
    assert "今天的判斷" in page and page.count("看錯的條件") == 3 and "反面證據" not in page


def test_malformed_calls_stay_visible_and_the_echoed_format_line_is_dropped():
    parts = bb.split_stance("導言。\n- 判斷｜結論｜理由｜看錯條件\n- 判斷｜只有結論｜沒有寫條件")
    assert parts["calls"] == [] and "只有結論。沒有寫條件。" in parts["rest"]
    assert "看錯條件" not in parts["rest"] and bb.calls([]) == ""


def test_big_move_line_is_not_repeated_when_the_lead_already_says_it():
    first = "昨日台股大幅波動:加權 +2.82%、上漲家數佔 79.6%。"
    assert bb.split_stance(first + "\n昨天加權上漲 2.82%。")["rest"] == "昨天加權上漲 2.82%。"
    assert "大幅波動" in bb.split_stance(first + "\n外資買超。")["rest"]


def test_model_text_is_escaped_in_every_front_block():
    bad = "<script>x</script>"
    pages = (bb.lead(bad, bad), bb.calls([(bad, bad, bad, bad)], bad), dr.render(dr.parse(f"- 重點｜{bad}｜{bad}\n  發生什麼｜{bad}"), str),
             mt.render({"MACRO": {"SOX": {"close": 10.0}}}, reading=bad, notes=(bad,)))
    assert all("<script>" not in p and "&lt;script&gt;" in p for p in pages)


SCENE = ("## 七、昨夜三大重點\n- 甲\n\n## 七之三、未來 48 小時關鍵事件情境\n12 月 23 日 21:30｜核心 PCE｜預期 0.2%｜前值 0.3%\n"
         "- 情境｜低於 0.2%｜殖利率回落｜電子續強\n- 情境｜等於 0.2%｜持平｜看籌碼\n- 情境｜高於 0.2%｜殖利率升｜半導體修正\n\n## 八、科技板塊脈動\n乙")


def test_scenarios_become_a_three_row_table_and_leave_the_body():
    left, page = bb.take_scenarios(SCENE)
    assert "情境" not in left and "## 七、昨夜三大重點" in left and "## 八、科技板塊脈動" in left
    assert page.count("<tr") == 4 and "核心 PCE" in page and "電子續強" in page


def test_incomplete_or_prose_scenarios_stay_hidden():
    """10/16 使用者要求隱藏長篇情境;只有完整的三列表格才顯示。"""
    for text in (SCENE.replace("- 情境｜等於 0.2%｜持平｜看籌碼\n", ""),
                 "## 七之三、未來 48 小時關鍵事件情境\n若通膨偏高,則股市承壓。\n\n## 八、科技板塊脈動\n乙"):
        left, page = bb.take_scenarios(text)
        assert page == "" and "七之三" not in left and "乙" in left
    assert bb.take_scenarios("## 八、科技\n乙") == ("## 八、科技\n乙", "")


NEWS = ('<ul style="margin:14px 0 18px;padding-left:24px;"><li><strong>台積電（2330，全球晶圓代工龍頭（先進製程））公布財測</strong>：'
        + "先進封裝的需求下修，時程延後會先反映在稼動率與擴產節奏上面。" * 5
        + '這裡有<strong>粗體。還沒結束</strong>的句子。<strong>[B 級・信心:中]</strong>　<a href="https://x.example/a">科技新報</a> CMoney</li></ul>')


def _text(page):
    return re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", page))


def test_news_items_get_a_title_line_short_paragraphs_and_a_source_line():
    out = bb.reading(NEWS)
    assert ">台積電（2330）公布財測</div>" in out and ">全球晶圓代工龍頭（先進製程）</div>" in out
    paragraphs = re.findall(r'<div style="margin-top:\d+px;">(.*?)</div>', out)
    assert len(paragraphs) >= 2 and all(len(_text(p)) <= bb._PARA_MAX + bb._PARA_MIN for p in paragraphs)
    assert all(p.endswith("。") for p in paragraphs) and "<strong>粗體。還沒結束</strong>" in out   # 粗體裡面不切
    assert '把握：中　來源：<a href="https://x.example/a">科技新報</a> CMoney</div>' in out
    assert "list-style:none" in out and out.count("<li") == out.count("</li>") == 1
    # 只重新排列:正文逐字相同
    body = "先進封裝的需求下修，時程延後會先反映在稼動率與擴產節奏上面。" * 5
    assert body in _text(out)


def test_short_lines_and_items_without_title_or_source_keep_their_words():
    assert _text(bb.reading("<p>今日無重大事件。</p>")) == "今日無重大事件。"
    plain = "<p>" + "沒有標題也沒有來源的一段話，照樣要完整顯示在信裡面。" * 4 + "</p>"
    assert _text(bb.reading(plain)) == _text(plain)
    link = '<p>' + "這一段的來源沒有可信度標記，只有連結放在最後面的位置。" * 3 + '　<a href="https://x.example/b">中央社</a></p>'
    assert "中央社</a></div>" in bb.reading(link) and _text(bb.reading(link)).replace("來源：", "") == _text(link)


def test_podcast_points_break_long_sentences_and_escape_text():
    out = bb.point("AI 眼鏡：<b>" + "上半年全球出貨量大幅成長，主流機種市佔很高" * 4 + "；下一階段競爭延伸到作業系統與應用服務的整合能力上面，廠商各自布局。")
    assert out.startswith("<b>AI 眼鏡：</b>") and "&lt;b&gt;" in out and out.count("<div") == 1
    assert bb.point("") == ""


def test_reading_sizes_are_large_enough_for_phones():
    prose = bt.apply('<div style="margin-top:8px;font-size:13px;line-height:1.8;">內文</div>')
    assert "font-size:16px" in prose and "line-height:1.8" in prose      # 留白的 8px 不會被當成字級
    assert "font-size:13px" in bt.apply('<div style="font-size:11px;">註</div>')
    page = '<div style="border:1px solid #e2e8f0;padding:6px 16px;background:#ffffff;">x</div>'
    assert "border" not in bt.apply(page) and "padding" not in bt.apply(page)
    assert bt.apply(prose) == prose


def test_the_mail_sets_a_chinese_reading_font_on_the_content_and_keeps_body_size_on_phones():
    page = mr.render_html({"MACRO": {"SOX": {"close": 10126.0, "prev_close": 10197.0}}}, {"error": "x"}, {"error": "x"},
                          "x", "2026-12-22", "每日報")
    assert 'lang="zh-Hant-TW"' in page or "lang=zh-Hant-TW" in page
    assert "PingFang TC" in page and "Noto Sans TC" in page
    assert "mail-wide" not in page and "font-size:15px!important;line-height:1.7" not in page


def _series(n=300, start=100.0, step=0.1):
    import datetime as dt
    day, out = dt.date(2025, 9, 1), []
    while len(out) < n:
        if day.weekday() < 5:
            out.append((day.isoformat(), round(start + step * len(out), 4)))
        day += dt.timedelta(days=1)
    return out


def test_period_changes_never_use_the_same_day_as_the_base():
    rows = _series()
    day, close = rows[-1]
    want = rows[-2][1]
    for history in (rows, rows[:-1]):          # 歷史含不含當天,答案都要一樣
        got = mt.measure(history, close, day)
        assert got["d1"] == (close, want) and got["d5"] == (close, rows[-6][1])
        assert got["ytd"][1] == [v for d, v in rows if d < "2026"][-1] and got["rank"] == 100
    assert mt.measure(rows[:10], close, day) == {}


def test_market_table_shows_rates_in_basis_points_and_skips_missing_rows():
    quotes = {"MACRO": {"10Y": {"close": 5.01, "prev_close": 4.98}, "SOX": {"close": 10126.0, "prev_close": 10197.0},
                        "GOLD": {"error": "x"}}}
    page = mt.render(quotes)
    assert "+3bp" in page and "5.01%" in page and "-0.7%" in page
    assert "黃金" not in page and "加權指數" not in page
    assert page.count("–") >= 4                # 沒有歷史:期間欄留白,不編數字
    assert mt.render({}) == ""


def test_stale_adr_is_announced_not_shown_as_today():
    quotes = {"TSM": {"ticker": "TSM", "close": 358.0, "prev_close": 355.0, "stale": True, "date": "2026-12-18"}}
    assert mt.rows(quotes) == []
    page = mr.render_html(quotes, {"error": "x"}, {"error": "x"}, "x", "2026-12-22", "每日報")
    assert "台積電 ADR 行情未更新（觀測日 2026-12-18）" in page and "358.0" not in page


def _history(n=30, pred=101.0, actual=102.0, prev=100.0):
    import datetime as dt
    first = dt.date(2026, 10, 1)
    return [{"target_session_date": (first + dt.timedelta(days=i)).isoformat(), "weighted_final_2330": pred,
             "actual_open_2330": actual, "prev_close_2330": prev} for i in range(n)]


def test_forecast_review_compares_with_using_the_previous_close():
    got = fr.review(_history(), "2026-12-22")["台積電"]
    assert got["n"] == 30 and got["hit"] == 100
    assert round(got["mae"], 2) == 0.98 and round(got["naive"], 2) == 1.96
    assert fr.review(_history(10), "2026-12-22") == {}
    assert fr.review(_history(), "2026-10-05") == {}           # 今天與未來不算


def test_a_worse_than_naive_forecast_says_so():
    page = fr.render(_history(pred=99.0, actual=100.5), [("台積電", 100.0, 101.0, "")], "2026-12-22")
    assert "台積電的平均誤差高於直接用昨收，點位只供參考。" in page and "12/22（二）開盤預估" in page


def test_split_scale_mismatch_is_not_counted_as_an_error():
    rows = _history()
    rows[-1]["actual_open_2330"] = 20.4        # 分割後的刻度
    assert fr.review(rows, "2026-12-22")["台積電"]["n"] == 29


def test_previous_close_backfill_survives_a_failed_source_and_does_not_repeat():
    rows = [{k: v for k, v in r.items() if k != "prev_close_2330"} for r in _history(3)]
    series = {"2026-09-30": 100.0, "2026-10-01": 102.0, "2026-10-02": 103.0, "2026-10-03": 104.0}
    assert fr.backfill_prev(rows, lambda s, p: 1 / 0) == 0
    assert fr.backfill_prev(rows, lambda s, p: series) == 3
    assert [r["prev_close_2330"] for r in rows] == [100.0, 102.0, 103.0]
    assert fr.backfill_prev(rows, lambda s, p: 1 / 0) == 0


def test_the_mail_puts_weather_first_then_forecast_conclusion_and_calls():
    quotes = {"STANCE_PY": {"total": 3, "label": "中性"},
              "WEATHER": [{"name": "彰化市", "t_min": 11, "t_max": 22, "label": "有霧", "rain_prob": 0, "week": []}]}
    analysis = "## 十一、我的明確立場\n> **立場：中性**\n" + STANCE + "\n\n## 十二、一句話總結\n中性，不追高"
    page = mr.render_html(quotes, {"error": "x"}, {"mid": 2212.0, "last_2330": 2195.0}, analysis, "2026-12-22", "每日報")
    order = [page.find(w) for w in ("台股晨報</h1>", "彰化市", "開盤預估", ">不追高</div>", "開盤之後往哪走", "今天的判斷")]   # 2026-12-27 使用者:預估表往前
    assert -1 not in order and order == sorted(order)
    assert "判斷｜" not in page


def test_the_prompt_asks_for_exactly_what_the_renderer_reads():
    assert bb.STANCE_LINES in mr._STANCE_FORMAT_BLOCK
    for line in bb.STANCE_LINES.splitlines():
        if line.startswith("- 判斷"):
            assert bb._CALL.match(line)
        if line.startswith("- 跨市場"):
            assert bb._CROSS.match(line)
    assert "- 情境｜" in bb.NEWS_LAYOUT and "同一件事全信只寫一次" in bb.NEWS_LAYOUT


# ---- 外審 PR #104 第 1 輪 ----
ITEM = ("**台積電（2330，全球晶圓代工龍頭，先進製程市佔逾九成）公布財測**：" + "先進封裝的需求下修，時程延後會先反映在稼動率與擴產節奏上面。" * 4
        + " **[B 級・信心:中]**　[科技新報](https://x.example/a)")


@pytest.mark.parametrize("linked_by_model", [True, False])
def test_rearranged_news_is_still_remembered_for_the_next_day(tmp_path, linked_by_model):
    """新聞改排後,寄出後的跨日回顧仍要找得到(否則隔天「敘事變化」無從比較)。"""
    import fallback_recap_runtime as runtime
    shown = "## 八、科技板塊脈動\n" + ITEM + "\n\n## 九、其他類股資訊\n- " + ITEM.replace("2330", "2454") + "\n"
    quotes = {"MACRO": {}, "NEWS_MEMORY": [{"url": "https://x.example/a"}]}
    page = mr.render_html(quotes, {"error": "x"}, {"error": "x"}, shown, "2026-12-22", "每日報")
    assert page.count('data-item="1"') == 2
    # 模型沒有自己附網址時,由寄出的信裡取回
    text = shown if linked_by_model else shown.replace("(https://x.example/a)", "")
    context = {"text": text, "news": [{"link": "https://x.example/a"}], "date": "2026-12-22", "origin": "legacy_primary"}
    writes, manifest = [], {}
    runtime.delivered(page, context, tmp_path / "recap.json", manifest, lambda _, body: writes.append(json.loads(body)))
    items = writes[-1]["legacy_report"]["items"]
    assert len(items) == 2 and manifest["llm"]["fallback_recap_items"] == 2
    assert all("公布財測" in i["statement"] and i["source_urls"] == ["https://x.example/a"] for i in items)


def _days(start, n):
    day, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += dt.timedelta(days=1)
    return out


def test_year_to_date_restarts_on_the_first_session_of_the_year():
    days = [d for d in _days("2025-12-01", 300) if d <= "2027-01-04" and d != "2027-01-01"]
    series = [(d, 100.0 if d < "2026-01-01" else 200.0) for d in days[:-1]] + [("2027-01-04", 210.0)]
    assert mt.measure(series, 210.0)["ytd"] == (210.0, 200.0)
    assert mt.measure(series, 210.0, "2027-01-04")["ytd"] == (210.0, 200.0)


def test_the_base_uses_the_session_of_the_displayed_close():
    days = _days("2026-10-01", 60)
    series = [(d, 30.0 + i / 1000) for i, d in enumerate(days)]
    # 官方匯率比 Yahoo 舊一天:同一天與更新的都不能當基準
    late = {"MACRO": {"USDTWD": {"close": 30.05, "prev_close": 30.0, "observed_on": days[-2]}}, "MARKET_HISTORY": {"USDTWD": series}}
    assert mt.measure(series, *mt._known(late, "USDTWD")[::2])["d1"][1] == series[-3][1]
    # 亞股比 Yahoo 日線新一天、漲跌又小:最後一筆日線是有效的前一日,不可丟掉
    early = {"MACRO": {"N225": {"close": series[-1][1], "prev_close": series[-1][1], "observed_on": "2027-06-01"}}}
    assert mt.measure(series, *mt._known(early, "N225")[::2])["d5"][1] == series[-5][1]


def test_lead_keeps_comparison_signs_and_long_bold_text():
    out = bb.lead("一句話", "VIX < 15 顯示市場偏樂觀。" + "**" + "外資期貨空單續增。" * 14 + "**")
    assert "VIX &lt; 15" in out and "**" not in out and out.count("<b>") == out.count("</b>")
    assert bb.paragraphs("VIX < 15 樂觀。") == ["VIX < 15 樂觀。"]


def test_pre_split_records_get_a_previous_close_on_their_own_scale():
    history = [{"target_session_date": "2026-05-15", "actual_open_00662": 120.05},
               {"target_session_date": "2026-11-18", "actual_open_00662": 23.5}]
    closes = {"2026-05-14": 24.0, "2026-05-15": 24.1, "2026-11-17": 23.4, "2026-11-18": 23.6}
    fr.backfill_prev(history, lambda symbol, span: closes)
    assert [r["prev_close_00662"] for r in history] == [120.0, 23.4]


def test_the_day_count_matches_the_days_that_were_averaged():
    days = _days("2026-06-01", 60)
    history = [{"target_session_date": d, "weighted_final_2330": 100.0, "actual_open_2330": 101.0,
                **({"prev_close_2330": 99.0} if i >= 35 else {})} for i, d in enumerate(days)]
    assert fr.review(history, "2026-12-22")["台積電"]["n"] == 25


def test_the_grade_note_survives_a_heading_with_a_small_second_line():
    import report_polish
    page = '<div data-brief="1"></div><h2 style="x">八、科技板塊脈動（半導體／AI）</h2><p>內文</p><h2>九、其他類股資訊</h2>'
    out = report_polish.display_pass(page)
    assert out.count("把握＝") == 1 and out.index("把握＝") < out.index("內文")
