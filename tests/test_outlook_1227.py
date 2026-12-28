"""2027 展望只出現一次,八題每題都有答案、根據與判定方式(2026-12-27)。"""
import datetime as dt
import inspect
import re

import morning_report as mr
import outlook_2027 as ol


def test_the_outlook_appears_only_on_its_sunday():
    assert ol.DAY.weekday() == 6
    page = re.sub(r"<[^>]+>", " ", ol.render(ol.DAY))
    assert "2027 展望" in page and page.count("判定：") == len(ol.QUESTIONS) == 8
    assert "明年" not in page, "1/3 寄出時「明年」是 2028"
    assert ol.render(dt.date(2026, 12, 27)) == "" == ol.render(dt.date(2027, 1, 10))
    assert "_outlook.render" in inspect.getsource(mr.run_weekend_digest)


def test_every_question_can_be_scored_later():
    for ask, answer, sure, why, turn, by in ol.QUESTIONS:
        assert ask.endswith("？") and answer in ("會", "不會") and 5 <= sure <= 9 and why and turn and by


def test_the_house_table_matches_the_sentence_above_it():
    ranges = {name: [int(x.replace(",", "")) for x in span.split("–")] for name, span, _ in ol.HOUSES}
    assert len(ranges) == 7 and all(high >= 50000 for _, high in ranges.values())
    assert all(35000 <= low <= 37500 for name, (low, _) in ranges.items() if name != "中信")


def test_the_theme_section_is_replaced_by_the_weekly_risk(monkeypatch, tmp_path):
    monkeypatch.setattr(mr, "NEWS_MEMORY_DIR", tmp_path)
    monkeypatch.setattr(mr, "EVENT_TIMELINE_FILE", tmp_path / "none.json")
    prompts = {}
    for day in (dt.date(2027, 1, 3), dt.date(2027, 1, 10)):
        news = [{"date": str(day - dt.timedelta(days=3)), "critical_news": ["眾院通過晶片管制"]}]
        monkeypatch.setattr(mr, "load_history_state", lambda news=news: news)
        prompts[day.day] = mr._build_week_review_prompt(dt.datetime(day.year, day.month, day.day, 6, tzinfo=mr.TPE))
    for prompt in prompts.values():        # 2026-12-28:主題進度由程式排的「本週最重要的一個風險」取代
        assert "### 主題進度" not in prompt and "分二段" in prompt
