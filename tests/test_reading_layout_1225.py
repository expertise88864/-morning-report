"""2026-12-25 使用者選定的閱讀樣張:六個新模組與整條文字管線。"""
from __future__ import annotations

import datetime as dt
import html as htmllib

import ahead
import analysis_origin as ao
import base_rates
import brief_blocks as bb
import deep_read as dr
import legacy_actor_guard as guard
import legacy_evidence as le
import morning_report as mr
import one_event
import podcast_card
import pytest
import weather_card

TOP = """- 重點｜台積電調高資本支出｜全年上看 600 億美元，設備鏈先受惠
  發生什麼｜台積電把全年資本支出調高到 600 億美元。先進封裝佔比提高。 [路透][N1]
  為什麼重要｜設備與材料廠的訂單能見度延長到下半年。
  市場反映了多少｜台積電 ADR 上漲 2%，設備股還沒跟上。
  另一種可能｜目前沒有找到相反的證據
  接下來看｜1 月 14 日法說會是否維持這個數字
- 重點｜聯準會官員不急著降息｜市場把首次降息往後推
  發生什麼｜兩位官員說通膨仍高。 [彭博][N2]
  為什麼重要｜成長股評價受壓。
  接下來看｜12 月 30 日會議紀錄"""


def test_top_events_are_parsed_into_rows_and_links_move_to_the_end():
    text = "## 七、昨夜三大重點\n" + TOP.replace("[路透][N1]", "[路透](https://x.example/a) **[A 級・信心:高]**") + "\n\n## 八、科技板塊脈動\n內文\n"
    rest, items = dr.take(text)
    assert "昨夜三大重點" not in rest and "## 八、科技板塊脈動\n內文" in rest
    assert [i["title"] for i in items] == ["台積電調高資本支出", "聯準會官員不急著降息"]
    assert [name for name, _ in items[0]["rows"]] == list(dr.LABELS)
    page = dr.render(items, lambda url: url)
    assert page.count('data-item="1"') == 2 and 'href="https://x.example/a"' in page and "｜" not in page
    assert page.index("接下來看") < page.index("把握：高")
    minute = dr.one_minute(items)
    assert "今天要知道的兩件事" in minute and "設備鏈先受惠。" in minute
    assert "x.example" not in dr.render(items, lambda url: "")      # 沒通過網址檢查就不做成連結


@pytest.mark.parametrize("body", ["一般的一段話。", "- **台積電**：內文 [路透][N1]", "導言\n" + TOP, "- 重點｜只有標題｜一句話", ""])
def test_other_formats_stay_in_the_text(body):
    text = "## 七、昨夜三大重點\n" + body + "\n## 八、科技板塊脈動\n內文"
    assert dr.take(text) == (text, [])


def test_untrusted_text_is_escaped_everywhere():
    bad = "<img src=x onerror=alert(1)>"
    items = dr.parse(f"- 重點｜{bad}｜{bad}\n  發生什麼｜{bad} [{bad}](https://x.example/a) [A 級・{bad}]")
    assert items[0]["grade"]
    calendar = ahead.render([{"date": dt.date(2026, 12, 30), "title": bad, "note": bad, "time": bad}])
    card = podcast_card.render({"show": bad, "title": bad, "digest": {"headline": bad, "summary_points": [bad], "tickers": []}}, "")
    weather = weather_card.render([{"name": bad, "t_min": 1, "t_max": 2, "rain_prob": 3, "label": bad, "week": []}],
                                  [{"title": bad, "link": "", "counties": [bad]}], [{"title": bad, "link": ""}], bad, "", "", lambda u: "")
    for page in (dr.render(items, lambda u: u), dr.one_minute(items), calendar, card, weather):
        assert "<img" not in page and "&lt;img" in page


def _closes(moves, start="2026-01-05"):
    day, close, rows = dt.date.fromisoformat(start), 100.0, []
    for move in [0.0, *moves]:
        close *= 1 + move / 100
        rows.append({"target_session_date": day.isoformat(), "actual_taiex_prev_close": close})
        day += dt.timedelta(days=3 if day.weekday() == 4 else 1)
    return rows


