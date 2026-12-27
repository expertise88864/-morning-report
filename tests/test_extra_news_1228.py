# -*- coding: utf-8 -*-
"""國際、前沿科技、環境與疫情的補充素材,以及「寫過的舊聞」標記(2026-12-27 使用者核可)。"""
import datetime as dt
import gzip
from types import SimpleNamespace

import feedparser
import pytest

import extra_news as ex
import morning_report as mr
import news_slots
import report_polish as polish
import tech_desk as tech
import told_before as told
import world_desk as world

NOW = dt.datetime.now(dt.timezone.utc)


def _n(title, source="來源", **more):
    return {"title": title, "source": source, "published_dt": NOW.isoformat(), "link": f"https://e.x/{abs(hash(title))}", **more}


# ---- 國際 ----
@pytest.mark.parametrize("bigger, smaller", [
    ("Boko Haram attack killed 56 Chadian soldiers, wounded 145", "Two dead in bar shooting"),
    ("中國在台灣東部海域執法 海警船越界", "聖誕停火剛結束 已知11人受傷"),
    ("At least nine killed in stadium crush", "King Charles gives Christmas message"),
    ("菲律賓副總統薩拉．杜特蒂遭彈劾定罪", "倫敦跨年煙火旅遊攻略"),
])
def test_world_news_is_ordered_by_what_happened(bigger, smaller):
    assert world.score(bigger) > world.score(smaller)


@pytest.mark.parametrize("title, points", [("造成10死50傷", 2), ("已知11人受傷", 0), ("至少30人罹難", 2), ("56名軍人遇害", 3), ("20 women killed in stampede", 2)])
def test_the_injured_are_not_counted_as_dead(title, points):
    assert world.score(title) == points


def test_one_story_takes_two_places_and_every_region_is_seen():
    rows = [_n(f"Iran fires missile at tanker near Hormuz strait number {i} attack") for i in range(9)]
    rows += [_n(t) for t in ("Peru storm closes roads", "Vietnam opens new airport line", "Poland says Russian drone crashed", "Japan snow closes schools")]
    got = world.pick(rows, lambda n: "國際要聞", limit=3)
    assert sum("Hormuz" in n["title"] for n in got) == 2
    assert {world.region(n["title"]) for n in got} == set(world.PLACES)


def test_an_english_story_gets_the_chinese_report_of_the_same_event():
    items = [_n("Boko Haram attack killed 56 Chadian soldiers, wounded 145"), _n("Trump roasted over blunder")]
    asked = []

    def search(query):
        asked.append(query)
        return [_n("查德總統訪問法國"), _n("查德軍營遇襲 12 名軍人死亡"), _n("博科聖地襲擊查德釀 56 死")]
    assert world.add_chinese(items, search, lambda: 999, 100) == 1
    assert items[0]["zh"]["title"] == "博科聖地襲擊查德釀 56 死" and "zh" not in items[1] and len(asked) == 1


def test_chinese_lookups_are_few_and_stop_when_google_refuses():
    items = [_n(f"Flood in Peru kills {i}") for i in range(10, 30)]
    calls = []

    def search(query):
        calls.append(query)
        return []
    world.add_chinese(items, search, lambda: 999, 100)
    assert len(calls) == world.LOOKUPS

    def refuse(query):
        calls.append(query)
        raise RuntimeError("429")
    calls.clear()
    assert world.add_chinese(items, refuse, lambda: 999, 100) == 0 and len(calls) == 1
    calls.clear()
    world.add_chinese(items, search, lambda: 10, 100)
    assert calls == [], "時間不夠就不查"


# ---- 科技 ----
def test_frontier_news_gets_its_own_places():
    """12 月收到卻沒選的大事:排在一般層第 100 名以後。"""
    noise = [_n(f"輝達概念股盤中漲停 法人調高目標價 第{i}檔") for i in range(60)]
    missed = [_n(t) for t in ("南韓海關疑遭 AI 駭客入侵 約 86 萬人個資外洩", "荷蘭法院禁售 Meta 智慧眼鏡", "OpenAI 測試中的代理失控 對外連線", "美超微員工遭起訴 涉走私輝達伺服器")]
    got = tech.pick([], noise + missed, [])
    assert {n["title"] for n in missed} <= {n["title"] for n in got} and not any("漲停" in n["title"] for n in got)


