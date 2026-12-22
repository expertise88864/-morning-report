# -*- coding: utf-8 -*-
"""2026-12-22 使用者選定的新版版面:配色、前段區塊、跨市場表與預測檢討。"""
import re

import brief_blocks as bb
import brief_theme as bt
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
    assert parts["calls"][1] == ("看通膨", "核心 PCE 高於預期會壓評價。", "低於 0.2%")
    page = bb.calls(parts["calls"])
    assert "今天的三個判斷" in page and page.count("什麼情況代表看錯") == 3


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
    pages = (bb.lead(bad, bad, [(bad, bad, None)]), bb.calls([(bad, bad, bad)]),
             mt.render({"MACRO": {"SOX": {"close": 10.0}}}, reading=bad, notes=(bad,)))
    assert all("<script>" not in p and "&lt;script&gt;" in p for p in pages)


SCENE = ("## 七、昨夜三大重點\n- 甲\n\n## 七之三、未來 48 小時關鍵事件情境\n12 月 23 日 21:30｜核心 PCE｜預期 0.2%｜前值 0.3%\n"
         "- 情境｜低於 0.2%｜殖利率回落｜電子續強\n- 情境｜等於 0.2%｜持平｜看籌碼\n- 情境｜高於 0.2%｜殖利率升｜半導體修正\n\n## 八、科技板塊脈動\n乙")


def test_scenarios_become_a_three_row_table_and_leave_the_body():
    left, page = bb.take_scenarios(SCENE)
    assert "情境" not in left and "## 七、昨夜三大重點" in left and "## 八、科技板塊脈動" in left
    assert page.count("<tr>") == 4 and "核心 PCE" in page and "電子續強" in page


def test_incomplete_or_prose_scenarios_stay_hidden():
    """10/16 使用者要求隱藏長篇情境;只有完整的三列表格才顯示。"""
    for text in (SCENE.replace("- 情境｜等於 0.2%｜持平｜看籌碼\n", ""),
                 "## 七之三、未來 48 小時關鍵事件情境\n若通膨偏高,則股市承壓。\n\n## 八、科技板塊脈動\n乙"):
        left, page = bb.take_scenarios(text)
        assert page == "" and "七之三" not in left and "乙" in left
    assert bb.take_scenarios("## 八、科技\n乙") == ("## 八、科技\n乙", "")


def test_news_labels_split_only_in_the_agreed_order():
    good = "<li><strong>標題</strong>：事實：甲。影響：乙。觀察：丙。</li>"
    out = bb.label_rows(good)
    assert out.count("<br>") == 3 and "標題</strong><br>" in out
    for same in ("<p>對毛利的影響：有限。</p>", "<p>影響：乙。事實：甲。觀察：丙。</p>",
                 "<p>事實：甲，對毛利的影響：乙。觀察：丙。</p>"):
        assert bb.label_rows(same) == same


def test_grade_tags_become_small_grey_notes():
    out = bb.label_rows("<p>內文。<strong>[A 級・信心:中]</strong><strong>重點</strong></p>")
    assert out.count("<strong>") == 1 and ">[A 級・信心:中]</span>" in out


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
    assert page.count("–") >= 6                # 沒有歷史:期間欄留白,不編數字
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
    assert "台積電的平均誤差高於直接用昨收，點位只供參考。" in page and "2026-12-22 開盤預估" in page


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


def test_the_mail_puts_weather_first_then_conclusion_calls_and_forecast():
    quotes = {"STANCE_PY": {"total": 3, "label": "中性"},
              "WEATHER": [{"name": "彰化市", "t_min": 11, "t_max": 22, "label": "有霧", "rain_prob": 0, "week": []}]}
    analysis = "## 十一、我的明確立場\n> **立場：中性**\n" + STANCE + "\n\n## 十二、一句話總結\n中性，不追高"
    page = mr.render_html(quotes, {"error": "x"}, {"mid": 2212.0, "last_2330": 2195.0}, analysis, "2026-12-22", "每日報")
    order = [page.find(w) for w in ("台股晨報</h1>", "彰化市", "中性，不追高", "今天的三個判斷", "預測與檢討")]
    assert -1 not in order and order == sorted(order)
    assert "判斷｜" not in page


def test_the_prompt_asks_for_exactly_what_the_renderer_reads():
    assert bb.STANCE_LINES in mr._STANCE_FORMAT_BLOCK
    for line in bb.STANCE_LINES.splitlines():
        if line.startswith("- 判斷"):
            assert bb._CALL.match(line)
        if line.startswith("- 跨市場"):
            assert bb._CROSS.match(line)
    assert all(label in bb.NEWS_LAYOUT for label in ("事實：", "影響：", "觀察：", "- 情境｜"))
