"""2026-12-27 第一階段:重要新聞被誤刪、同一件大事占滿名額、來源只看 10 則、一年新高、前收的第三個證人。"""
import datetime as dt

import pytest

import figure_guard
import news_rules
import news_slots as slots
import record_words
import report_polish
import second_source as ss

PRICING = "Anthropic 的 Claude 系列在 OpenRouter 上以每百萬 token 輸入 4 美元、輸出 20 美元計價，新模型輸入 1.5 美元，價格維持不變。"
SHIPPING = "波羅的海乾散貨指數下跌 2.43% 至 2,648 點，各船型運價普跌，散裝船東偏空。"
QUAKE = "甘肅規模 5.8 地震已釀 62 死：14 日清晨白銀市會寧縣發生規模 5.8 地震，截至 14 日下午仍有人失聯。"
FED = "Fed 決策前夜，市場幾乎確信升息 1 碼：根據 CME FedWatch，市場預期決議後利率區間為 4%–4.25%。"


@pytest.mark.parametrize("title, told", [
    ("美第3季GDP成長率維持4.3%　創3年來最快增速 前期為 1.5% 與 4%", False),      # 12/24 被當成模型定價
    ("AI投資盛宴要散了？美國11月核心耐久財訂單終結19連升 1.5% 4", False),
    ("Fed頂住川普施壓升息1碼至4.25%　點陣圖更鷹派", False),                     # 決議後的新聞,不是前夜那則
    ("BDI 跌2.43%至2648點", True),
    ("中國甘肅規模5.8地震已釀62死 災區降雪救援難", True),
    ("台積電(2330)董事加碼 ADR 跌2.43%", False),                                # 股票代號不算相同數字
])
def test_only_the_same_story_counts_as_already_written(title, told):
    assert slots.Told([PRICING, SHIPPING, QUAKE, FED]).told(title) is told


def test_fresh_news_uses_the_new_rule_and_still_drops_the_same_link():
    news = [{"title": "美第3季GDP 4.3% 前期 1.5% 與 4%", "link": "https://a"}, {"title": "別的事", "link": "https://old"}]
    kept = report_polish.fresh_news(news, {"links": ["https://old"], "paragraphs": [PRICING]})
    assert [n["link"] for n in kept] == ["https://a"]


CHIPS = ["川普將簽晶片出口管制法案 大陸跳腳", "態度逆轉川普將簽署晶片出口管制法案", "川普：將簽最嚴晶片出口管制法案",
         "川普承諾簽晶片出口管制法案 中國警告反制", "川普改口簽署晶片出口管制法案"]


def test_one_story_takes_two_slots_and_the_next_story_gets_in():
    items = [{"title": t} for t in CHIPS + ["中國海警船對台灣東部海域執法", "美國第三季經濟成長率 4.3%"]]
    assert [n["title"] for n in slots.spread(items, 4)] == CHIPS[:2] + ["中國海警船對台灣東部海域執法", "美國第三季經濟成長率 4.3%"]
    assert slots.spread(items, 10) == items                                    # 位子夠就全收、順序不變
    assert len(slots.spread(items, 6)) == 6                                    # 有剩的位子補回同一件事
    assert slots.spread([{"title": ""}] * 5, 3) == [{"title": ""}] * 3


def test_feeds_give_fifty_dated_items_but_queries_and_undated_items_stay_at_ten():
    dated = [{"d": dt.datetime(2026, 12, 27)} for _ in range(80)]
    assert len(slots.entries(dated, lambda e: e["d"], False)) == 50
    assert len(slots.entries(dated, lambda e: e["d"], True)) == 10
    assert len(slots.entries([{"d": None}] * 80, lambda e: e["d"], False)) == 10


def test_priority_words_cover_the_missed_stories():
    rows = [{"title": "Wholesale prices rose 0.5% in November"}, {"title": "中國海警船在東部海域執法 國安會譴責"},
            {"title": "美國政府停擺倒數 臨時撥款卡關"}]
    assert [n["importance"] for n in news_rules.classify_news_importance(rows)] == ["critical", "critical", "high"]


MACRO = {"DXY": {"close": 106.33, "year_high": 106.62, "year_low": 95.1}, "VIX": {"close": 24.61, "year_high": 35.89},
         "10Y": {"close": 5.154, "year_high": 5.154}, "GOLD": {"close": 3880.0, "year_low": 3500.0}}