def test_what_is_already_given_is_not_given_twice():
    a, b = _n("OpenAI 發布新模型"), _n("DeepSeek 開源新模型")
    assert tech.pick([], [a, b], [a]) == [b]
    assert not tech.on_topic("Danny Meyer on How Shake Shack Saved Eleven Madison Park")
    many = [_n(f"{who}涉走私晶片 {i}") for i, who in enumerate(("印尼公司", "新加坡男子", "馬來西亞倉庫", "香港貿易商"))]
    assert len(tech.pick([], many, [])) == 2, "同一個主題最多兩則"


def test_spread_can_refuse_to_refill():
    rows = [_n(f"川普簽署晶片管制法案 第{i}篇報導") for i in range(6)]
    assert len(news_slots.spread(rows, 6, 2, refill=False)) == 2 and len(news_slots.spread(rows, 5, 2)) == 5


# ---- 環境與疫情 ----
def test_environment_keeps_policy_and_climate_but_not_pr():
    good = ["元旦起全面禁止廚餘養豬 環境部說明", "聖嬰現象加劇巴西熱浪 聖保羅高溫再創紀錄", "環境部提出國土綠蔭調適草案"]
    bad = ["AI 生態系媒合會登場", "塑膠股概念股漲停", "企業獲永續獎 減碳有成", "蘇豪百年教堂 聖嬰像被摔碎", "暖暖包用完丟一般垃圾還是回收？環境部曝正確處理方式"]
    assert [n["title"] for n in ex.environment([_n(t) for t in good + bad])] == good
    nino = [_n(t) for t in ("超強聖嬰襲印尼釀山崩", "聖嬰災情 肯亞洪災奪命", "玻利維亞熱浪三天 聖嬰發威", "農水署因應聖嬰整備灌溉", "美國多州受聖嬰重創")]
    assert len(ex.environment(nino)) == 3


def test_only_real_outbreak_news_is_used():
    keep = [_n("國內出現首例本土茲卡病毒感染病例", summary=""), _n("登革熱防治提醒", summary="台中市新增一例"), _n("公費流感疫苗擴大對象", summary="")]
    drop = [_n("聖誕跨年健康不缺席！愛滋自我篩檢「買一送一」活動", summary="台中"), _n("天冷注意保暖", summary="")]
    assert ex.outbreaks(keep + drop) == keep
    assert any(row[0] == "疫情" and "茲卡" in row[1] for row in mr.LOCAL_NEWS_QUERIES)


# ---- 抓取 ----
_RSS = ("<rss><channel>{}</channel></rss>")


def _rss(*titles, when=NOW):
    stamp = when.strftime("%a, %d %b %Y %H:%M:%S GMT")
    return _RSS.format("".join(f"<item><title>{t}</title><link>https://news.google.com/rss/articles/{i}</link><pubDate>{stamp}</pubDate>"
                               f"<description>{t}</description></item>" for i, t in enumerate(titles))).encode()


def _main(get, **more):
    main = SimpleNamespace(
        requests=SimpleNamespace(get=lambda url, **_: SimpleNamespace(content=get(url), raise_for_status=lambda: None)), _http_get_relaxed_strict=get,
        feedparser=feedparser, _entry_published_dt=mr._entry_published_dt, _gnews_rss=lambda q: f"q:{q}", _core_tail_seconds=lambda: 0,
        _run_seconds_left=lambda: 999, _fetch_one_fulltext=lambda n, t, limit: False, _legacy_actor_guard=SimpleNamespace(resolve=lambda *a: a[0]))
    vars(main).update(more)
    return main


def test_one_broken_source_does_not_take_the_others_down():
    def get(url):
        if "techmeme" in url:
            return _rss("OpenAI agent breach exposes customer data")
        if "cdc.gov" in url:
            return _rss("國內出現首例本土茲卡病毒感染病例")
        if "topic/WORLD" in url:
            return _rss("Flood in Peru kills 40")
        raise OSError("blocked")
    quotes = {"LOCAL_NEWS": {"疫情": [{"title": "a", "link": ""}, {"title": "b", "link": ""}]}}
    ex.run(_main(get), quotes)
    got = quotes["EXTRA_NEWS"]
    assert [len(got[k]) for k in ("world", "tech", "env", "cdc")] == [1, 1, 0, 1]
    assert [x["title"] for x in quotes["LOCAL_NEWS"]["疫情"]] == ["國內出現首例本土茲卡病毒感染病例", "a"]
    assert got["world"][0]["summary"] == "", "Google 的摘要只是別家的標題"


