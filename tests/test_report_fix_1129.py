"""11-29 週日綜合實信的三個問題。"""
import datetime as dt

import morning_report as mr
import week_review
from sports_quality import news_allowed


def test_local_news_source_markdown_link_keeps_only_the_text(monkeypatch):
    now_parsed = dt.datetime.now(dt.timezone.utc).timetuple()

    class Feed:
        def __init__(self, url):
            if "%E9%87%8D%E5%A4%A7%E5%BB%BA%E8%A8%AD" in url:
                self.entries = [{"title": "彰化市彰基癌症質子醫療大樓雙層天橋吊裝 交管3天 - [www.twjinmedia.com](https://www.twjinmedia.com)",
                                 "link": "https://news.example.com/a", "published_parsed": now_parsed}]
            else:
                self.entries = []
    monkeypatch.setattr(mr, "_feedparser_parse_url_with_timeout", lambda url, *a, **k: Feed(url))
    titles = [i["title"] for items in mr.fetch_local_news().values() for i in items]
    assert titles and all("](" not in t and "[" not in t for t in titles)
    assert any(t.endswith("- www.twjinmedia.com") for t in titles)


def test_combat_sports_are_not_listed_under_tennis():
    assert not news_allowed({"title": "「巴掌格鬥」打出流量 選手打到眼球破裂、腦出血死亡引爭議 - 世界新聞網"})
    assert news_allowed({"title": "榮登年終世界球后 哈薩克名將Rybakina放眼法網大滿貫 - 民視運動網"})


def test_weekly_stats_use_the_same_week_as_the_recap_table():
    """表格只列本週一至五;統計原本取最近 7 筆(含上週),n 與 MAE 對不上。"""
    def rec(day, pred, act):
        return {"date": day, "target_session_date": day, "pred_taiex": pred, "actual_open_taiex": act}
    hist = [rec("2026-11-19", 100.0, 120.0), rec("2026-11-20", 100.0, 120.0),
            rec("2026-11-23", 100.0, 101.0), rec("2026-11-24", 100.0, 102.0), rec("2026-11-27", 100.0, 103.0)]
    sunday = dt.date(2026, 11, 29)
    week = week_review.this_week(hist, sunday)
    assert [r["target_session_date"] for r in week] == ["2026-11-23", "2026-11-24", "2026-11-27"]
    stats = mr._compute_weekly_review_stats(week, today="2026-11-29")
    assert stats["taiex"]["n"] == 3 and stats["taiex"]["mae_pct"] == 2.0
    html = mr._render_weekly_recap_html(hist, sunday)
    assert "11/19" not in html and "11/23（一）" in html and "11/27（五）" in html
    assert "本週(週一至週五)" in mr._format_weekly_review(stats)


def test_mma_does_not_match_inside_english_names():
    """外審 PR #72:EMMA RADUCANU 的「MMA」不是格鬥;MMA賽事、UFC 仍排除。"""
    assert news_allowed({"title": "網球》EMMA RADUCANU 晉級次輪 - 自由體育"})
    assert not news_allowed({"title": "MMA賽事爆冷 台灣選手奪冠 - 自由體育"})
    assert not news_allowed({"title": "UFC 320 主賽結果 - 運動視界"})


def test_the_sunday_prompt_refers_to_the_same_week(monkeypatch):
    """外審 PR #72:寫稿指令也要指向「本週」統計,不能留著「最近 7 個」。"""
    import inspect
    src = inspect.getsource(week_review)
    assert "最近 7 個已結算" not in src and "【本週(週一至週五)已結算預測回顧】" in src


def test_post_election_thanks_and_victory_news_go_to_elections():
    """11-30 實信:謝票、宣布勝選的新聞被放進「建設」「建商動態」。"""
    import local_news_routing as lnr
    assert lnr.destination("建設", "彰化縣長當選人陳素月展開謝票行程 感謝鄉親支持 - 中華日報") == "選情"
    assert lnr.destination("建商動態", "台中彰化翻轉成綠地 何欣純、陳素月宣布勝選 - 公視新聞") == "選情"
    assert lnr.destination("建設", "台中捷運綠線延伸彰化有進展？陳素月曝與何欣純共識：4年內拚動工 - 翻爆") == "建設"
    assert lnr.destination("建設", "台中捷運綠線延伸彰化，市府公開票價試算 - 自由時報") == "建設"
    assert lnr.destination("建設", "彰化縣長開票結果出爐 - 中央社") == "選情"