def test_base_rates_count_only_the_next_session_after_a_same_sized_move():
    history = _closes([2.5, 0.5, -0.4] * 20 + [2.6])
    got = base_rates.measure(history, 2.6)
    assert got["level"] == 2.0 and got["n"] == 20 and got["rises"] == 20 and round(got["median"], 2) == 0.5
    text = base_rates.sentence(history, 2.6)
    assert "單日漲 2% 以上共 20 次，隔天上漲 20 次（100%" in text and "只供參考" in text
    assert base_rates.sentence(history, 0.4) == "" and base_rates.sentence(history, None) == ""
    assert base_rates.sentence(history, -2.6) == ""            # 反方向沒有樣本
    assert base_rates.sentence(history[:30], 2.6) == "" and base_rates.sentence(None, 3) == ""
    assert base_rates.prompt_note({}) == ""


def test_a_missing_session_does_not_become_a_two_day_move():
    """紀錄缺了週二:週一到週三的兩日漲跌不可算成單日(外審 PR #115)。"""
    full = _closes([0.8, 0.8, 0.8, 0.8, 0.8] * 20)          # 週一起,每個平日漲 0.8%
    gap = [r for r in full if dt.date.fromisoformat(r["target_session_date"]).weekday() != 1]
    assert base_rates.measure(full, 1.6) == {} and base_rates.measure(gap, 1.6) == {}
    assert {round(m, 1) for _, m in base_rates._moves(gap)} == {0.8}


EVENT = "**輝達推出新晶片**：輝達在發表會推出新一代推論晶片，每瓦效能是前一代的兩倍，首批客戶是三家雲端業者。"
SOURCE = " [路透](https://x.example/nv)"


def test_the_same_event_is_kept_once_and_other_angles_stay():
    other = "**雲端業者擴大採購**：微軟把明年伺服器預算提高兩成，散熱與電源廠的訂單排到第三季，交期拉長到二十週。"
    text = (f"## 八、科技板塊脈動\n{EVENT}{SOURCE}\n\n{other}{SOURCE}\n\n"
            f"## 九、其他類股資訊\n{EVENT}另外散熱廠也受惠。{SOURCE}\n\n**航運**：運價下跌一成。\n")
    manifest = {}
    out = one_event.apply(text, manifest)
    assert out.count("輝達推出新晶片") == 1 and other in out and "運價下跌一成" in out
    assert manifest["llm"]["one_event"] == {"dropped": 1, "shortened": 0}
    # 沒有共同來源就不當成同一件事
    assert one_event.apply(text.replace(SOURCE, ""), {}).count("輝達推出新晶片") == 2


def test_events_told_in_the_top_three_leave_later_sections_and_narrative_is_untouched():
    text = (f"## 七、昨夜三大重點\n- 重點｜輝達推出新晶片｜一句話\n  發生什麼｜{EVENT}{SOURCE}\n\n"
            f"## 七之四、敘事變化\n- {EVENT}{SOURCE}\n\n## 八、科技板塊脈動\n{EVENT}{SOURCE}\n\n**另一件**：內文。\n")
    out = one_event.apply(text, {})
    assert out.count("輝達推出新晶片**") == 2 and "**另一件**" in out      # 七段與七之四各一,八段拿掉
    # 整段只有這一則時留著,段落不可變空
    assert "輝達推出新晶片" in one_event.apply(text.replace("**另一件**：內文。\n", ""), {}).split("## 八、")[1]


def test_items_on_consecutive_lines_are_separate_items():
    body = "運價連三週上漲，船公司把淡季附加費延到二月，貨主改走長約，現貨艙位仍然吃緊，交期拉長一週。" * 3
    text = "## 九、其他類股資訊\n" + "\n".join(f"【航運｜全球】**第{n}則**：{body}" for n in range(4)) + "\n1. **第五則**：短句。\n2. **第六則**：短句。\n"
    out = one_event.apply(text, {})
    assert all(f"**第{n}則**" in out for n in (0, 1, 2, 3, "五", "六"))


def test_a_short_line_sharing_a_source_does_not_remove_a_full_story():
    text = (f"## 七、昨夜三大重點\n- 重點｜別的事件｜一句話\n- 接下來看｜輝達推出新一代{SOURCE}\n\n"
            f"## 八、科技板塊脈動\n{EVENT}{SOURCE}\n\n**另一件**：內文。\n")
    assert "輝達推出新晶片" in one_event.apply(text, {})


