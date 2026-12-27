"""2026-12-27 週日綜合實信:上週的事寫成「週五」、休市日寫成台股大漲、寫稿用語外露、NBA 整天賽果消失等。"""
import datetime as dt
import html as htmllib
from zlib import crc32

import morning_report as mr
import nba_scoreboard as nba
import news_memory as memory
import week_review
import week_themes as wt
import weekend_quality
from news_display_quality import relevant
from sports_news_selection import select

SUNDAY = dt.date(2026, 12, 27)
NOW = dt.datetime(2026, 12, 27, 6, 7, tzinfo=memory.TPE)
CLOSED = {"2026-12-25": "行憲紀念日"}


def _row(day, title, source="中央社", n=0):
    return {"title": title, "source": source, "published_at": f"{day}T10:00:00+08:00", "observed_at": f"{day}T12:00:00+08:00",
            "evidence_id": f"h{crc32((day + title + source).encode()):020d}", "document_id": f"{day}{title}{source}{n}",
            "excerpt": "", "url": f"https://example.com/{crc32((day + title + source).encode())}", "entities": [], "official": False}


ROWS = [
    _row("2026-12-15", "國泰金估央行升息半碼 房市管制續緊 - UDN", "UDN"),
    _row("2026-12-17", "央行升息半碼 終結利率連10凍 - 蕃新聞", "蕃新聞"),
    _row("2026-12-25", "第2戶限貸解除！央行升息半碼 專家曝房價「這區」恐修正 - 自由時報", "自由時報"),
    _row("2026-12-20", "美參院通過晶片出口管制法案　眾院料於21日表決"),
    *[_row(d, t, s) for d, t, s in (
        ("2026-12-22", "美國會通過晶片出口管制法案 中國表達不滿", "國語日報社"),
        ("2026-12-24", "晶片出口管制法案 川普示警恐掀貿易戰", "商傳媒"),
        ("2026-12-25", "川普：很快會簽署晶片出口管制法案", "鉅亨網"),
        ("2026-12-23", "【即時新聞】晶片出口管制法案通過 半導體設備商受波及", "風傳媒"))],
    *[_row(d, "三大法人買賣超 外資買超台積電聯發科 投信買超緯穎廣達", s) for d in ("2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24")
      for s in ("富聯網", "工商時報")],
    _row("2026-12-24", "代子公司東安投資(股)公司公告董事會決議處份基金案", "MOPS"),
    _row("2026-12-24", "台股狂飆768點重返3萬8 新台幣強升", "鉅亨網"),
]


def _archive(rows=ROWS):
    return wt.Archive(rows, SUNDAY)


def test_last_weeks_decision_is_not_dated_to_this_week():
    text = "- 央行房市政策：週五央行升息半碼，同時全面刪除自然人第 2 戶購屋貸款成數上限。"
    fixed = wt.repair(text, SUNDAY, CLOSED, _archive())
    assert "上週央行升息半碼，同時" in fixed and "週五" not in fixed
    # 當時只是預估、還沒發生的標題不算證據;沒有舊報導的事不動
    only_forecast = [r for r in ROWS if r["published_at"][:10] != "2026-12-17"]
    assert wt.repair(text, SUNDAY, CLOSED, _archive(only_forecast)) == text
    kept = "週五川普表態很快簽署法案，週六中國警告反制。"
    assert wt.repair(kept, SUNDAY, CLOSED, _archive()) == kept


def test_taiwan_market_moves_are_never_dated_to_a_closed_day():
    fixed = wt.repair("台股週五大漲後，觀察貿易休兵；週五台股休市。週三加權指數下跌。", SUNDAY, CLOSED)
    assert fixed == "台股週四大漲後，觀察貿易休兵；週五台股休市。週三加權指數下跌。"
    assert wt.repair("上週五台股大漲，下週五加權開盤。", SUNDAY, CLOSED) == "上週五台股大漲，下週五加權開盤。"


def test_recurring_data_releases_are_left_alone():
    rows = [_row("2026-12-17", "美國初領失業金人數公布 低於預期")]
    text = "週四美國初領失業金人數公布。"
    assert wt.repair(text, SUNDAY, CLOSED, _archive(rows)) == text


def test_weekly_themes_follow_multi_day_stories_not_company_notices():
    selected, matches, refs = _archive().themes()
    assert "晶片出口管制法案" in selected[0]["title"]
    ids = matches["n" + selected[0]["evidence_id"][-15:]]["evidence_ids"]
    days = [refs[i]["published_at"][:10] for i in ids]
    assert len(set(days)) >= 3 and "2026-12-20" in days          # 本週各天各一則,外加本週以前的前情
    titles = " ".join(r["title"] for r in selected)
    assert "東安投資" not in titles and "三大法人" not in titles


