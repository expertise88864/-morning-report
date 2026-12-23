"""2026-12-10/11 實信:游庭皓同一集重複上傳三次都進信;Next Gen 網球誤標;使用者加五檔節目。"""
import datetime as dt
import json
import re
from pathlib import Path
from types import SimpleNamespace

import morning_report as mr
import podcast_digest as pd
import podcast_reupload as reup
import sports_quality

T_Q = "2026/12/9(三)輝達連五跌 台股還有救?升息在即 美股扛得住?【早晨財經速解讀】"
T_NOQ = "2026/12/9(三)輝達連五跌 台股還有救?升息在即 美股扛得住【早晨財經速解讀】"


def _rfc(ts: dt.datetime) -> str:
    return ts.strftime("%a, %d %b %Y %H:%M:%S GMT")


def _ep(guid, title, published, shown=None, processed=None):
    return {"guid": guid, "title": title, "published": _rfc(published), "shown_at": shown,
            "processed_at": (processed or published).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "digest": {"summary_points": [f"{guid} 重點一", f"{guid} 重點二"]}}


def test_title_key_ignores_punctuation_but_not_short_titles():
    assert reup.title_key(T_Q) == reup.title_key(T_NOQ) != ""
    assert reup.title_key("EP721 | 🌵") == ""   # 太短不判定,避免誤砍


def test_same_batch_reuploads_keep_only_newest():
    base = dt.datetime(2026, 12, 9, 4, 39, tzinfo=dt.timezone.utc)
    eps = [_ep("b", T_Q, base + dt.timedelta(minutes=22)), _ep("a", T_Q, base)]
    assert [e["guid"] for e in reup.drop_reuploads(eps)] == ["b"]


def test_reupload_of_an_already_shown_episode_is_dropped():
    base = dt.datetime(2026, 12, 9, 4, 39, tzinfo=dt.timezone.utc)
    eps = [_ep("late", T_NOQ, base + dt.timedelta(hours=18, minutes=30)),
           _ep("shown", T_Q, base, shown="2026-12-09T22:20:42Z")]
    kept = reup.drop_reuploads(eps)
    assert [e["guid"] for e in kept] == ["shown"]   # 已顯示的那集留著讓呼叫端略過


def test_same_title_a_week_apart_is_a_new_episode():
    base = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    eps = [_ep("w2", "Weekly Market Roundup Special", base + dt.timedelta(days=7)),
           _ep("w1", "Weekly Market Roundup Special", base, shown="2026-12-01T22:00:00Z")]
    assert [e["guid"] for e in reup.drop_reuploads(eps)] == ["w2", "w1"]


def test_missing_dates_never_dedupe():
    assert not reup.is_reupload(reup.title_key(T_Q), None, [(reup.title_key(T_Q), None)])


def test_morning_report_shows_the_episode_once(tmp_path, monkeypatch):
    now = dt.datetime.now(dt.timezone.utc)
    path = tmp_path / "podcast_digest.json"
    monkeypatch.setattr(mr, "PODCAST_DIGEST_FILE", path)
    monkeypatch.setattr(mr, "_radar_processed_guids", lambda: set())
    eps = [_ep("c", T_NOQ, now - dt.timedelta(hours=20)),
           _ep("b", T_Q, now - dt.timedelta(hours=38)),
           _ep("a", T_Q, now - dt.timedelta(hours=38, minutes=22))]
    path.write_text(json.dumps({"haojiao": {"name": "游庭皓的財經皓角", "episodes": eps}}), encoding="utf-8")
    assert [e["guid"] for e in mr.load_podcast_digest()] == ["c"]
    mr.mark_podcast_episodes_shown([{"guid": "c"}])
    assert mr.load_podcast_digest() == []   # 隔天不會再冒出舊版本


def _feed_entry(guid, title, hours_ago, minutes=30):
    pub = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)
    return {"id": guid, "title": title, "published": _rfc(pub), "itunes_duration": str(minutes * 60),
            "enclosures": [{"href": f"https://example.com/{guid}.mp3"}]}