@pytest.mark.parametrize("said, want", [
    ("同一天美元指數收 106.33、處一年來最高檔。", "同一天美元指數收 106.33、接近一年高點 106.62。"),
    ("VIX 24.61 已進入警戒上緣並創一年新高，結構還在", "VIX 24.61 已進入警戒上緣並低於一年高點 35.89，結構還在"),
    ("10 年期美債殖利率 5.154%、創一年新高", "10 年期美債殖利率 5.154%、創一年新高"),          # 真的是新高
    ("美元指數走強，台積電股價創一年新高", "美元指數走強，台積電股價創一年新高"),                # 主詞是別人
    ("VIX9D 創一年新高", "VIX9D 創一年新高"),
    ("黃金跌至 3,880 美元，觸及一年低點", "黃金跌至 3,880 美元，觸及一年低點"),
    ("黃金跌至一年新低", "黃金跌至高於一年低點 3,500.00"),
    ("昨日美元指數收 106.33（一年新高）", "昨日美元指數收 106.33（接近一年高點 106.62）"),
    ("上週五 10 年期升到 4.9%、美元指數 106.33 創一年新高", "上週五 10 年期升到 4.9%、美元指數 106.33 接近一年高點 106.62"),
    *[(same, same) for same in (                                                                  # 外審 PR #119
        "若 VIX 創一年新高，避險賣壓將擴大", "12/16 美元指數收 106.62、創一年新高", "美元指數上週五一度衝到一年新高",
        "[美元指數創一年新高](https://example.com)", "美元指數收 106.33（一年新高 106.62）", "VIX 盤中創一年新高")],
])
def test_one_year_records_must_match_the_table(said, want):
    assert record_words.correct(said, MACRO)[0] == want
    assert figure_guard.safe(said, {"MACRO": MACRO}) == want


def _quotes(sox_pct, sox_prev, close=9831.265, day="2026-12-23"):
    return {"MACRO": {"SOX": {"close": close, "prev_close": sox_prev, "change_pct": sox_pct, "session": day}}}


def test_our_own_last_close_settles_a_wrong_daily_change():
    memory = [{"us_closes": {"SOX": ["2026-12-22", 9662.64]}}]
    quotes = _quotes(-2.91, 10125.62)                                          # 12/24:Yahoo 缺 12/22
    assert ss.recall(quotes, memory) == ["SOX"] and quotes["MACRO"]["SOX"]["change_pct"] == 1.75
    quotes = _quotes(0.0, 9831.265)                                            # 12/26:第二來源的前收等於收盤
    assert ss.recall(quotes, memory) == ["SOX"] and quotes["MACRO"]["SOX"]["prev_close"] == 9662.64
    quotes = _quotes(1.75, 9662.64)
    assert ss.recall(quotes, memory) == [] and "prev_source" not in quotes["MACRO"]["SOX"]


def test_memory_does_not_overrule_two_live_sources_or_a_split():
    """外審 PR #119:分割日兩個來源都是 +1%,本報存的是分割前的收盤。"""
    memory = [{"us_closes": {"SOX": ["2026-12-22", 9662.64], "QQQ": ["2026-12-22", 600.0]}}]
    for status in ("agreed", "disagree"):
        assert ss.recall(_quotes(-2.91, 10125.62) | {"SECOND_SOURCE": {status: ["SOX"]}}, memory) == []
    split = {"QQQ": {"close": 303.0, "prev_close": 300.0, "change_pct": 1.0, "date": "2026-12-23"}}
    assert ss.recall(split, memory) == [] and split["QQQ"]["change_pct"] == 1.0


def test_years_and_codes_before_a_comma_are_not_shared_numbers():
    assert slots.numbers("In 2026, sales; 2330, 2317,2454 與 1,234 點、2.43%") == {"1234", "2.43"}
    assert not slots.Told(["In 2026, tariffs rose 2.43%"]).told("2026年美國零售銷售增 2.43%")


def test_memory_only_speaks_about_the_session_right_before():
    assert ss.recall(_quotes(-2.91, 10125.62), [{"us_closes": {"SOX": ["2026-12-21", 10125.62]}}]) == []
    after_christmas = _quotes(5.0, 1.0, close=102.0, day="2026-12-28")
    assert ss.recall(after_christmas, [{"us_closes": {"SOX": ["2026-12-24", 100.0]}}]) == ["SOX"]   # 12/25 休市
    assert after_christmas["MACRO"]["SOX"]["change_pct"] == 2.0
    for broken in (None, [], [{"us_closes": {"SOX": "x"}}], [{}]):
        assert ss.recall(_quotes(1.0, 1.0), broken) == []


def test_doubtful_or_stale_closes_are_not_remembered():
    quotes = _quotes(1.75, 9662.64) | {"QQQ": {"close": 600.0, "date": "2026-12-23"}, "SPY": {"close": 700.0, "date": "2026-12-23", "stale": True},
                                       "SECOND_SOURCE": {"disagree": ["QQQ"]}}
    assert ss.closes(quotes) == {"SOX": ["2026-12-23", 9831.265]}
