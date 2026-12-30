"""2026-12-30 第八輪稽核的回歸測試:前後接得上、報價與資安進素材、舊資料不當新資料。"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

import call_ledger
import cause_rule
import deep_read
import follow_up
import morning_report as mr
import news_rules
import newsroom
import told_before

MAILS = Path(__file__).resolve().parent.parent / "state/emails"
DAY = dt.date(2026, 12, 31)


def _clean(text, limit=400):
    return str(text or "")[:limit]


def _news(title, **more):
    return {"title": title, "summary": "這是一段夠長的內文摘要" * 8, **more}


def test_yesterday_means_what_the_letter_really_said():
    letters = follow_up.load(MAILS, DAY)
    assert max(day for day, _ in letters) == dt.date(2026, 12, 30) and len(letters) >= 3
    said = follow_up.previous(letters, _clean)
    assert "12/30" in said and "Google" in said and "<UNTRUSTED_SOURCE_DATA>" in said
    asked = follow_up.asked(letters, _clean)
    assert "12/29" in asked and asked.count("\n- ") <= follow_up.ASKED_MAX


def test_the_prompt_uses_the_letter_and_falls_back_to_headlines():
    letters = follow_up.load(MAILS, DAY)
    old = [{"date": "2026-12-30", "stance": "偏空", "critical_news": ["外電標題甲"]}]
    assert "外電標題甲" not in mr._format_narrative_delta(old, "2026-12-31", letters)
    assert "外電標題甲" in mr._format_narrative_delta(old, "2026-12-31")
    assert mr._format_narrative_delta(old, "2026-12-31", []) == mr._format_narrative_delta(old, "2026-12-31")


def test_sunday_and_broken_letters_are_skipped(tmp_path):
    (tmp_path / "2026-12-30.html.gz").write_bytes(b"not gzip")
    assert follow_up.load(tmp_path, DAY) == [] and follow_up.previous([], _clean) == "" == follow_up.asked([], _clean)
    assert all(day.weekday() != 6 for day, _ in follow_up.load(MAILS, DAY))


def test_a_story_we_followed_comes_back_when_it_moves():
    letters = told_before.load(MAILS, dt.date(2026, 12, 30))
    rows = follow_up.ongoing(letters, [_news("油輪在荷姆茲海峽遇襲"), _news("無關新聞")])
    assert [r[0] for r in rows] == ["荷姆茲海峽與油輪"] and follow_up.ongoing(letters, [_news("無關新聞")]) == []


def test_contract_prices_come_first_and_stock_talk_stays_out():
    rows = follow_up.prices([
        _news("記憶體股漲停!DDR5 概念股 3 檔一次看"), _news("大陸光通訊模組漲價 上漲10％至30％"),
        _news("美國強化出口管制，1Q27 DRAM 合約價估漲幅收斂，NAND Flash 轉為下跌"), _news("南韓 KOSPI 創高 DRAM 報價轉強")])
    assert [r["title"][:6] for r in rows] == ["美國強化出口", "大陸光通訊模"]


@pytest.mark.parametrize("title,found", [
    ("台積電傳遭駭客鎖定！放10天倒數計時器", True), ("AI投資狂熱 美11月貿易逆差飆破紀錄", True),
    ("國發會：景氣燈號連12紅", True), ("中研院估今年GDP成長13.62％ 明年7.16％", True),
    ("好市多 870 筆會員個資外洩", False), ("資安概念股受惠台積電遭駭", False), ("高盛看好明年 GDP", False)])
def test_official_numbers_and_breaches_reach_the_writer(title, found):
    assert bool(follow_up.announced([_news(title)])) is found


def test_each_event_takes_one_row_and_everything_is_cleaned():
    news = [_news("台積電遭勒索集團點名"), _news("台積電 7 家遭駭客勒索"), _news("景氣燈號連12紅")]
    assert len(follow_up.announced(news)) == 2
    text = follow_up.blocks([], news, lambda n: "[N1]", lambda t, *_: "已消毒", lambda n, c: "")
    assert text.count("已消毒") == 2 and "台積電" not in text


def test_a_failed_day_is_not_replaced_by_an_older_one(monkeypatch):
    """12/01:證交所逾時,類股表用了 11/26、個股用了 11/27 的買賣超,42 檔方向相反。"""
    asked = []

    def main(day):
        asked.append(day)
        if len(asked) <= 2:
            raise TimeoutError("slow")
        return [{"證券代號": "2330", "外陸資買賣超股數(不含外資自營商)": "7,000,000", "投信買賣超股數": "0", "自營商買賣超股數": "0"}]

    monkeypatch.setattr(mr, "_twse_main_api", main)
    monkeypatch.setattr(mr, "_twse_openapi", lambda _: [])
    assert mr.fetch_twse_institutional() == {} and len(asked) == 2 and len(set(asked)) == 1


def test_a_holiday_still_steps_back(monkeypatch):
    days = iter([[], [{"證券代號": "2330", "外陸資買賣超股數(不含外資自營商)": "7,000", "投信買賣超股數": "0", "自營商買賣超股數": "0"}]])
    monkeypatch.setattr(mr, "_twse_main_api", lambda _: next(days))
    assert mr.fetch_twse_institutional()["2330"]["foreign"] == 7000


@pytest.mark.parametrize("gap,streak", [(None, 1), (1, 1), (0, 0)])
def test_a_streak_never_jumps_over_a_missing_day(monkeypatch, gap, streak):
    """外資:昨天買、前天賣、更早都買。前天那次逾時,以前會變成「連 5 買」。"""
    asked = []

    def main(day):
        asked.append(day)
        if gap is not None and len(asked) - 1 == gap:
            raise TimeoutError("slow")
        return [{"證券代號": "2330", "外陸資買賣超股數": "-5" if len(asked) == 2 else "5", "投信買賣超股數": "0", "自營商買賣超股數": "0"}]

    monkeypatch.setattr(mr, "_twse_main_api", main)
    row = mr.fetch_twse_institutional_cumulative(days_back=10, target_codes={"2330"})["2330"]
    assert mr._calc_inst_streaks(row.get("daily") or [])["foreign_streak"] == streak


def test_writing_never_takes_the_time_needed_to_send(monkeypatch):
    seen = []
    monkeypatch.setattr(mr, "_run_seconds_left", lambda: 300.0)
    monkeypatch.setattr(mr, "_call_llm_analysis_impl", lambda *a, **k: seen.append(mr._llm_remaining_seconds()) or "")
    mr.call_llm_analysis({}, {}, {}, [])
    assert 0 < seen[0] <= 60


def test_a_warship_is_not_a_fed_official():
    ship = {"title": "US Democrats warn against attack on Cuba", "summary": 'The warship Hershel "Woody" Williams sails'}
    fed = {"title": "Williams says rates may rise", "summary": "The New York Fed president spoke on inflation"}
    chair = {"title": "Warsh speaks", "summary": ""}
    news_rules.classify_news_importance([ship, fed, chair])
    assert ship.get("category") != "fed" and fed["category"] == chair["category"] == "fed"


def test_an_old_alert_says_how_long_it_has_been_on():
    flat, high = [0.5, 0.52] * 40, [0.6] * 30
    series = flat + high
    mean = sum(series) / len(series)
    spread = (sum((x - mean) ** 2 for x in series) / len(series)) ** 0.5
    row = follow_up.standing(series, 15, mean, spread)
    assert row["lit_days"] >= 5 and "不是今天的新消息" in follow_up.standing_note(row)
    assert follow_up.standing([0.5] * 40, 15, 0.5, 0.0) == {} and "最近才出現" in follow_up.standing_note({})


@pytest.mark.parametrize("text,bad", [
    ("若 12/30 加權指數收盤站回 38,774 點", True), ("若費半止穩、台積電 ADR 轉強", True),
    ("2/9 五大 AI 公司執行長到眾院作證，若提出具體法案，就要改變看法", False), ("1/14 台積電法說若下修資本支出", False)])
def test_next_steps_name_an_event_not_a_price(text, bad):
    assert bool(deep_read.vague("- 重點｜標題｜事實\n  接下來看｜" + text)) is bad


def test_market_worry_needs_a_source_and_a_missing_claim_is_checked():
    assert cause_rule.notes("市場擔心美國更積極監管 AI，Alphabet 跌 1.59%。")
    assert not cause_rule.notes("主持人提到市場擔心升息，費半跌 1%。")
    assert cause_rule.missing("報導未揭露下修幅度與金額。") and cause_rule.missing("缺乏運價以外的支撐證據。")
    assert not cause_rule.missing("俄羅斯尚未簽署協議，警報尚未解除。")


def test_the_editor_lists_every_reason_and_every_skipped_story():
    ids = {f"N{i}" for i in range(1, 40)}.__contains__
    raw = ("主軸｜美股下跌而台股等開盤確認｜[N1][N2]\n反面｜台股昨天大漲｜[N3]\n"
           "原因｜AI 監管疑慮、美債殖利率升破 5%｜[N4]\n不選｜荷姆茲｜只有評論\n"
           + "".join(f"選題｜{s}｜事件{n}｜[N{n + 5}]｜結果\n" for n, s in enumerate(["七"] * 3 + ["七之二"] * 4 + ["八"] * 4 + ["九"] * 4 + ["十"] * 2)))
    plan = newsroom.parse_plan(raw, ids)
    assert plan["reasons"] == "AI 監管疑慮、美債殖利率升破 5%" and plan["passed"] == ["荷姆茲:只有評論"]
    assert "要列全" in newsroom._brief(plan)
    assert "要列全" not in newsroom._brief(newsroom.parse_plan(raw.replace("原因｜AI 監管疑慮、美債殖利率升破 5%｜[N4]", "原因｜沒有"), ids))


def test_a_level_already_reached_is_said_so():
    call = {"t": "台股反彈要站上 38,000 點才算延續", "on": "2026-12-29", "status": "open", "m": "TAIEX"}
    closes = {"MARKET_HISTORY": {"TAIEX": [["2026-12-28", 37869.0], ["2026-12-29", 38774.0]]}}
    said = call_ledger._reached(call, closes, "2026-12-30")
    assert "38,774" in said and "已站上 38,000 點" in said
    assert call_ledger._reached({**call, "t": "台股要站上 39,000 點"}, closes, "2026-12-30") == ""
    assert call_ledger._reached({**call, "t": "外資還沒有回來"}, closes, "2026-12-30") == ""
    # 別的指數的點位不可拿加權來對(外審 PR #150)
    assert call_ledger._reached({**call, "m": "NDX", "t": "須站上 25,000 點才算轉強"}, closes, "2026-12-30") == ""
    assert call_ledger._reached({**call, "t": "那斯達克100 需站上 25,000 點,台股才穩"}, closes, "2026-12-30") == ""


def test_the_fixture_archive_keeps_the_real_misses():
    """12/30 那天抓到但沒寫的四件,現在都會出現在素材裡。"""
    import gzip
    with gzip.open(MAILS.parent / "news_memory/2026-12-30.json.gz", "rt", encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    titles = " ".join(r["title"] for r in follow_up.announced(rows))
    assert all(word in titles for word in ("台積電", "貿易逆差", "中研院", "MyData"))
    assert "合約價" in follow_up.prices(rows)[0]["title"]