def test_producer_does_not_transcribe_reuploads(monkeypatch):
    entries = [_feed_entry("new", T_NOQ, 2), _feed_entry("b", T_Q, 20), _feed_entry("a", T_Q, 20.4)]
    cfg = {"key": "haojiao", "name": "游庭皓的財經皓角", "search": "x", "country": "TW"}
    monkeypatch.setattr(pd, "resolve_feed_url", lambda *a, **k: "https://feed")
    monkeypatch.setattr(pd, "parse_feed_url", lambda url: SimpleNamespace(entries=entries))
    assert [f[0]["id"] for f in pd.find_new_episodes(cfg, {}, limit=5)] == ["new"]
    done = {"haojiao": {"name": "x", "episodes": [_ep("old", T_Q, dt.datetime.now(dt.timezone.utc)
                                                      - dt.timedelta(hours=20))]}}
    entries[:] = [_feed_entry("again", T_NOQ, 1)]
    assert pd.find_new_episodes(cfg, done, limit=5) == []


def test_long_titles_compare_on_the_full_title():
    head = "很長的標題" * 30
    assert reup.title_key(head + "上集") != reup.title_key(head + "下集")   # 前 120 字相同的兩集不誤判
    assert reup.stored_key({"title": (head + "上集")[:120]}) == ""          # 舊資料標題已截斷 → 不判定
    assert reup.stored_key({"title": "x", "title_key": reup.title_key(head + "上集")}) == reup.title_key(head + "上集")


def test_producer_stores_full_key_and_updated_date(monkeypatch, tmp_path):
    head = "很長的標題" * 30
    entry = _feed_entry("one", head + "上集", 2)
    entry["updated"] = entry.pop("published")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pd, "download_audio", lambda url, dest: True)
    monkeypatch.setattr(pd, "transcribe_audio", lambda *a, **k: "字" * 600)
    monkeypatch.setattr(pd, "deepseek_digest", lambda *a, **k: {"summary_points": []})
    state = {}
    assert pd.process_episode({"key": "s", "name": "S"}, state, entry, "https://example.com/a.mp3")
    saved = state["s"]["episodes"][0]
    assert saved["title_key"] == reup.title_key(head + "上集") and saved["published"] == entry["updated"]
    again = _feed_entry("two", head + "上集", 1)   # 換 guid 重貼 → 不再轉錄
    monkeypatch.setattr(pd, "resolve_feed_url", lambda *a, **k: "https://feed")
    monkeypatch.setattr(pd, "parse_feed_url", lambda url: SimpleNamespace(entries=[again]))
    assert pd.find_new_episodes({"key": "s", "name": "S", "search": "S"}, state) == []


def test_crossover_twin_does_not_take_a_slot():
    import podcast_pick
    eps = [_show_ep("科技報橘", "t"), _show_ep("M觀點", "m"), _show_ep("財經M平方", "x"),
           _show_ep("敏迪選讀", "d"), _show_ep("All-In Podcast", "p")]

    def dedup(lst):   # 假設 M觀點 與財經M平方 是同一場聯名特輯
        return [e for e in lst if not (e["guid"] == "x" and any(o["guid"] == "m" for o in lst))]
    got = [e["guid"] for e in podcast_pick.pick_daily(eps, {}, dedup=dedup)]
    assert got == ["t", "m", "d", "p"]
    # 只有四檔時:財經M平方最新集是聯名重複 → 改用它的第二集,不會只剩三則
    eps4 = eps[:3] + [_show_ep("財經M平方", "x2"), eps[3]]
    got = [e["guid"] for e in podcast_pick.pick_daily(eps4, {}, dedup=dedup)]
    assert got == ["t", "m", "x2", "d"]


def test_processed_at_is_not_a_publish_date():
    ep = {"title": T_Q, "published": "", "processed_at": "2026-12-10T22:16:33Z"}
    assert reup.published_at(ep) is None
    eps = [dict(ep, guid="x"), dict(ep, guid="y")]
    assert len(reup.drop_reuploads(eps)) == 2   # 缺發布日不判定為同一集


def test_producer_keeps_newest_reupload_whatever_the_feed_order(monkeypatch):
    entries = [_feed_entry("old", T_Q, 20), _feed_entry("new", T_NOQ, 2)]
    cfg = {"key": "haojiao", "name": "x", "search": "x", "country": "TW"}
    monkeypatch.setattr(pd, "resolve_feed_url", lambda *a, **k: "https://feed")
    monkeypatch.setattr(pd, "parse_feed_url", lambda url: SimpleNamespace(entries=entries))
    assert [f[0]["id"] for f in pd.find_new_episodes(cfg, {}, limit=5)] == ["new"]


