"""2026-12-31 實信:核對步驟讀不懂簡體回覆、日期配錯收盤、「前日」、跨年標籤、標題殘字、圖因為信太大沒放。"""
import datetime as dt

import pytest

import day_words
import deep_read
import figure_guard
import forecast_review
import legacy_evidence as lev
import local_news_routing
import mail_tables
import mail_tidy
import market_facts
import market_table
import morning_report as mr
import newsroom_checks as checks
import prose_lint
import render_utils
import report_polish
import sports_news_selection
from email_inline import dump, parse
from tests.test_newsroom_1227 import Model, run   # noqa: F401 - run 是 fixture

ISSUE = "问题｜1｜甲公司宣布投资｜素材没写｜没有根据"


def test_a_simplified_fact_check_is_read(run):   # noqa: F811
    _, report, model = run(Model(check=ISSUE))
    assert report["model_issues"] == 1 and "check" not in report.get("skipped", {})
    assert "素材沒寫" in next(p for s, p in model.asked if s == "polish")


def test_an_unreadable_check_is_asked_once_more_and_leaves_a_trace(run):   # noqa: F811
    asked = []

    def check(prompt):
        asked.append(1)
        return "我覺得還不錯" if len(asked) == 1 else ISSUE
    _, report, _ = run(Model(check=check))
    assert len(asked) == 2 and report["model_issues"] == 1
    assert report["skipped"]["check"] == "check:unreadable:我覺得還不錯" and "check:retry" not in report["skipped"]


def test_a_failed_request_is_not_repeated(run):   # noqa: F811
    asked = []

    def check(prompt):
        asked.append(1)
        raise RuntimeError("503")
    _, report, _ = run(Model(check=check))
    assert len(asked) == 1 and report["skipped"]["check"] == "RuntimeError"


def test_a_quote_from_a_simplified_source_still_matches():
    fixed, used, _ = checks.correct_closing("外資昨天賣超 164 億元，台股收高。", "更正｜1｜外資週三買超 164 億元｜外資昨天買超 164 億元，台股收高", "外资週三买超 164 億元")
    assert used == 1 and "買超" in fixed


QUOTES = {"MARKET_HISTORY": {"TAIEX": [("2026-12-28", 37858.0), ("2026-12-29", 38774.4), ("2026-12-30", 39075.9)]},
          "LAST_TRADING_SESSION": "2026-12-30", "TARGET_SESSION": "2026-12-31", "REPORT_DAY": "2026-12-31"}


@pytest.mark.parametrize("said,want", [
    ("12/30 我們寫過，當天加權指數收盤站回 38,774 點、費半卻跌。", "12/30 我們寫過，當天加權指數收在 39,076 點、站回 38,774 點、費半卻跌。"),
    ("12/30 加權指數收 38,774 點。", "12/30 加權指數收在 39,076 點。"),
    ("12/29 加權指數收盤站上 39,076 點。", None),              # 那天沒有站上:不猜哪個字錯
    ("若 12/30 加權指數收盤站回 38,774 點就改看法。", None), ("12/29 加權收 38,774 點。", None), ("12/30 加權收 36,000 點。", None),
    ("[12/30 加權指數收 38,774 點](https://a.example/1)", None)])
def test_a_dated_close_is_that_days_close(said, want):
    assert day_words.correct(said, QUOTES)[0] == (want or said)


def test_the_last_session_is_called_yesterday():
    text = "台股前日收 39,076 點。前日漲 301 點，前日單點失效；較前日收盤增加，目前日圓走弱。"
    want = "台股昨天收 39,076 點。昨天漲 301 點，昨天單點失效；較前日收盤增加，目前日圓走弱。"
    assert figure_guard.safe(text, QUOTES) == want
    assert "；昨天漲 301 點" in day_words.correct("費半跌 1.49%；前日漲 301 點裡台積電占 277 點，要看費半。", QUOTES)[0]
    really = "台股前日收 38,774 點，昨天收 39,076 點。"         # 真的在說前天
    assert day_words.correct(really, QUOTES) == (really, [])
    after = {**QUOTES, "TARGET_SESSION": "2027-01-04", "REPORT_DAY": "2027-01-04"}
    assert "上週三收 39,076" in day_words.correct("台股前日收 39,076 點。", after)[0]


def test_only_the_closes_own_day_is_corrected():
    kept = ["12/30 我們寫過，上週一加權指數收 37,858 點。", "12/30 昨天提到 AI/半導體，加權指數收 38,774 點。",
            "12/30 加權指數收在 38,774 點以上。", "12/30 提過前天加權收 37,858 點。"]
    assert [day_words.correct(t, QUOTES)[0] for t in kept] == kept
    assert "收在 39,076 點" in day_words.correct("12/30（週三）加權指數收 38,774 點。", QUOTES)[0]


