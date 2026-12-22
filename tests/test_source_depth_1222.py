"""2026-12-22 使用者定案:先讀到內文再寫重點;只有標題的不當三大重點;新聞數字附官方對照。"""
import json

import pytest

import fetch_plan as fp
import gnews_resolve as gr
import legacy_actor_guard as guard
import legacy_evidence
import morning_report as mr
import official_numbers as on
import source_depth as sd

A = "CBMiVkFVX3lxTE1vTUNTb1BBaVJZNXVGR" + "a" * 10
B = "CBMiVkFVX3lxTE1vTUNTb1BBaVJZNXVGR" + "b" * 10
LINK = "https://news.google.com/rss/articles/{}?oc=5"
URL = "https://www.ctee.com.tw/news/20261221701601-430501"


class _R:
    def __init__(self, text, status=200, encoding="utf-8"):
        self.text, self.status_code, self.encoding, self.apparent_encoding = text, status, encoding, "utf-8"


def _item(article=A, **kw):
    return {"title": "台積電挑戰長期毛利率 56% - 工商時報", "link": LINK.format(article), **kw}


def _page(*_, **__):
    return _R('<div data-n-a-ts="1797899745" data-n-a-sg="AbC_-1"></div>')


def _answer(*pairs):
    rows = [["wrb.fr", "Fbv4je", json.dumps(["garturlres", url, 1]), None, None, None, str(i)] for i, url in pairs]
    return _R(")]}'\n\n" + json.dumps(rows) + "\n25\n[[\"di\",12]]")


def _resolve(items, get=_page, post=None, left=1e9, **kw):
    return gr.resolve(items, lambda: left, 600, get, post or (lambda *a, **k: _answer((0, URL))), **kw)


# ---------- 還原連結 ----------

def test_a_google_link_becomes_the_original_article():
    item = _item()
    assert _resolve([item]) == 1
    assert item["resolved_url"] == URL
    assert item["link"] == LINK.format(A)          # 編號與去重靠 link,不得改
    assert mr._fulltext_target_link(item) == URL
    assert fp._fetchable(item)


def test_answers_are_matched_by_number_not_by_order():
    a, b = _item(A), _item(B)
    _resolve([a, b], post=lambda *x, **k: _answer((1, "https://b.tw/1"), (0, "https://a.tw/1")))
    assert (a["resolved_url"], b["resolved_url"]) == ("https://a.tw/1", "https://b.tw/1")


def test_a_missing_answer_does_not_shift_the_others():
    a, b = _item(A), _item(B)
    _resolve([a, b], post=lambda *x, **k: _answer((1, "https://b.tw/1")))
    assert "resolved_url" not in a and b["resolved_url"] == "https://b.tw/1"


@pytest.mark.parametrize("bad", [["garturlres", None, 1], ["garturlres", 2], ["er", 1], [], {"a": 1}])
def test_one_broken_answer_does_not_drop_the_batch(bad):
    rows = [["wrb.fr", "Fbv4je", json.dumps(bad), None, None, None, "0"],
            ["wrb.fr", "Fbv4je", json.dumps(["garturlres", URL, 1]), None, None, None, "1"]]
    assert gr.parse_batch(json.dumps(rows)) == {1: URL}


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://news.google.com/x", "http://localhost/x", "ftp://a.tw/x"])
def test_unusable_targets_are_ignored(url):
    item = _item()
    assert _resolve([item], post=lambda *x, **k: _answer((0, url))) == 0
    assert "resolved_url" not in item


def test_repeated_refusals_stop_the_step():
    calls = []

    def _refused(*a, **k):
        calls.append(1)
        return _R("", 429)
    assert _resolve([_item(A) for _ in range(60)], get=_refused) == 0
    assert len(calls) <= gr.MAX_FAILURES + gr.WORKERS


def test_no_time_left_makes_no_requests():
    def _boom(*a, **k):
        raise AssertionError("時間不夠還在送請求")
    assert _resolve([_item()], get=_boom, post=_boom, left=100) == 0


def test_the_step_has_its_own_deadline():
    now = [0.0]

    def _slow(*a, **k):
        now[0] += 30
        return _page()
    items = [_item(A) for _ in range(40)]
    calls = []
    _resolve(items, get=lambda *a, **k: calls.append(1) or _slow(), clock=lambda: now[0])
    assert len(calls) < 10


