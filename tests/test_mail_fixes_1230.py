"""2026-12-30 實信的回歸測試。"""
from __future__ import annotations

import datetime as dt
import gzip
import re
from pathlib import Path

import pytest

import ahead
import figure_wording
import forecast_review
import index_drivers
import legacy_watch
import local_news_routing
import podcast_card
import prose_lint
import report_polish
import sports_news_selection
from news_display_quality import relevant
from reader_prose import public_sections

MAIL = Path(__file__).resolve().parent.parent / "state/emails/2026-12-30.html.gz"
WATCH = "- 加權指數今日開盤是否落在預估 38,510 點附近（觀察期：今日）\n- 台積電 ADR 是否跌破 340 美元（觀察期：5 天內）\n"
TAIWAN = "## 十、台灣本地動態\n" + WATCH + "\n**政府個資平台外洩**\n數發部公布。\n\n"
END = "## 十一、我的明確立場\n中性\n"


def test_sports_tables_survive_a_team_name_with_a_number(capsys):
    if not MAIL.exists():
        pytest.skip("當天的信已不在保存範圍")
    out = report_polish.display_pass(gzip.open(MAIL, "rt", encoding="utf8").read())
    assert "mail_table_kept" not in capsys.readouterr().out
    plain = re.sub(r"<[^>]+>|\s|\u200a|\u2009", "", out)
    assert plain.count("費城76人") == 1 and "賭盤：" not in plain


def test_watch_points_without_a_heading_go_back_to_their_own_section():
    out = legacy_watch.lift(TAIWAN + END)
    assert "觀察期" not in out[:out.index("## 觀察觸發點")] and out.index("## 觀察觸發點") < out.index("## 十一、")
    assert out.count("觀察期") == 2 and "政府個資平台外洩" in out
    assert [t["horizon"] for t in legacy_watch.parse(TAIWAN + END)["watch_triggers"]] == ["intraday", "1-5d"]
    page = public_sections(TAIWAN + "## 我的明確立場\n中性\n")
    assert page.index("政府個資平台外洩") < page.index("情境推演與後續觀察") < page.index("今日開盤是否落在") < page.index("我的明確立場")


@pytest.mark.parametrize("text", [
    "## 觀察觸發點\n" + WATCH + "\n" + END,
    "## 十、台灣本地動態\n- 觀察期：公告後 60 天內完成\n- [w12] 未觸發：還沒到（觀察期：今日）\n\n" + END,
    "",
])
def test_lift_leaves_everything_else_alone(text):
    assert legacy_watch.lift(text) == text


def test_lift_replaces_an_empty_heading():
    text = "## 觀察觸發點\n\n" + TAIWAN + END
    out = legacy_watch.lift(text)
    assert out.count("## 觀察觸發點") == 1 and legacy_watch.lift(out) == out and "## 十、台灣本地動態" in out
    assert len(legacy_watch.parse(text)["watch_triggers"]) == 2


def test_lift_without_a_stance_section_appends_at_the_end():
    assert legacy_watch.lift("## 八、科技\n內容\n" + WATCH).rstrip().endswith("（觀察期：5 天內）")


def _index(index):
    rows = [{"Code": "2330", "Date": "1151229", "ClosingPrice": "2140", "Change": "50"}]
    return index_drivers.drivers(rows, {"2330": {"shares": 1000}}, 38774.44, 2.39, "2026-12-29", None, index)


def test_index_points_use_the_real_previous_close():
    assert _index([("2026-12-28", 37870.34), ("2026-12-29", 38774.44)])["points"] == 904
    assert _index(None)["points"] == 905
    assert _index([("2026-12-24", 37000.0), ("2026-12-29", 38774.44)])["points"] == 905     # 前一天缺資料:不用更早的收盤
    assert _index([("2026-12-28", 37870.34)])["points"] == 905                               # 當天還沒進來


def test_estimate_outside_the_four_methods_says_why():
    def shown(pred):
        return forecast_review.render([], [("台積電", 2140.0, pred, "")], "2026-12-30", ranges={"台積電": (2034.0, 2127.0)})
    assert "四種算法 2,034–2,127（未修正）；預估另加近期誤差修正" in shown(2134.72)
    assert "未修正" not in shown(2100.0)


def test_podcast_headline_uses_the_year_the_points_give():
    points = ["Counterpoint估2028年AI伺服器所需HBM容量達2024年的35倍。"]
    card = podcast_card.render({"show": "科技報橘", "title": "x", "digest": {
        "headline": "2028年容量估達今年35倍", "summary_points": points}}, "")
    assert "2028年容量估達2024 年的 35 倍" in card
    assert podcast_card._base_year("估達今年3倍", points) == "估達今年3倍"


def test_podcast_ticker_is_written_once(monkeypatch):
    monkeypatch.setattr("podcast_stance.direction", lambda ticker: "bearish")
    names = podcast_card._names({"tickers": [{"name": "iShares半導體ETF (SOXX)", "code": "SOXX"}, {"name": "台積電", "code": "2330"}]}, "bearish")
    assert names == "iShares半導體ETF (SOXX)、台積電（2330）"


