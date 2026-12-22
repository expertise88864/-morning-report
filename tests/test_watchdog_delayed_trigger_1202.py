"""12-02 事故:08:17 那班看門狗被 GitHub 拖到隔天台北 00:15 才跑,
把「今天(已換日)的晨報還沒到時間」判成沒跑起來並自動補寄,半夜寄出一封
用美股盤中價與舊台股資料的晨報;真正的排程隨後因「今天已寄過」空轉。"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import report_watchdog as w                                   # noqa: E402


def _at(h, m=0):
    return dt.datetime(2026, 12, 2, h, m, tzinfo=w.TPE)


def test_no_judgement_before_todays_report_could_exist():
    assert not w.in_judgement_window(_at(0, 15))
    assert not w.in_judgement_window(_at(6, 59))
    assert w.in_judgement_window(_at(8, 17))
    assert w.in_judgement_window(_at(16, 40))


def test_a_delayed_midnight_trigger_never_dispatches_a_rescue():
    posts = []
    ok, why = w.rescue(_at(0, 15), 1, get_json=lambda u: {"workflow_runs": []},
                       post=lambda url, body: posts.append(url))
    assert not ok and not posts and "排程延遲" in why


def test_a_delayed_midnight_trigger_does_not_raise_a_false_incident(monkeypatch):
    class _Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _at(0, 15)
    monkeypatch.setattr(w.dt, "datetime", _Clock)
    monkeypatch.setattr(w, "_assess", lambda now: (_ for _ in ()).throw(AssertionError("不該判定")))
    assert w.main() == w.RC_OK


def test_conclusion_source_markdown_link_keeps_only_the_name():
    """12-01 實信:今日結論尾端出現 markdown 來源連結原始碼。
    外審 PR #74:結論卡沒有採集網址驗證,不可做成可點擊連結。"""
    import brief_blocks
    url = "https://uncollected.example/story"
    row = f"外資買超。　[鉅亨]({url})"
    for out in (brief_blocks.lead("中性", row, []), brief_blocks.calls([("結論", row, "跌破月線")])):
        assert "](" not in out and url not in out and "<a " not in out and "鉅亨" in out


def test_live_stream_listing_pages_are_not_tennis_news():
    """12-01 實信:網球消息出現懂球帝的「直播」頁。"""
    from sports_quality import news_allowed
    assert not news_allowed({"title": "貝爾特蘭-魯比奧 vs 格雷-沃爾茲克 直播 - 懂球帝"})
    assert not news_allowed({"title": "巴塔爾金vs安東尼奧直播_ATP挑戰賽特木科站 男單影片直播網上觀看_網球動畫直播 - 懂球帝"})
    assert news_allowed({"title": "網球｜阿爾卡拉斯16連勝沒用！義大利靠決勝雙打擊退西班牙 勇奪台維斯盃四連霸 - 知新聞"})