def test_running_out_of_time_keeps_what_was_already_resolved():
    """簽章與換網址分批交錯:時間用完時前面幾批要有結果,不是全部白做。"""
    now = [0.0]

    def _slow(*a, **k):
        now[0] += 5
        return _page()
    items = [_item(A) for _ in range(60)]
    done = _resolve(items, get=_slow, clock=lambda: now[0],
                    post=lambda *a, **k: _answer(*[(i, URL) for i in range(gr.BATCH)]))
    assert 0 < done < 60 and done == sum(bool(n.get("resolved_url")) for n in items)


def test_only_unread_google_links_are_resolved():
    assert not gr.pending(_item(fulltext="有了"))
    assert not gr.pending(_item(resolved_url=URL))
    assert not gr.pending({"link": "https://news.cnyes.com/1"})
    assert gr.pending(_item())


def test_a_resolver_crash_never_stops_the_report(monkeypatch):
    monkeypatch.setattr(gr, "resolve", lambda *a, **k: 1 / 0)
    items = [_item()]
    assert guard.resolve(items, lambda: 1e9, 0) is items


# ---------- 抓到的是不是同一篇 ----------

def _html(title):
    return f"<html><head><title>{title}</title></head><body>x</body></html>"


def test_the_page_must_be_the_same_article():
    title = "台積電挑戰長期毛利率 56% - 工商時報"
    assert gr.same_article(title, _html("台積電挑戰長期毛利率56%｜工商時報"))
    assert not gr.same_article(title, _html("OPPO 新機發表會登場｜聯合新聞網"))
    assert not gr.same_article(title, _html("工商時報 - 首頁"))
    assert not gr.same_article(title, "")


def test_og_title_is_enough_when_the_title_tag_is_generic():
    page = '<title>新聞</title><meta content="It\'s 台積電挑戰長期毛利率56%" property="og:title">'
    assert gr.same_article("台積電挑戰長期毛利率 56% - 工商時報", page)


def test_a_different_article_is_never_stored_as_fulltext(monkeypatch):
    item = _item(resolved_url=URL)
    monkeypatch.setattr(mr, "_http_get", lambda *a, **k: _R(_html("首頁頭條") + "無關內文。" * 80))
    assert mr._fetch_one_fulltext(item, 8, 2000) is False
    assert "fulltext" not in item


def test_direct_links_keep_the_old_behaviour():
    response = _R(_html("完全不同的標題"))
    assert gr.page_html({"title": "甲乙丙丁戊己", "link": "https://a.tw/1"}, response) == response.text


# ---------- 抓取計畫 ----------

def test_the_plan_resolves_first_then_spends_the_budget_on_what_became_fetchable():
    news = [_item(A, importance="critical", source="甲", published="1"),
            {"title": "油價大跌", "link": "https://news.cnyes.com/2", "importance": "high", "source": "乙", "published": "2"}]
    asked = []

    def _ok(items):
        asked.extend(items)
        for n in items:
            if gr.pending(n):
                n["resolved_url"] = URL
    targets = fp.plan_for_run(news, resolve=_ok)
    assert news[0] in asked
    assert targets[0] == news[0]["source_item_id"] and len(targets) == 2


def test_an_unresolved_link_does_not_take_a_slot():
    news = [_item(A, importance="critical", source="甲", published="1")]
    assert fp.plan_for_run(news, resolve=lambda items: None) == []


def test_late_candidate_news_is_resolved_only_when_it_can_be_fetched(monkeypatch):
    seen = []
    monkeypatch.setattr(guard, "resolve", lambda items, left, floor, limit: seen.extend(items) or items)
    old = [_item(importance="high", source_item_id=f"n{i}") for i in range(30)]
    late = [_item(importance="high"), _item(importance="normal")]
    assert guard.resolve_late(old + late, lambda: 1e9, 0) == late      # 前面的舊新聞不占名額
    assert seen == [late[0]]