def test_the_count_of_things_to_know_matches_what_is_listed():
    page = dr.one_minute([{"title": f"第{n}件", "line": "" if n == 2 else "一句話"} for n in (1, 2, 3)])
    assert "今天要知道的兩件事" in page and "1. 第1件" in page and "2. 第3件" in page
    assert dr.one_minute([]) == ""


def test_long_items_keep_the_lead_the_caveat_and_what_to_watch():
    filler = "這是補充背景的一句話，說明產業過去幾年的情況與各家公司的布局。"
    para = "**標題**：" + filler * 9 + "公司尚未證實這個數字。接下來看：一月十四日法說會。 **[B 級・信心:中]** [路透](https://x.example/a)"
    out = one_event.shorten(para)
    assert out.count(filler) == one_event.KEEP and "尚未證實" in out and "接下來看：" in out
    assert out.endswith("**[B 級・信心:中]** [路透](https://x.example/a)")
    assert one_event.shorten("短短一則。") == "短短一則。"


def test_calendar_dates_must_appear_in_the_cited_story():
    news = {"N1": {"title": "法案期限 1 月 27 日", "summary": ""}, "N2": {"title": "Hearing set for January 8", "summary": ""}}
    keep = ["- 日子｜2027-01-27｜晶片法案期限｜[路透][N1]", "- 日子｜2027-01-08｜反壟斷開庭｜[CNBC][N2]", "一般文字"]
    drop = ["- 日子｜2027-01-28｜日期寫錯｜[路透][N1]", "- 日子｜2027-01-07｜沒有來源｜", "- 日子｜2027-02-30｜不存在的日子｜[路透][N1]"]
    out = ahead.verify("\n".join(keep + drop), news.get)
    assert out == "\n".join(keep)
    rest, events = ahead.take(out)
    assert rest == "一般文字" and [e["title"] for e in events] == ["晶片法案期限", "反壟斷開庭"]


def test_calendar_rows_merge_closures_and_stay_inside_three_weeks():
    today = dt.date(2026, 12, 28)
    rows = ahead.rows(today, [{"date": "2026-12-30", "title": "FOMC 會議紀錄", "impact": "high"}, {"date": "2027-03-01", "title": "太遠"}],
                      [{"date": dt.date(2027, 1, 14), "title": "台積電法說會公布資本支出", "note": ""}],
                      {"2027-01-01": "元旦"}, lambda d: d == dt.date(2027, 1, 1), ["2027-01-14"])
    titles = [r["title"] for r in rows]
    assert titles == ["FOMC 會議紀錄", "台股與美股休市（元旦）", "台積電 12 月營收", "中國暫停稀土管制到期", "美國暫停關係企業管制規則到期", "台積電法說會"]
    page = ahead.render(rows)
    assert page.count("<tr>") == 7 or page.count("<tr") == 7
    assert "12/30（三）" in page and ahead.render([]) == ""


def test_the_daily_podcast_card_is_short_and_the_sunday_card_is_not():
    episode = {"show": "財報狗", "title": "集名", "digest": {"headline": "一句結論", "summary_points": [f"第{i}點" for i in range(6)], "tickers": []}}
    daily = mr._render_podcast_html([episode], [], htmllib)
    assert "一句結論" in daily and "集名" in daily and "第2點" in daily and "第3點" not in daily
    assert "第4點" in mr._render_podcast_html([episode], [], htmllib, related_sources={})


def test_the_whole_text_pipeline_keeps_the_new_layout():
    """模型照格式寫 → 核對、用語、排序、去重 → 信裡是新版面,格式記號一個都不留。"""
    le.reset()
    for title, link in (("台積電調高資本支出至600億美元 先進封裝佔比提高", "https://x.example/1"),
                        ("聯準會官員:通膨仍高,不急著降息", "https://x.example/2"),
                        ("輝達推出新一代推論晶片 晶片法案期限 1 月 5 日", "https://x.example/3")):
        le.tag({"title": title, "link": link, "fulltext": title * 4})
    text = ("## 七、昨夜三大重點\n" + TOP + "\n\n## 七之三、情境\n- 日子｜2027-01-05｜晶片法案期限｜[路透][N3]\n\n"
            "## 八、科技板塊脈動\n**輝達推出新晶片**：輝達推出新一代推論晶片。接下來看：客戶名單。 [路透][N3]\n\n"
            "## 十一、我的明確立場\n> **立場：中性**\n導言一句。\n"
            "- 判斷｜大盤先整理｜外資賣超。｜投信買超。｜站回月線\n- 判斷｜降低槓桿｜融資增加。｜目前沒有相反的訊號｜融資下降\n\n## 十二、一句話總結\n先觀望\n")
    fixed = guard.correct_reader_claims(text, [], origin=ao.LEGACY_PRIMARY, manifest={}, quotes={})
    links = [{"url": f"https://x.example/{i}", "title": "x"} for i in (1, 2, 3)]
    quotes = {"MACRO": {}, "TARGET_SESSION": "2026-12-28", "STANCE_PY": {"total": 0, "label": "中性"}, "NEWS_LINK_INDEX": links}
    page = mr.render_html(quotes, {"error": "x"}, {"error": "x"}, fixed, "2026-12-28", "每日報")
    assert "｜" not in page and "[N" not in page
    order = [page.find(w) for w in ("先看這裡", "今天要知道的兩件事", "今天的判斷", "為什麼重要", "接下來的日子", "輝達推出新晶片")]
    assert -1 not in order and order == sorted(order), order
    assert "晶片法案期限" in page and "反面證據" in page and page.count("看錯的條件") == 2