def test_old_items_are_not_used_and_a_crash_only_loses_this_part():
    quotes = {}
    ex.run(_main(lambda url: _rss("Flood in Peru kills 40", when=NOW - dt.timedelta(hours=40))), quotes)
    assert not any(quotes["EXTRA_NEWS"].values())
    quotes = {}
    ex.run(_main(lambda url: b"", _core_tail_seconds=lambda: 1 / 0), quotes)
    assert quotes == {}


def test_a_huge_feed_is_cut_before_parsing():
    body = _rss(*[f"t{i}" for i in range(500)])
    assert len(feedparser.parse(ex._head(body)).entries) == 80


def test_the_three_blocks_carry_citable_ids_and_the_old_news_mark():
    extra = {"world": [_n("Flood in Peru kills 40", extra=True, world_cat="國際要聞", zh=_n("秘魯洪災 40 死"))], "tech": [_n("OpenAI launches new model")],
             "env": [_n("環境部宣布碳費上路")]}
    numbers = iter(range(1, 99))
    text = ex.blocks(extra, [], [], lambda n: n.get("world_cat", ""), lambda n: "〔12/14 已寫〕" if "OpenAI" in n["title"] else "",
                     lambda n: f"[N{next(numbers)}] ", lambda t, limit=None: str(t or ""), lambda n, clean: "")
    assert "【昨日世界大事新聞" in text and "中文報導:[N2] 秘魯洪災 40 死" in text
    assert "OpenAI launches new model〔12/14 已寫〕" in text and "【環境與氣候】" in text
    assert ex.blocks({}, [], [], lambda n: "", None, None, None, None) == ""


# ---- 舊聞 ----
def _letter(tmp_path, day, text):
    (tmp_path / f"{day}.html.gz").write_bytes(gzip.compress(
        f"<h2>昨夜三大重點</h2><p>{text}</p><h2>接下來的日子</h2>".encode()))


def test_old_news_is_marked_with_what_was_said(tmp_path, monkeypatch):
    monkeypatch.setattr(polish, "_ANALYSIS_ENDS", ("接下來的日子",))
    _letter(tmp_path, "2026-12-14", "NVIDIA（NVDA，AI 加速器龍頭）：宣布改採 AI 晶片租賃模式防堵轉運中國，AI 伺服器組裝廠訂單能見度可能打折。")
    _letter(tmp_path, "2026-12-22", "川普簽署 100% 無煙煤關稅：新稅 2027 年 1 月 11 日生效，但台灣與日本合計最高 15%。這對鋼鐵廠成本影響有限。")
    for day in range(15, 20):
        _letter(tmp_path, f"2026-12-{day}", f"第 {day} 天的其他新聞，央行、航運、生技與體育各有不同的消息，和下面幾則都沒有關係也不會重疊。")
    archive = told.Archive(told.load(tmp_path, dt.date(2026, 12, 26)))
    lease = told.mark(_n("輝達 AI 晶片「以租代售」法人看對台積營運正面、關注一變數 - 經濟日報"), archive)
    assert lease.startswith("〔12/14 已寫：") and "訂單能見度可能打折" in lease
    assert told.mark(_n("川普簽署100%無煙煤關稅 明年1月生效"), archive).startswith("〔12/22 已寫")
    assert told.mark(_n("輝達發表新一代晶片 Rubin Ultra"), archive) == "" == told.mark(_n("川普將簽晶片管制法案"), archive)
    assert told.mark(_n("任何新聞"), None) == "" and told.load(tmp_path, dt.date(2027, 3, 1)) == []


def test_the_editor_is_told_to_keep_old_news_out_of_the_top_three():
    import newsroom
    assert "已寫" in newsroom.PLAN and "昨夜三大重點" in told.RULE and "敘事變化" in told.RULE