@pytest.mark.parametrize("last,text", [
    (38803.4, "台股前日（12/29）收 38,774 點，昨天收 38,803 點。"), (38803.4, "台股前日（12/29）漲 916 點。"),
    (38894.4, "前日外資賣超 120 億元，昨天買超 50 億元。"), (38894.4, "前日外資賣超 120 億元。"), (38894.4, "費半前日漲 120 點。"),
    (39075.9, "[台股前日收 39,076 點](https://a.example/1)，本報：台股前日收 38,774 點。"),
    (39075.9, "台股前日收 38,774 點。前日漲 301 點。")])
def test_a_true_day_before_yesterday_stays(last, text):
    quotes = {**QUOTES, "MARKET_HISTORY": {"TAIEX": [*QUOTES["MARKET_HISTORY"]["TAIEX"][:2], ("2026-12-30", last)]}}
    assert day_words.correct(text, quotes) == (text, [])


def test_a_dropped_plus_in_a_simplified_source_still_blocks_a_flip():
    text, source = "費半昨晚走勢會影響台股開盤方向。", "费城半导体指数昨晚 +1.5%，科技股领涨"
    flipped = "更正｜1｜費城半導體指數昨晚 1.5%，科技股領漲｜費半昨晚 -1.5%，會影響台股開盤方向"
    assert checks.correct_closing(text, flipped, source)[1:] == (0, 1)
    assert checks.correct_closing(text, flipped.replace("-1.5%", "+1.5%"), source)[1:] == (1, 0)


@pytest.mark.parametrize("reply,asked_times", [("結論整體合理，不需要動。", 2), ("更正｜第一句寫錯了", 2), ("沒有問題", 1), ("没有问题", 1)])
def test_an_unreadable_closing_check_is_asked_once_more(run, reply, asked_times):   # noqa: F811
    asked = []

    def close_check(prompt):
        asked.append(1)
        return reply
    _, report, _ = run(Model(close_check=close_check))
    assert len(asked) == asked_times
    assert [k for k in report.get("skipped", {}) if k.startswith("close_check")] == (["close_check", "close_check:retry"] if asked_times == 2 else [])


def test_without_closes_nothing_is_touched():
    assert day_words.correct("台股前日收 39,076 點。", {}) == ("台股前日收 39,076 點。", [])


def test_two_citations_in_a_row_are_not_a_media_name(monkeypatch):
    monkeypatch.setattr(lev, "_REGISTRY", {"N52": {"title": "甲 - 工商時報", "link": "https://a.example"},
                                           "N63": {"title": "乙", "link": "https://news.cnyes.com/news/id/1"}})
    assert lev._convert("文[N52][N63]") == "文[工商時報](https://a.example)[鉅亨網](https://news.cnyes.com/news/id/1)"
    assert lev._convert("文[中央社][N52]") == "文[中央社](https://a.example)"


@pytest.mark.parametrize("last,today,name", [("2026-12-31", "2027-01-01", "2026 年"), ("2026-12-31", "2027-01-04", "2026 年"),
                                             ("2027-01-04", "2027-01-05", "今年"), ("2026-12-30", "2026-12-31", "今年"), ("", "", "今年")])
def test_the_full_year_column_carries_its_year(last, today, name):
    days = [(f"2025-12-{d:02d}", 100.0) for d in range(1, 31)] + [(f"2026-12-{d:02d}", 110.0) for d in range(1, 31)]
    quotes = {"LAST_TRADING_SESSION": last, "REPORT_DAY": today, "MARKET_HISTORY": {"SOX": days}, "MACRO": {}}
    assert market_table.ytd_name(quotes) == name
    page = market_table.render(quotes)
    assert f">{name}</th>" in page and f"{name} +10%" in market_table.prompt_block(quotes)
    table = next(n for n in parse(page).all("table") if n.all("th"))
    assert f">{name}</th>" in "".join(dump(b) for b in mail_tables.market([table]))


def test_five_day_totals_say_who_is_buying():
    past = {f"2026-12-{d}": {"外資": v, "投信": -4.0, "自營商": 1.0} for d, v in ((23, 104.4), (24, 253.0), (28, 17.1), (29, 224.4), (30, -164.4))}
    facts = {"past": past, "flows": {"date": "2026-12-30", **past["2026-12-30"]}}
    note = market_facts.prompt_note({"MARKET_FACTS": facts})
    assert "近 5 個交易日合計（12/23～12/30）：外資買超 434 億元、投信賣超 20 億元" in note
    assert "434" not in "".join(market_facts.sentences(facts))           # 給讀者的不變:圖上已經有
    assert "外資買超 434 億元" in market_facts.backing("外資近 5 日買超 434 億元", facts)
    assert "合計" not in market_facts.prompt_note({"MARKET_FACTS": {**facts, "past": dict(list(past.items())[1:])}})