def test_the_backfill_reaches_late_news_behind_many_old_ones(monkeypatch):
    """外審 PR #95:從頭掃的話,8 個名額會被前面同事件的舊新聞吃光。"""
    monkeypatch.setattr(guard, "resolve", lambda items, *a: items)
    fetched = []
    monkeypatch.setattr(mr, "_fetch_one_fulltext", lambda n, *a: fetched.append(n["title"]) or True)
    old = [_item(title=f"舊 {i}", importance="high", source_item_id=f"n{i}") for i in range(12)]
    mr.fetch_news_fulltext(guard.resolve_late(old + [_item(title="晚到", importance="high")], lambda: 1e9, 0),
                           max_critical=3, max_high=8)
    assert fetched == ["晚到"]
    import inspect
    assert "            fetch_news_fulltext(_legacy_actor_guard.resolve_late(" in inspect.getsource(mr)   # 不可覆蓋 news


# ---------- 僅標題 ----------

def test_title_only_is_flagged_next_to_the_number():
    guard.fresh_ids([])
    assert guard.tag(_item(summary="台積電挑戰長期毛利率 56% 工商時報")) == f"[N1] {sd.BADGE}"
    assert guard.tag(_item(B, fulltext="內文")) == "[N2] "
    assert guard.tag({"title": "公告", "code": "2330"}) == "[N3] "      # 觀測站公告本來就只有主旨


def test_a_real_summary_is_not_title_only():
    assert not sd.title_only(_item(summary="台積電董事長在論壇表示,長期毛利率目標為百分之五十六以上,期間涵蓋 2024 至 2029 年。"))


def _top(text, items):
    guard.fresh_ids([])
    for n in items:
        guard.tag(n)
    manifest = {}
    return sd.label_top(text, legacy_evidence._REGISTRY.get, legacy_evidence._blocks, manifest), manifest


def test_a_top_item_backed_only_by_titles_says_so():
    text = "## 七、昨夜三大重點\n- 甲事件 [工商][N1]。\n- 乙事件 [中央社][N2]。\n\n## 八、科技板塊脈動\n- 丙 [工商][N1]。\n"
    out, manifest = _top(text, [_item(), _item(B, fulltext="內文")])
    assert out == text.replace("[N1]。\n- 乙", f"[N1]。{sd.NOTE}\n- 乙")
    assert manifest["llm"]["top_title_only"] == 1


def test_the_badge_never_reaches_the_letter():
    text = "## 八、科技板塊脈動\n- 甲 [N1]" + sd.BADGE + "。\n"
    assert sd.BADGE not in _top(text, [_item()])[0]


def test_a_broken_label_step_returns_the_text():
    assert sd.label_top("## 七、昨夜三大重點\n- 甲 [N1]。", lambda _: 1 / 0, legacy_evidence._blocks) == (
        "## 七、昨夜三大重點\n- 甲 [N1]。")


def test_geopolitical_must_write_rule_wins_over_the_title_only_rule():
    assert "R11" in sd.RULES


def test_a_sensitive_body_is_not_added_to_the_prompt():
    sd.reset()
    item = _item(fulltext="習近平發表談話")
    assert sd.excerpt(item, str) == sd.BADGE       # 模型沒看到內文,就要當成只有標題
    assert sd.title_only(item)
    sd.shown(item)                                  # 重大新聞整段給過 → 不是只有標題
    assert not sd.title_only(item)


def _prompt(news):
    import pathlib
    fixture = json.loads((pathlib.Path(__file__).parent / "fixtures" / "legacy_prompt_input.json").read_text(encoding="utf-8"))
    return mr._build_prompt(fixture["quotes"], fixture["fair"], fixture["predictions"], news, fixture["tw0050"])


def test_a_general_news_body_reaches_the_prompt():
    """外審 PR #95:一般新聞抓到內文卻沒給模型,「僅標題」標示也跟著消失。"""
    prompt = _prompt([_item(source="Google-財經", importance="normal", summary="", fulltext="獨家內文甲乙丙")])
    assert prompt.count("獨家內文甲乙丙") == 1


def test_company_lines_cut_off_by_the_limit_do_not_use_up_the_excerpt():
    news = [_item(f"{A}{i:03d}", title=f"公司新聞第 {i} 則不同內容 {i * 7919}", source="類股-航運", importance="normal", summary="摘要",
                  company_label=f"{3000 + i}", fulltext=f"內文編號{i:03d}號") for i in range(60)]
    prompt = _prompt(news)
    listed = [i for i in range(60) if f"公司新聞第 {i} 則" in prompt]
    assert len(listed) >= 42
    assert all(prompt.count(f"內文編號{i:03d}號") == 1 for i in listed)