@pytest.mark.parametrize("head", ["【航運｜全球】<strong>運價上漲</strong>：", "<strong>【航運｜全球】運價上漲</strong>："])
def test_the_sector_tag_gets_its_own_small_line(head):
    page = bb.reading(f"<p>{head}{'歐洲線升到每 40 呎櫃 4,859 美元，有利長榮與陽明。' * 3}</p>")
    assert ">航運｜全球</div>" in page and ">運價上漲</div>" in page and "【" not in page


def test_the_prompt_example_is_what_the_parser_reads():
    items = dr.parse(dr.FORMAT.split("\n", 2)[2])
    assert len(items) == 1 and [n for n, _ in items[0]["rows"]] == list(dr.LABELS)
    assert dr.FORMAT in bb.NEWS_LAYOUT and ahead._ROW.match("- 日子｜2027-01-27｜事件（25 字內）｜[媒體名][N12]")


def test_tomorrow_only_compares_news_paragraphs_not_the_numbers(tmp_path):
    """存檔的那份要認得出數字區塊的範圍,否則隔天會把行情表當成「昨天寫過的新聞」。"""
    import gzip

    import report_polish
    top = [{"title": "事件", "line": "一句話", "links": {}, "grade": "", "rows": [("發生什麼", "台積電把全年資本支出調高到六百億美元，先進封裝佔比提高，設備與材料廠的訂單能見度跟著延長到下半年。")]}]
    text = ("## 七、昨夜三大重點\n- 重點｜事件｜一句話\n  發生什麼｜" + top[0]["rows"][0][1] + "\n\n## 八、科技板塊脈動\n"
            "**記憶體漲價**：合約價季增一成五，台系模組廠的庫存利益會先反映在第一季毛利率，現貨價則已經連續三週走平。\n")
    page = mr.render_html({"MACRO": {}, "TARGET_SESSION": "2026-12-28", "BREADTH": {"total": 1000, "advance": 500, "decline": 400, "advance_ratio": 50.0},
                           "PODCAST_DIGEST": [{"show": "股癌", "title": "集名", "digest": {"summary_points": ["一點"], "tickers": []}}]},
                          {"error": "x"}, {"error": "x"}, text, "2026-12-28", "每日報")
    with gzip.open(tmp_path / "2026-12-28.html.gz", "wt", encoding="utf-8") as f:
        f.write(page)
    said = "".join(report_polish.load_previous(tmp_path, dt.date(2026, 12, 29))["paragraphs"])
    assert "六百億美元" in said and "合約價季增一成五" in said and "接下來的日子" not in said and "經濟數據附預期值" not in said


def test_a_long_holiday_is_shown_to_its_real_end():
    """1/18 的信只看到 2/8,春節卻休到 2/10(2026-12-27 查出)。"""
    import datetime as dt

    import ahead
    names = {f"2027-02-{d:02d}": "農曆春節" for d in (4, 5, 8, 9, 10)}
    row, = ahead._closures(dt.date(2027, 1, 19), dt.date(2027, 2, 8), names, lambda d: False)
    assert (row["date"], row["until"]) == (dt.date(2027, 2, 4), dt.date(2027, 2, 10))
    assert ahead._closures(dt.date(2027, 1, 19), dt.date(2027, 2, 3), names, lambda d: False) == []