def test_unpicked_episodes_do_not_strip_points_from_picked_ones(tmp_path, monkeypatch):
    now = dt.datetime.now(dt.timezone.utc)
    shared = "主持人認為長天期美債殖利率見頂之前股市修正不會結束"

    def ep(guid, title, pts):
        return {"guid": guid, "title": title, "published": _rfc(now - dt.timedelta(hours=3)),
                "processed_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "digest": {"summary_points": pts}}
    state = {k: {"name": n, "episodes": [ep(k, f"{n} 本集", pts)]} for k, n, pts in [
        ("gooaye", "股癌", ["股癌一", "股癌二"]),
        ("techorange", "科技報橘", ["科技一", "科技二"]),
        ("mviewpoint", "M觀點", [shared, "M觀點獨有一"]),
        ("mindiworld", "敏迪選讀", [shared, "敏迪獨有一", "敏迪獨有二"]),
        ("allin", "All-In Podcast", ["p1", "p2"]), ("semidoped", "Semi Doped", ["b1", "b2"])]}
    # M觀點昨天剛出現過 → 今天輪不到它;它和敏迪共享一條重點
    state["mviewpoint"]["episodes"].append(dict(ep("old", "M觀點 上一集標題", ["x", "y"]),
                                                published=_rfc(now - dt.timedelta(days=4)),
                                                shown_at=now.strftime("%Y-%m-%dT%H:%M:%SZ")))
    path = tmp_path / "podcast_digest.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(mr, "PODCAST_DIGEST_FILE", path)
    monkeypatch.setattr(mr, "_radar_processed_guids", lambda: set())
    got = {e["show"]: e["digest"]["summary_points"] for e in mr.load_podcast_digest()}
    assert "M觀點" not in got and len(got) == 5 and "股癌" in got
    assert shared in got["敏迪選讀"]   # 沒入選的 M觀點不能吃掉敏迪的重點


def test_producer_title_filter_and_pinned_feed(monkeypatch):
    entries = [_feed_entry("h", "【下班經濟學＿健康】糖尿病注意", 2),
               _feed_entry("s", "【下班經濟學_股票】台股再度失守4萬點", 3),
               _feed_entry("w", "熱議！華爾街》AI 真的在取代白領工作", 4)]
    cfg = next(p for p in pd.PODCASTS if p["key"] == "afterwork")
    monkeypatch.setattr(pd, "resolve_feed_url", lambda *a, **k: "https://feed")
    monkeypatch.setattr(pd, "parse_feed_url", lambda url: SimpleNamespace(entries=entries))
    assert [f[0]["id"] for f in pd.find_new_episodes(cfg, {}, limit=5)] == ["s", "w"]

    def boom(*a, **k):
        raise AssertionError("釘了 feed 就不該再查 iTunes")
    monkeypatch.setattr(pd, "resolve_feed_url", boom)
    urls = []
    monkeypatch.setattr(pd, "parse_feed_url", lambda url: urls.append(url) or SimpleNamespace(entries=[]))
    pd.find_new_episodes({"key": "pin", "name": "x", "search": "x", "feed": "https://feeds.example/pin"}, {})
    assert urls == ["https://feeds.example/pin"]


def test_new_shows_are_subscribed_and_displayed():
    names = {p["name"] for p in pd.PODCASTS}
    for name in ("投資嗨什麼", "下班經濟學", "Semi Doped"):
        assert name in names
    assert names <= set(mr._PODCAST_DISPLAY_RANK)   # 白名單漏登錄 = 轉錄了卻永遠不進信
    # 英文只留 All-In 與 Semi Doped(12-11 留三檔,12-23 使用者再刪 Prof G Markets):已刪的不轉錄、state 殘留也不進信
    english = {p["name"] for p in pd.PODCASTS if p.get("lang") == "en"}
    assert english == {"All-In Podcast", "Semi Doped"}
    assert not {"The Circuit", "Forward Guidance", "Big Technology Podcast", "Prof G Markets"} & set(mr._PODCAST_DISPLAY_RANK)
    rank = mr._PODCAST_DISPLAY_RANK
    assert rank["下班經濟學"] < rank["All-In Podcast"] < rank["Semi Doped"]   # 台灣節目在前


def _show_ep(show, guid):
    return {"show": show, "guid": guid, "digest": {"summary_points": ["a", "b"]}}


def test_daily_pick_quota_four_or_five_with_gooaye():
    import podcast_pick
    eps = [_show_ep("股癌", "g1"), _show_ep("游庭皓的財經皓角", "h1"), _show_ep("游庭皓的財經皓角", "h2"),
           _show_ep("財報狗", "f1"), _show_ep("財經M平方", "m1"), _show_ep("敏迪選讀", "d1"),
           _show_ep("Semi Doped", "s1"), _show_ep("All-In Podcast", "p1"), _show_ep("科技報橘", "t1")]
    state = {"semidoped": {"name": "Semi Doped", "episodes": [{"shown_at": "2026-12-10T22:00:00Z"}]},
             "allin": {"name": "All-In Podcast", "episodes": [{"shown_at": "2026-12-09T22:00:00Z"}]}}
    got = [e["guid"] for e in podcast_pick.pick_daily(eps, state)]
    # 有股癌:科技報橘 + 盤勢兩則(股癌、財報狗) + 總經/科技/國際兩則(最久沒出現的先) = 5 則
    assert got == ["g1", "f1", "m1", "d1", "t1"]
    no_gooaye = [e for e in eps if e["show"] != "股癌"]
    got = [e["guid"] for e in podcast_pick.pick_daily(no_gooaye, state)]
    assert got == ["f1", "m1", "d1", "t1"]   # 沒股癌:盤勢一則(財報狗) → 共 4 則
    only_haojiao = [e for e in no_gooaye if e["show"] != "財報狗"]
    assert "h1" in [e["guid"] for e in podcast_pick.pick_daily(only_haojiao, state)]   # 再沒有 → 其他盤勢
    # 股癌唯一候選是科技報橘的聯名重複 → 股癌沒入選,只有 4 則、盤勢一則(外審 PR #78 第 4 輪)
    def twin_dedup(lst):
        return [e for e in lst if not (e["guid"] == "g1" and any(o["guid"] == "t1" for o in lst))]
    got = [e["guid"] for e in podcast_pick.pick_daily(eps, state, dedup=twin_dedup)]
    assert got == ["f1", "m1", "d1", "t1"]
    # 總經/科技/國際不夠時,盤勢節目補位,而且同一節目只取一則
    got = [e["guid"] for e in podcast_pick.pick_daily(eps[:4] + eps[-1:], {})]
    assert got == ["g1", "h1", "f1", "t1"]


def test_techorange_and_mindi_are_subscribed():
    by_key = {p["key"]: p for p in pd.PODCASTS}
    assert by_key["techorange"]["name"] == "科技報橘" and by_key["techorange"]["priority"] == 1
    inc = by_key["mindiworld"]["title_include"]
    assert re.search(inc, "敏迪選讀 12/7 外媒如何看台灣選舉") and not re.search(inc, "敏迪專訪｜歡迎進入AI焦慮世代")
    assert mr._PODCAST_DISPLAY_RANK["科技報橘"] == 0


def _comp(left, right, name=""):
    players = [{"linescores": [{"value": v} for v in side]} for side in (left, right)]
    return {"status": {"type": {"completed": True, "name": name}}, "competitors": players}


def test_next_gen_four_game_sets_are_complete():
    assert sports_quality.tennis_note(_comp([4, 4, 4], [0, 1, 2]), "Next Gen ATP Finals") == ""
    assert sports_quality.tennis_note(_comp([2, 4, 4, 4], [4, 2, 2, 3]), "Next Gen ATP Finals") == ""
    assert "待確認" in sports_quality.tennis_note(_comp([4, 4, 2], [1, 2, 1]), "Next Gen ATP Finals")
    assert "待確認" in sports_quality.tennis_note(_comp([4, 4, 4], [0, 1, 2]), "Australian Open")
    assert sports_quality.tennis_note(_comp([6, 7], [4, 6]), "Australian Open") == ""


def test_tennis_caller_passes_event_name():
    src = Path(mr.__file__).read_text(encoding="utf-8")
    assert re.search(r'"finish_note": tennis_note\(comp, name\)', src)