def test_the_manifest_records_how_many_links_were_resolved():
    class _Rec:
        def record_fulltext_plan(self, plan):
            self.plan = plan
    rec, news = _Rec(), [_item(A, source="甲", published="1"), _item(B, title="油價大跌", source="乙", published="2")]
    fp.plan_for_run(news, rec, resolve=lambda items: items[0].update(resolved_url=URL))
    assert (rec.plan["links_asked"], rec.plan["links_resolved"]) == (2, 1)
    import run_manifest
    recorder = run_manifest.ManifestRecorder({})
    recorder.record_fulltext_plan(rec.plan)
    assert recorder.data["news"]["fulltext_plan"]["links_resolved"] == 1


def test_one_source_with_a_body_is_enough():
    text = "## 七、昨夜三大重點\n- 甲事件 [工商][N1][中央社][N2]。\n"
    assert _top(text, [_item(), _item(B, fulltext="內文")])[0] == text


# ---------- 內文進提示詞 ----------

def test_the_excerpt_is_given_once_and_cleaned():
    sd.reset()
    item = _item(fulltext="第一段\n第二段 " + "字" * 900)
    first = sd.excerpt(item, lambda t: t.replace("第二段", "乾淨"))
    assert first.startswith("\n  [內文摘錄]：第一段 乾淨") and len(first) < sd.EXCERPT + 20
    assert sd.excerpt(item, str) == ""
    guard.fresh_ids([])
    assert sd.excerpt(item, str) != ""


def test_an_item_shown_in_full_is_not_repeated():
    sd.reset()
    item = _item(fulltext="內文")
    assert sd.shown(item) and sd.excerpt(item, str) == ""


# ---------- 官方毛利率對照 ----------

@pytest.fixture
def margins():
    on.reset()
    on._DATA["2330"] = on._margin({"年度": "115", "季別": "3", "公司名稱": "台積電", "毛利率(%)(營業毛利)/(營業收入)": "66.79"})
    yield
    on.reset()


def test_the_real_case_gets_the_official_number_beside_it(margins):
    block = "- **台積電（2330，晶圓代工）**：長期營業毛利率挑戰 56% 以上，獲利展望偏多 [N1]。"
    assert on.correction(block) == "（對照：台積電官方 2026 年前 3 季累計毛利率 66.79%）"


@pytest.mark.parametrize("block", [
    "- **台積電（2330，晶圓代工）**：累計毛利率 66.8%，高於長期目標毛利率 56%。",     # 已經寫出官方數字
    "- **美光（MU，記憶體）**：毛利率 70%，對台積電（2330，晶圓代工）有利。",           # 主體是別家
    "- **台積電（2330，晶圓代工）**：營收年增 30%。",
    "- **台積電（2330，晶圓代工）**：第三季毛利率 59.5%。",                          # 單季實績,不和累計比
    "- **台積電（2330，晶圓代工）**：重申長期毛利率目標 56% 以上。官方累計毛利率已達 66.79%。",
    "- **台積電（2330，晶圓代工）**：第三季毛利率 59.5%，優於預期。",
    "- **台積電（2330，晶圓代工）**：第三季毛利率 59.5% 優於市場預期。",
    "- **台積電（2330，晶圓代工）**：第三季毛利率 59.5%，第四季營收展望正向。",
    "- **台積電（2330，晶圓代工）**：長期毛利率展望佳\n預期市占率達 30%。",
    "- **台積電（2330，晶圓代工）**：預期毛利率年增 3%。",                            # 增減幅度
])
def test_no_note_when_it_is_not_needed(margins, block):
    assert on.margin_note(block) == ""


def test_the_tpex_row_uses_its_own_column_names():
    row = {"Year": "115", "季別": "1", "SecuritiesCompanyCode": "6488", "CompanyName": "環球晶", "毛利率": "20.48"}
    assert on._margin(row) == {"gm": 20.48, "name": "環球晶", "gm_period": "2026 年第 1 季"}


def test_the_prompt_gets_margins_only_for_companies_in_the_margin_news(margins):
    news = [{"company_label": "2330", "title": "台積電毛利率展望"}, {"company_label": "2454", "title": "聯發科毛利率"}]
    assert on.margin_line(news) == "- 官方毛利率(對照用):台積電官方 2026 年前 3 季累計毛利率 66.79%。\n"
    assert on.margin_line([{"company_label": "2330", "title": "台積電擴廠"}]) == ""
