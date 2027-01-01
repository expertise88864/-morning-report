"""2027-01-01 實信與那一班的問題:圖全部放不下、改壞的句子、時間說錯、重複。"""
import datetime as dt

import pytest

import local_news_routing as lr
import mail_design
import mail_figures
import mail_wide
import news_clock as nc
import official_quotes as oq
import period_card as pc
import record_words as rw
from email_inline import parse
from sports_news_selection import one_deal

TPE = dt.timezone(dt.timedelta(hours=8))


@pytest.mark.parametrize("said, want", [
    ("10 年期殖利率 5.20% 在一年的最高區，壓的是長期評價。", "10 年期殖利率 5.20% 接近一年高點 5.31%，壓的是長期評價。"),
    ("10 年期殖利率 5.20% 處於近一年最高區間。", "10 年期殖利率 5.20% 接近一年高點 5.31%。"),
    ("10 年期殖利率創一年新高。", "10 年期殖利率接近一年高點 5.31%。"),
    ("美元指數 106.44 在近一年最高檔。", "美元指數 106.44 接近一年高點 107.50。"),
])
def test_a_corrected_record_still_reads_as_a_sentence(said, want):
    macro = {"10Y": {"close": 5.20, "year_high": 5.31, "year_low": 3.96}, "DXY": {"close": 106.44, "year_high": 107.5, "year_low": 98}}
    assert rw.correct(said, macro)[0] == want


@pytest.mark.parametrize("happened, late", [
    ("聯準會 12/30 公布 12 月會議紀要，絕大多數官員認為 2027 年仍有必要升息。", True),
    ("聯準會 12/31 公布會議紀要。", False),                       # 報導是台北 1/1 清晨,美東還是 12/31
    ("川普 12/30 受訪。前情：12/29 公布的數據偏弱。", False),
    ("商務部將於 1/14 公布數據。", False),
    ("前值 12/10 公布。", False),                                  # 太早,是背景
    ("12/30 的報導說，公司公布財報。", False),
    ("成交量 1,012/30 公布。", False),
])
def test_a_story_first_seen_after_it_was_issued_makes_no_claim_about_trading(happened, late):
    assert nc._issued_before(happened, dt.datetime(2027, 1, 1, 5, 48, tzinfo=TPE)) is late


def test_the_year_ends_on_the_exchanges_last_close(monkeypatch):
    feed = [{"Date": "1151231", "Code": "0050", "ClosingPrice": "90.90"}, {"Date": "1151231", "Code": "2330", "ClosingPrice": "2,150.00"}]
    for name in ("EXPECTED", "VERIFIED", "_ROWS"):
        monkeypatch.setattr(oq, name, getattr(oq, name))
    monkeypatch.setattr(oq.tw_holidays, "CLOSED", frozenset({"2027-01-01"}))      # 正式那一班由 target_session 先填好
    oq.expect(dt.date(2027, 1, 4))
    oq.ensure(feed, None, [])
    rows = [("2026-12-30", 91.5)]
    quotes = {"MARKET_HISTORY": {"0050": [("2026-12-29", 90.8), *rows], "2330": [("2026-12-30", 2160.0), ("2026-12-31", 2155.0)], "SOX": rows},
              "LAST_TRADING_SESSION": "2026-12-31", "TW0050_PRED": {"last": 91.5}}          # 預估的基準可能退回舊價,不可以拿來當年底
    out = pc._official(quotes)
    assert out["0050"][-2:] == [("2026-12-30", 91.5), ("2026-12-31", 90.9)]
    assert out["2330"] == [("2026-12-30", 2160.0), ("2026-12-31", 2150.0)] and out["SOX"] == rows
    assert quotes["MARKET_HISTORY"]["0050"][-1] == ("2026-12-30", 91.5)          # 原本那份不動
    oq.ensure([feed[1], {**feed[0], "Date": "1151230", "ClosingPrice": "91.50"}], None, [])      # 整批是 12/31,0050 那列卻還是前一天的
    assert oq.close_on("2026-12-31", "0050") is None and oq.close_on("2026-12-31", "2330") == 2150.0
    monkeypatch.setattr(oq, "VERIFIED", "2026-12-30")                             # 證交所那份其實是前一天的
    out = pc._official(quotes)
    assert "0050" not in out                                                      # 不知道就少一列
    assert out["2330"][-1] == ("2026-12-31", 2155.0)                              # 日線自己就有那天


def test_one_source_name_is_enough():
    title = "台中出現首例茲卡病毒感染個案:ShareLife 台灣旅行趣 - ShareLife 台灣旅行趣"
    assert lr.one_source(title) == "台中出現首例茲卡病毒感染個案 - ShareLife 台灣旅行趣"
    for same in ("國民黨守住雙北 - 中央社", "台中：新年 - 聯合報", "專訪｜聯合報談房市 - 聯合報", ""):
        assert lr.one_source(same) == same
    kept = lr.select([("疫情", {"title": title, "link": "u", "raw": title})], [("疫情", "q")], 2, is_dup=lambda *_: False, seen_entry=lambda t: t)
    assert [i["title"] for i in kept.get("疫情", [])] in ([], ["台中出現首例茲卡病毒感染個案 - ShareLife 台灣旅行趣"])


def _rows(*titles):
    return [{"title": t, "link": str(i)} for i, t in enumerate(titles)]


def test_one_retirement_takes_one_place():
    a, b, c = "32歲吳明鴻元旦拋退休震撼彈　告別9年職棒球員生涯 - ETtoday運動雲", "台鋼雄鷹》吳明鴻確定卸下選手身分退休！ 感謝中信兄弟、台鋼雄鷹球迷支持 - TSNA", "富邦新洋投？前韓華右投 - DAZN"
    assert [r["title"] for r in one_deal(_rows(a, b, c))] == [b, c, a]


def test_different_people_keep_their_places():
    third = "富邦新洋投？前韓華右投 - DAZN"
    for pair in (("王威晨宣布退休震撼彈 - A", "周思齊引退震撼彈 - B"), ("王威晨宣布退休！高掛球鞋 - A", "周思齊告別球場！高掛球鞋 - B"),
                 ("王威晨宣布退休！高層表示遺憾 - A", "周思齊引退！高層表示遺憾 - B"), ("吳明鴻退休 - A", "吳明鴻遭禁賽十場 - B"), ("中信兄弟王威晨宣布退休 - A", "中信兄弟周思齊引退賽登場 - B"), ("大谷翔平動手術 - A", "山本由伸動手術 - B"),
                 ("吳明鴻退休 - A", "吳明鴻開轟 - B"), ("中華職棒球員退休潮 - A", "中華職棒今年退休球員名單 - B")):
        for rows in (_rows(*pair, third), _rows(*pair[::-1], third)):       # 第三則在後面,被降到備用才看得出來
            assert one_deal(rows) == rows, pair


def test_every_change_of_view_is_counted():
    blocks = parse("<ul><li data-item=1><div>甲</div></li><li>乙</li><li data-item=1><div>丙</div></li></ul>").tags()
    assert mail_design._size("敘事變化", blocks).startswith("3 則")


def test_figures_and_columns_share_one_limit_below_the_clip():
    assert mail_figures.LIMIT == mail_wide.LIMIT < 102_400