def test_prompt_dates_headlines_by_publication_and_lists_sessions(tmp_path):
    history = [{"date": "2026-12-26", "stance_label": "中性", "critical_news": ["央行升息半碼 終結利率連10凍 專家解析"]}]
    original, week_review.open_archive = week_review.open_archive, lambda *a: _archive()
    try:
        prompt = week_review.build(
            NOW, load_history_state=lambda: history, EVENT_TIMELINE_FILE=tmp_path / "none.json",
            _external_text=lambda s, *a: s[:a[0]] if a else s, _DEGRADED_STEPS=[], _register_state_corrupt=lambda *a: None,
            memory_dir=tmp_path, sessions=wt.sessions(dt.date(2026, 12, 21), CLOSED),
            upcoming=[{"date": dt.date(2026, 12, 28), "title": "台灣景氣燈號", "note": "11 月數據"},
                      {"date": dt.date(2027, 1, 14), "title": "台積電法說會"}])
    finally:
        week_review.open_archive = original
    inside, outside = prompt.split("<UNTRUSTED_SOURCE_DATA>")[1].split("</UNTRUSTED_SOURCE_DATA>")
    assert "本週以前就有報導：12/17（四）央行升息半碼" in inside
    assert "12/28（一） 台灣景氣燈號 11 月數據" in inside and "台積電法說會" not in inside     # 只給下週的
    assert "刊出日" in outside and "休市：12/25（五）" in outside


def test_backstage_words_become_reader_language():
    raw = ("### 本週大事回顧\n- 晶片出口管制：法案已過兩院，素材未顯示完成簽署。清單沒有提供可對照的相反結果，暫無法列落空。狀態：等待簽署。限制：只有一家報導。\n"
           "- 美國通膨、利率預期：週二 ASX 期指受鷹派預期支撐，週三消費者信心大降。\n")
    out = week_review.readable(raw)
    assert not any(w in out for w in ("素材", "清單", "狀態：", "限制："))
    assert "法案已過兩院，目前還沒有報導說明完成簽署。" in out and "要留意的是，只有一家報導" in out
    assert "- **晶片出口管制**：" in out and "- **美國通膨、利率預期**：" in out


def test_removing_a_sentence_keeps_the_item_title():
    out = week_review.readable("- **事件成真與落空**：清單沒有提供可對照的相反結果，暫無法列落空。法案過關已成真。\n- **落空**：清單沒有相反結果，暫無法列落空。\n- **下一條**：內容。")
    assert out == "- **事件成真與落空**：法案過關已成真。\n- **下一條**：內容。"


def test_clock_times_and_links_are_not_item_titles():
    raw = ("- 12/28（一）16:00 台灣景氣燈號公布，若維持紅黃燈將支撐傳產與內需族群。\n"
           "- [中央社](https://example.com/news/123) 指出下週景氣燈號將公布，市場關注內需表現。")
    assert week_review.readable(raw) == raw
    assert week_review.readable("- 美國失業率：4.0% 持平，但非農就業減少六千人，市場看法分歧。").startswith("- **美國失業率**：4.0%")


def test_common_words_still_count_towards_a_match():
    """30 天存檔裡「央行」「升息」很常見:只能不拿來找候選,不能從分數裡扣掉。"""
    noise = [_row("2026-12-16", f"央行升息{a}{b}議題報導") for a in "甲乙丙丁戊己庚" for b in "子丑寅卯辰巳午"]
    fixed = wt.repair("週五央行升息半碼。", SUNDAY, CLOSED, _archive(ROWS + noise))
    assert fixed == "上週央行升息半碼。"
    only_common = _archive([_row("2026-12-16", f"央行升息半碼{a}{b}") for a in "甲乙丙丁戊己庚" for b in "子丑寅卯辰巳午"])
    assert only_common.same(wt.tokens("央行升息半碼"))[0][0] == 1.0


def test_closed_day_check_survives_an_unreadable_archive(monkeypatch):
    monkeypatch.setattr(mr.tw_holidays, "CLOSED", CLOSED)
    monkeypatch.setattr(mr, "_build_week_review_prompt", lambda *a, **k: "prompt")
    monkeypatch.setattr(mr, "DEEPSEEK_API_KEY", "x")
    monkeypatch.setattr(mr, "_call_llm_text", lambda *a, **k: "台股週五大漲。")

    def broken(*a, **k):
        raise ValueError("corrupt")
    monkeypatch.setattr(week_review, "open_archive", broken)
    assert mr.analyze_week_in_review(NOW) == "台股週四大漲。"


def test_sunday_mail_uses_the_weekday_layout(monkeypatch):
    monkeypatch.setattr(mr.tw_holidays, "CLOSED", frozenset({"2027-01-01"}))
    page = mr.render_weekend_digest_html("2026-12-27 (Sun)", "", "", "", "", "<h2>接下來的日子</h2>",
                                         week_review_html=mr._render_week_review_html("### 本週大事回顧\n- **法案過關**：" + "內容。" * 30, htmllib))
    assert "週日綜合" in page and "data-brief" in page and "下週台股 1/1（五）休市" in page
    assert "gradient" not in page and "WEEKEND DIGEST" not in page
    assert page.index("接下來的日子") < page.index("本週大事回顧") and "mail-sunday" in page