def test_no_signed_zero():
    base = {"n": 20, "mae": 1.0, "hit": 80.0, "naive": None}
    said = forecast_review._note({"台積電": {**base, "last_error": -0.04}, "0050": {**base, "last_error": 0.21}}, ["台積電", "0050"])
    assert "台積電 0.0%、0050 +0.2%" in said and mail_tables._ERROR.search(said)[1] == "台積電 0.0%、0050 +0.2%"
    assert mail_tables._CHANGE.match("較上次報告預測:2330 0.00%・加權 +0.68%(基準 2026-12-30)")
    line = mr._prediction_delta_note([{"date": "2026-12-30", "weighted_final_2330": 2175.0, "pred_taiex": 38510.0}], "2026-12-31",
                                     {"2330": 2175.0, "加權": 38772.0})
    assert "2330 0.00%・加權 +0.68%" in line


def test_the_label_is_not_said_twice():
    item = {"title": "標題", "line": "", "grade": "", "links": {}, "rows": [("另一種可能", "另一種可能是影響僅限智慧財產"), ("接下來看", "1/14 法說會")]}
    page = deep_read.render([item], lambda url: "")
    assert page.count("另一種可能") == 1 and "影響僅限智慧財產。" in page


@pytest.mark.parametrize("said,want", [
    ("提出解除禁運的四項條件，但僅見標題未見細節。民調", "提出解除禁運的四項條件。民調"),
    ("要看時點，標題未提供時程，目前無法確認。", "要看時點，目前無法確認。"),
    ("引用的新聞（僅見標題，內文未取得）", None), ("兩份標題都寫漲價，標題與內文一致。", None)])
def test_reading_only_the_headline_is_our_business(said, want):
    assert prose_lint.trim(said) == (want or said)


def test_coined_words_and_spacing():
    assert report_polish.normalize_terms("12/30我們寫單點撐盤，12/29本報問") == "12/30 我們寫單靠一檔撐盤，12/29 本報問"


def test_titles_lose_page_marks_and_sponsors():
    now = dt.datetime(2026, 12, 31, 6, tzinfo=dt.timezone(dt.timedelta(hours=8)))
    rows, _ = sports_news_selection.select([{"title": "2026中職10大事件 _p.4 - 中職 - 運動視界", "link": "https://a.example",
                                             "published_parsed": (2026, 12, 30, 20, 0, 0)}], now)
    assert rows[0]["title"] == "2026中職10大事件 - 中職 - 運動視界"
    assert render_utils._tennis_event_zh("Brisbane International presented by ANZ") == "Brisbane International(布里斯本國際賽)"


def test_one_phrase_of_the_year_and_politics_goes_to_politics():
    same = ["台中房市2027代表字出爐 建商祭三箭讓利盼突圍 - Yahoo新聞", "台中房市2027代表字「晴」 推案拚3,500億 - 工商時報"]
    items = [("房市", {"title": t}) for t in same] + [("建設", {"title": "劉方慈披綠袍戰台中 拚中捷"})]
    out = local_news_routing.select(items, [("建設", ""), ("房市", ""), ("選情", "")], 2, is_dup=lambda t, seen: False, seen_entry=lambda t: t)
    assert len(out["房市"]) == 1 and "建設" not in out and len(out["選情"]) == 1


def test_a_big_letter_uses_short_colours(monkeypatch):
    page = '<p style="border:1px solid #c5ced8;color:#12305a">色碼 #12305a</p><a href="https://a.example/x#5b6675">連結</a>'
    assert mail_tidy.fit(page) == page
    monkeypatch.setattr(mail_tidy, "BUDGET", 10)
    assert mail_tidy.fit(page) == '<p style="border:1px solid #ccd;color:#136">色碼 #12305a</p><a href="https://a.example/x#5b6675">連結</a>'


@pytest.mark.parametrize("now,year", [(dt.datetime(2027, 1, 1, 6), "2026"), (dt.datetime(2027, 1, 2, 6), "2027")])
def test_the_year_end_market_is_compared_within_its_own_year(monkeypatch, now, year):
    keys = []
    monkeypatch.setattr(mr, "_poly_search_events", lambda *a, **k: [])
    monkeypatch.setattr(mr, "_poly_events", lambda *a, **k: [])
    monkeypatch.setattr(mr, "_poly_annotate_deltas", lambda key, rows, day: keys.append(key))
    monkeypatch.setattr(mr, "_poly_outright", lambda slug, *a, **k: [{"name": "OpenAI", "prob": 86.0}] if "ai-model" in slug else [])
    rows = mr.fetch_polymarket_pulse(now.replace(tzinfo=mr.TPE))
    row = next(r for r in rows if "AI 模型" in r["label"])
    assert row["label"] == f"{year} 年底最佳 AI 模型" and row["source_url"].endswith(year) and f"pulse|{year}年底最佳AI模型" in keys