def test_same_local_story_in_two_editions_is_kept_once():
    rows = [("建商動態", {"title": t, "link": str(i)}) for i, t in enumerate((
        "台中六建商新案單價站上8字頭- 日報 - 工商時報", "台中六建商新案單價站上8字頭- 產業特刊- 工商時報 - 中時新聞網",
        "台中建商聯手推案 第四季量增 - 經濟日報"))]
    got = local_news_routing.select(rows, [("建商動態", "q", 2)], 2, is_dup=lambda *_: False, seen_entry=lambda t: t)
    assert [r["link"] for r in got["建商動態"]] == ["0", "2"]


def test_traffic_column_is_about_traffic():
    assert not relevant("交通異動", "行政執行署臺中分署暨廉政署中部地區調查組合併辦公大樓 明日開工動土典禮 - 鏡週刊Mirror Media")
    assert relevant("交通異動", "台中台74線驚現「障礙賽」！粉紅色塑膠籃散落車道 - newsdaily.tw")
    assert relevant("交通異動", "台74線 9月24日夜間施工") and relevant("交通異動", "國1彰化段明起夜間封閉施工")
    assert relevant("交通異動", "國道1號雲林段11月30日起分三階段施工")


def test_one_trade_takes_one_slot_when_there_is_other_news():
    now = dt.datetime(2026, 12, 30, 6, tzinfo=dt.timezone(dt.timedelta(hours=8)))
    titles = ["NBA》勇士為了AD送走格林 美媒曝到期合約成交易關鍵- 籃球 - TSNA體育新聞團隊", "快訊／NBA驚天交易　勇士送走追夢綠換來明星長人「一眉」戴維斯 - ETtoday運動雲",
              "NBA》震撼交易！勇士送走4冠功臣格林 3將加首輪籤換回AD - Yahoo運動", "NBA》塞爾提克四連勝 塔圖姆轟40分 - 自由體育", "NBA》湖人與太陽談交易 - UDN"]
    rows = [{"title": t, "link": t, "published_parsed": (2026, 12, 29, 18, 0, 0)} for t in titles]
    chosen = [r["title"] for r in sports_news_selection.select(rows, now, topic="NBA")[0]]
    assert sum("勇士" in t for t in chosen) == 1 and titles[3] in chosen and titles[4] in chosen
    assert len(sports_news_selection.select(rows[:3], now, topic="NBA")[0]) == 3     # 沒有別的消息時照樣三則


def test_a_spare_story_does_not_block_another_teams_trade():
    rows = [{"title": t} for t in ("NBA》湖人與太陽談交易 - UDN", "快訊／NBA驚天交易　勇士送走追夢綠換來明星長人「一眉」戴維斯 - ETtoday", "NBA》勇士從湖人交易換來戴維斯 送走格林 - TSNA")]
    assert [r["title"][:6] for r in sports_news_selection.one_deal(rows)] == ["NBA》湖人", "快訊／NBA", "NBA》勇士"]


def test_field_names_and_statistics_become_plain_words():
    assert figure_wording.plain("2330 今日模型主要參考 2,134.72 元，評價先承受壓力。") == "本報估 2330 今天開盤約 2,135 元，評價先承受壓力。"
    assert figure_wording.plain("2330 今日參考價 2,134.72 元，也低於昨收 2,140 元。").startswith("本報估 2330 今天開盤約 2,135 元，也低於")
    assert figure_wording.plain("類股相關結構壓縮訊號出現 Absorption Ratio 標準化偏移 +2.2σ，類股連動性增強") == "類股同漲同跌的程度高於平常 2.2 個標準差，類股連動性增強"
    assert figure_wording.plain("合計僅淨空 683 口，這個部位只是規模標記。") == "合計僅淨空 683 口。"
    assert figure_wording.plain("2330 收盤參考 2,140.00 元") == "2330 收盤參考 2,140.00 元"


def test_the_same_sentence_twice_in_one_story_is_flagged():
    story = ("重點 3｜古巴空襲外溢台海風險\n發生什麼｜美軍週一凌晨空襲古巴，彭博與華爾街日報讀者投書警告，這可能消耗美軍資源，削弱對台海嚇阻。\n"
             "為什麼重要｜地緣風險升溫。彭博與華爾街日報投書警告，美國因古巴與伊朗分散軍事資源，可能削弱台海嚇阻。")
    assert "分散軍事資源" in prose_lint.repeated(story) and "同一件事" in prose_lint.notes(story)[0]
    assert not prose_lint.repeated("重點 1｜台積電明年先進製程傳漲價 5% 至 10%\n發生什麼｜台積電通知客戶明年先進製程漲價，幅度 5% 至 10%。\n市場反映了多少｜ADR 昨晚跌 1.56%，還看不出反應。")


def test_calendar_says_the_fed_minutes_plainly():
    page = ahead.render([{"date": dt.date(2026, 12, 31), "time": "03:00", "title": "FOMC 會議紀要（台北時間）", "note": "看委員對下次利率的分歧"}])
    assert "聯準會會議紀要" in page and "（台北時間）" not in page