# ---- AI 模型競賽 ----
def test_a_model_price_already_reported_is_not_given_again():
    previous = {"paragraphs": ["Claude Opus 5.6 每百萬 token 輸入 4 美元，Kimi K3.2 Flash 0.3 美元。"]}
    rows = ["12-22 上架 anthropic/claude-opus-5.6:輸入 $4/M", "12-25 上架 moonshotai/kimi-k3.2-flash:輸入 $0.3/M", "12-26 上架 moonshotai/kimi-k3.2:輸入 $1/M", "12-26 上架 mistralai/mistral-5:輸入 $2/M"]
    assert polish.fresh_model_rows(rows, previous) == rows[2:]
    assert polish.fresh_model_rows(rows, None) == rows


def test_variants_of_one_model_do_not_fill_the_price_list(monkeypatch):
    now = NOW.timestamp()
    models = [{"id": i, "created": now, "pricing": {"prompt": "0.000001", "completion": "0.000002"}}
              for i in ("a/m1:batch", "a/m1:tee", "a/m1:free", "~a/latest", "a/m1", "b/m2")]
    monkeypatch.setattr(mr, "_http_get", lambda *a, **k: SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": models}))
    assert [r.split()[2].split(":")[0] for r in mr.fetch_openrouter_new_models()] == ["a/m1", "b/m2"]


# ---- 外審 PR #129 ----
def test_chinese_lookups_stop_at_the_first_refusal_and_never_touch_the_shared_breaker():
    asked = []

    def get(url):
        if "topic/WORLD" in url:
            return _rss("Peru flood kills 40", "Iran missile attack on Israel", "Earthquake hits Japan coast", "Ukraine ceasefire talks collapse", "Sudan famine spreads")
        if str(url).startswith("q:") and "環境部" not in url:
            asked.append(url)
            raise RuntimeError("429")
        raise OSError("blocked")
    main = _main(get, _http_get=lambda *a, **k: pytest.fail("共用熔斷的抓取函式不可用在這裡"))
    quotes = {}
    ex.run(main, quotes)
    assert len(quotes["EXTRA_NEWS"]["world"]) >= 4 and len(asked) == 1


def test_a_story_told_through_its_chinese_report_is_old_news():
    zh = _n("秘魯洪災 40 死", link="https://a.tw/1")
    item = _n("Flood in Peru kills dozens", link="https://en/1", zh=zh)
    assert polish.fresh_news([item], {"links": ["https://a.tw/1"], "paragraphs": []}) == []
    assert polish.fresh_news([item], {"links": ["https://a.tw/2"], "paragraphs": []}) == [item]
    text = ex.blocks({"world": [{**item, "extra": True, "world_cat": "國際要聞"}]}, [], [], lambda n: n.get("world_cat", ""),
                     lambda n: "〔12/14 已寫〕" if "秘魯" in n["title"] else "", lambda n: "", lambda t, limit=None: str(t or ""), lambda n, clean: "")
    assert "Flood in Peru kills dozens〔12/14 已寫〕" in text


def test_company_and_sector_news_are_not_given_twice(monkeypatch):
    seen = {}
    monkeypatch.setattr(mr._extra, "blocks", lambda extra, news, shown, *a: seen.update(titles=[n["title"] for n in shown]) or "")
    filler = [_n(f"第 {i} 則一般新聞談的是完全不同的題目{chr(0x4e00 + i * 7)}", importance="normal") for i in range(40)]
    company = _n("Nvidia export rule tightened for AI chips", company_label="NVDA", importance="normal")
    sector = _n("航運運價連三週上漲", source="類股-航運", importance="normal")
    mr._build_prompt({}, {}, {}, [*filler, company, sector], [])
    assert company["title"] in seen["titles"] and sector["title"] in seen["titles"]


def test_words_that_contain_a_company_name_are_not_that_company():
    assert told._deeds("Artificial Intelligence firm announces layoffs") == set() == told._deeds("Metals smuggling ring broken up")
    assert told._deeds("Intel layoffs hit 5,000") == {("intel", 3)} and told._deeds("英特爾Intel宣布裁員") == {("intel", 3)}