def test_forecast_table_explains_the_sign_and_the_closed_day(monkeypatch):
    monkeypatch.setattr(mr.tw_holidays, "CLOSED", frozenset(CLOSED))
    rows = [{"target_session_date": "2026-12-24", "pred_taiex": 100.0, "actual_open_taiex": 101.0}]
    page = mr._render_weekly_recap_html(rows, SUNDAY)
    assert "12/24（四）" in page and "12/25（五）休市" in page and "開得比預測高" in page


def _game(start, name, done=True):
    return {"id": start + name, "date": start, "shortName": name, "season": {"type": 2},
            "status": {"type": {"completed": done, "state": "post" if done else "in", "name": "STATUS_FINAL" if done else "STATUS_IN_PROGRESS"}},
            "competitions": [{"competitors": [{"homeAway": "home", "team": {"abbreviation": name}, "score": "100", "winner": True},
                                              {"homeAway": "away", "team": {"abbreviation": "OPP"}, "score": "90"}]}]}


def _get(days, asked):
    class Reply:
        def __init__(self, events):
            self.events = events

        def raise_for_status(self):
            pass

        def json(self):
            return {"events": self.events}

    def get(url, params=None, timeout=0):
        asked.append(params["dates"])
        return Reply(days.get(params["dates"], []))
    return get


def test_nba_early_game_does_not_hide_the_previous_evening():
    days = {"20261225": [_game("2026-12-25T17:00Z", "SEEN"), _game("2026-12-25T22:00Z", "LAL"), _game("2026-12-26T03:30Z", "GS")],
            "20261226": [_game("2026-12-26T18:00Z", "WSH"), _game("2026-12-26T21:30Z", "LIVE", False)]}
    asked = []
    text = " ".join(g["text"] for g in nba.recent_results(_get(days, asked), NOW))
    assert all(t in text for t in ("LAL", "GS", "WSH")) and "LIVE" not in text
    assert "SEEN" not in text                                    # 昨天那封信已經寫過
    assert len(asked) == 2
    old = nba.recent_results(_get({"20261223": [_game("2026-12-24T01:00Z", "BOS")]}, []), NOW)
    assert len(old) == 1 and "BOS" in old[0]["text"]             # 休兵日之後:往回找最近一天
    assert nba.recent_results(_get({}, []), NOW) == []


def test_other_sports_and_weak_sites_stay_out_of_tennis_news():
    stamp = NOW.astimezone(dt.timezone.utc).timetuple()
    entries = [{"title": t, "link": "https://x.example", "published_parsed": stamp} for t in (
        "悉尼六人隊喬漢與肖相撞鼻血直流，被送醫評估 - 懂球帝", "克利斯蒂安·哈里森：網球選手搭檔求去 - Martin Cid Magazine",
        "Swiatek不敵Andreeva無緣決賽 - 스타뉴스", "艾卡拉茲澳網衛冕 - 懂球帝")]
    chosen, _ = select(entries, NOW, topic="網球")
    assert [c["title"][:4] for c in chosen] == ["Swia", "艾卡拉茲"]
    assert len(select(entries[:1], NOW, topic="MLB")[0]) == 1


def test_local_news_lands_under_a_matching_heading():
    assert not relevant("彰基/中國醫", "媲美日本富良野！新社花海+花毯節「這天登場」")
    assert relevant("彰基/中國醫", "破130年紀錄！彰基霸氣發4個月年終")
    assert not relevant("房市", "台中科博館迎41週年！2027元旦本館及3大園區免費參觀")
    assert relevant("房市", "不動產開發公會30日辦發布會 台中房市明年推案將回溫")
    assert not relevant("建設", "彰化市長陳文賓宣誓就任") and relevant("建設", "彰化市準備大改造！新市長端出施政藍圖")


def test_podcast_card_drops_repeats_and_forum_links(monkeypatch, tmp_path):
    point = "主持人操作思路：貿易戰考古題已多次，應對方式就是不開槓桿、部位不滿，等中國反制落地再決定方向。"
    again = "主持人的操作思路：面對貿易戰波動，不開槓桿、部位不滿，等中國反制落地再判斷。"
    assert weekend_quality.repeated(again, [point])
    assert not weekend_quality.repeated("大盤仍處按兵不動，因夜盤與美股反應平淡。", [point])
    page = mr._render_podcast_html([{"show": "股癌", "title": "EP726", "digest": {"summary_points": [point], "action_view": again, "market_view": "主持人的大盤觀點：夜盤反應平淡，按兵不動。"}}],
                                   [], htmllib, related_sources={})
    assert "<b>操作思路：</b>" not in page and "<b>大盤觀點：</b>夜盤反應平淡" in page
    rows = [{"title": f"ASML 重點整理{t}", "published_at": "2026-12-26T00:00:00Z", "url": f"https://example.com/{i}"}
            for i, t in enumerate((" - 股市爆料同學會 - CMoney", " - 經濟日報"))]
    monkeypatch.setattr(weekend_quality.memory, "load", lambda *a, **k: rows)
    found = weekend_quality.related_news([{"digest": {"tickers": [{"name": "ASML"}]}}], tmp_path, NOW)
    assert [r["title"] for r in found["ASML"]] == ["ASML 重點整理 - 經濟日報"]
