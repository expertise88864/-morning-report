"""醫學文獻:列過的不再列、整週排序、綜合期刊、歐洲藥品安全通知(2026-12-31 使用者同意)。"""
import datetime as dt
import gzip
import html

import derm_papers as d
import mail_design
import morning_report as mr
import pytest

NOW = dt.datetime(2026, 8, 12, 6, 0, tzinfo=mr.TPE)
LITFULO = {"category": "Human", "name_of_medicine": "Litfulo", "active_substances": "ritlecitinib tosilate", "atc_code_human": "L04AF08",
           "dhpc_type": "Adverse event;Restriction of indication", "therapeutic_area_mesh": "Alopecia Areata",
           "first_published_date": "10/08/2026", "dhpc_url": "https://www.ema.europa.eu/en/medicines/dhpc/litfulo"}


class Answer:
    def __init__(self, said):
        self.said = said

    def json(self):
        return self.said


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(d.time, "sleep", lambda *_: None)
    d.FAILED.clear()
    d.NOTICES.clear()
    yield
    d.FAILED.clear()
    d.NOTICES.clear()


def pubmed(by_term, records, broken=()):
    """假的 PubMed:`by_term` 是「查詢字裡有這個字 → 編號」。"""
    def get(url, params=None, timeout=None):
        if "esearch" in url:
            assert params["datetype"] == "edat" and params["reldate"] == "7"
            if any(word in params["term"] for word in broken):
                raise TimeoutError
            ids = next((ids for word, ids in by_term.items() if word in params["term"]), [])
            return Answer({"esearchresult": {"idlist": ids, "count": str(len(ids))}})
        return Answer({"result": {pid: records[pid] for pid in params["id"].split(",")}})
    return get


def sent(folder, day, text):
    (folder / f"{day}.html.gz").write_bytes(gzip.compress(text.encode("utf-8")))


def test_what_was_really_sent_is_not_listed_again(tmp_path):
    get = pubmed({"J Am Acad": ["11", "12", "13"]}, {p: {"title": f"Study {p}"} for p in ("11", "12", "13")})
    pick = lambda: [a["pmid"] for a in d.collect(get, [("JAAD", "J Am Acad Dermatol")], 2, tmp_path, NOW, wider=False)]  # noqa: E731
    assert pick() == ["11", "12"]
    assert pick() == ["11", "12"]       # 沒寄出(試跑、寄失敗)就不算列過
    sent(tmp_path, "2026-08-11", "<a href=https://pubmed.ncbi.nlm.nih.gov/11/ style=x>")
    assert pick() == ["12", "13"]
    sent(tmp_path, "2026-08-10", '<a href="https://pubmed.ncbi.nlm.nih.gov/12/">')
    sent(tmp_path, "2026-08-12", '<a href="https://pubmed.ncbi.nlm.nih.gov/13/">')
    assert pick() == []


def test_a_broken_archive_only_loses_that_day(tmp_path, capsys):
    (tmp_path / "2026-08-11.html.gz").write_bytes(b"not gzip")
    sent(tmp_path, "2026-08-10", "https://pubmed.ncbi.nlm.nih.gov/12/")
    assert d.listed_before(tmp_path, NOW) == {"12"}
    assert "2026-08-11" in capsys.readouterr().err
    whole = gzip.compress(b"https://pubmed.ncbi.nlm.nih.gov/13/" * 20)
    (tmp_path / "2026-08-11.html.gz").write_bytes(whole[:10] + b"\xff" * 20 + whole[30:])      # 檔頭對、內容壞(zlib.error)
    assert d.listed_before(tmp_path, NOW) == {"12"}


@pytest.mark.parametrize("answer", [
    Answer({"error": "API rate limit exceeded"}), Answer({"esearchresult": {"ERROR": "backend failed"}}),
    Answer({"esearchresult": {"idlist": ["1"]}, "result": {"1": {"error": "cannot get document summary"}}}),
    Answer({"esearchresult": {"idlist": ["1"]}}), type("Busy", (Answer,), {"status_code": 429})({"esearchresult": {"idlist": []}}),
])
def test_an_error_answer_is_a_missing_journal_not_an_empty_week(tmp_path, answer):
    assert d.collect(lambda *a, **k: answer, [("BJD", "Br J Dermatol")], 2, tmp_path, NOW, wider=False) == []
    assert d.FAILED == ["BJD"]
    d.FAILED.clear()
    assert d.collect(pubmed({}, {}), [("BJD", "Br J Dermatol")], 2, tmp_path, NOW, wider=False) == [] and d.FAILED == []


@pytest.mark.parametrize("title", ["Biologics in phase 3 trials: a systematic review", "Placebo-controlled trials: a network meta-analysis",
                                   "Double-blind studies of drug A: systematic review and meta-analysis"])
def test_a_summary_of_trials_is_not_called_a_trial(title):
    assert d._rank({"title": title}) == (2, "統合分析")
    assert d._rank({"title": "Phase 3 trials of drug A", "pubtype": ["Meta-Analysis"]})[1] == "統合分析"
    assert d._rank({"title": "Drug A: a phase 3 trial"}) == (1, "第三期試驗")


def test_the_whole_week_is_ranked_and_reasons_are_said(tmp_path):
    records = {
        "1": {"title": "Dermatology at the crossroads", "pubtype": ["Editorial"]},
        "2": {"title": "An ordinary laboratory study", "pubtype": ["Journal Article"]},
        "3": {"title": "A nationwide cohort of psoriasis"},
        "4": {"title": "Biologics for eczema: a systematic review and meta-analysis of randomized trials"},
        "5": {"title": "Drug A versus placebo: a randomised, double-blind, phase 3 trial"},
        "6": {"title": "Consensus statement on hidradenitis"},
        "7": {"title": "A strange rash", "pubtype": ["Case Reports"]},
        "8": {"title": "Retracted: Drug B", "pubtype": ["Randomized Controlled Trial", "Retracted Publication"]},
        "9": {"title": "Re: Drug A versus placebo: a randomised trial"}}
    got = d.collect(pubmed({"Br J": list(records)}, records), [("BJD", "Br J Dermatol")], 9, tmp_path, NOW, wider=False)
    assert [a["pmid"] for a in got] == ["6", "5", "4", "3", "2", "7", "1"]
    assert [a.get("kind", "") for a in got] == ["指引", "隨機試驗", "統合分析", "", "", "", ""]


def test_big_journals_have_their_own_place_and_nejm_puts_skin_first(tmp_path):
    records = {"1": {"title": "Heart failure", "source": "N Engl J Med"}, "2": {"title": "Skin findings", "source": "N Engl J Med"},
               "3": {"title": "Amlitelimab in atopic dermatitis: a phase 3 trial", "source": "Lancet"}}
    get = pubmed({"dermatitis": ["2", "3"], "N Engl J Med": ["1", "2"]}, records)
    got = d.collect(get, [("NEJM", "N Engl J Med")], 1, tmp_path, NOW)
    assert [(a["journal"], a["pmid"]) for a in got] == [(d.WIDER, "3"), ("NEJM", "2")]
    shown = mr._render_journals_html(got, html)
    assert "第三期試驗｜Amlitelimab" in shown and "（Lancet）" in shown


def test_missing_sources_and_untranslated_titles_are_said(tmp_path):
    get = pubmed({"J Am Acad": ["11"]}, {"11": {"title": "Study"}}, broken=("Br J",))
    got = d.collect(get, [("BJD", "Br J Dermatol"), ("JAAD", "J Am Acad Dermatol")], 2, tmp_path, NOW, wider=False)
    shown = mr._render_journals_html(got, html)
    assert "今天抓不到 BJD，明天會再找。" in shown and "先列英文原題" in shown
    d.FAILED.clear()
    assert "先列英文原題" not in mr._render_journals_html([dict(got[0], zh="研究")], html)
    assert mr._render_journals_html([], html) == ""


@pytest.mark.parametrize(("change", "shown"), [
    ({}, True),
    ({"therapeutic_area_mesh": "", "atc_code_human": "", "active_substances": "finasteride;dutasteride"}, True),
    ({"therapeutic_area_mesh": "", "atc_code_human": "D11AH", "active_substances": "x"}, True),
    ({"therapeutic_area_mesh": "Epilepsy", "active_substances": "cenobamate", "atc_code_human": "N03AX"}, False),
    ({"dhpc_type": "Medicine shortage"}, False),
    ({"category": "Veterinary"}, False),
    ({"first_published_date": "10/06/2026"}, False),
    ({"first_published_date": ""}, False),
    ({"dhpc_url": "https://example.com/en/medicines/dhpc/litfulo"}, False),
])
def test_only_new_skin_drug_safety_notices(tmp_path, change, shown):
    assert bool(d.safety_notices(lambda *a, **k: Answer({"data": [LITFULO | change]}), tmp_path, NOW)) is shown


def test_a_notice_is_shown_once_and_never_blocks_the_mail(tmp_path):
    get = lambda *a, **k: Answer({"data": [LITFULO]})  # noqa: E731
    d.safety_notices(get, tmp_path, NOW)
    said = d.notices_html()
    assert "8/10" in said and "Litfulo" in said and "不良反應、限制適應症" in said and "台灣請以仿單為準" in said
    d.safety_notices(lambda *a, **k: Answer({"data": [LITFULO | {"active_substances": "", "atc_code_human": "D11AH"}]}), tmp_path, NOW)
    assert "Litfulo" in d.notices_html() and "（）" not in d.notices_html()
    sent(tmp_path, "2026-08-11", "<a href=https://www.ema.europa.eu/en/medicines/dhpc/litfulo>Litfulo</a>")
    assert d.safety_notices(get, tmp_path, NOW) == [] and d.notices_html() == ""
    assert d.safety_notices(lambda *a, **k: 1 / 0, tmp_path, NOW) == []


def test_the_phone_layout_keeps_everything(tmp_path):
    d.safety_notices(lambda *a, **k: Answer({"data": [LITFULO]}), tmp_path, NOW)
    weather = mr._render_weather_html([{"name": "彰化市", "t_min": 24, "t_max": 29, "rain_prob": 85, "label": "陣雨"}])
    papers = [{"journal": "JAAD", "pmid": "1", "title": "A", "zh": "痤瘡的試驗", "kind": "隨機試驗"},
              {"journal": d.WIDER, "pmid": "2", "title": "B", "zh": "乾癬的試驗", "source": "Lancet"}]
    out = mail_design.apply(mr.render_weekend_digest_html("2026-08-12", weather + d.notices_html(), "", "",
                                                          mr._render_journals_html(papers, html), ""))
    assert out.index("彰化市") < out.index("Litfulo") < out.index("痤瘡的試驗") < out.index("大型期刊的皮膚科論文") < out.index("（Lancet）")
    assert d.listed_before(tmp_path, NOW) == set()
    sent(tmp_path, "2026-08-12", out)       # 收件人看到的那一份,下次讀得回來
    assert d.listed_before(tmp_path, NOW) == {"1", "2", LITFULO["dhpc_url"]}


@pytest.mark.parametrize(("title", "types", "said"), [
    ("A single-arm, open-label phase 3 trial of drug A", ["Clinical Trial, Phase III"], "第三期試驗"),
    ("Drug A in psoriasis", ["Clinical Trial, Phase III"], "第三期試驗"),
    ("Drug A in psoriasis: a phase III trial", ["Randomized Controlled Trial", "Clinical Trial, Phase III"], "隨機試驗"),
    ("Drug A in psoriasis: a randomised phase 3 trial", [], "隨機試驗"),
    ("Drug A for acne: a double-blind, placebo-controlled study", [], "臨床試驗"),
    ("Drug A for acne: a non-randomized phase 3 trial", [], "第三期試驗"),
])
def test_only_random_assignment_is_called_randomized(title, types, said):
    assert d._rank({"title": title, "pubtype": types}) == (1, said)
    assert d._rank({"title": "Drug A for acne: a non-randomized study"}) == (1, "")      # 排序和以前一樣,只是不標「隨機」
    assert d._rank({"title": "x", "pubtype": 5})[1] == ""


def test_one_malformed_record_does_not_lose_the_other_journals(tmp_path, capsys):
    records = {"1": {"title": "Psoriasis: a phase 3 trial", "source": "Lancet"}, "2": "壞掉", "3": None, "4": {"title": "Study", "pubtype": "Journal Article"}}
    get = pubmed({"dermatitis": ["1", "2", "3"], "Br J": ["2", "4"], "N Engl J Med": []}, records)
    got = d.collect(get, [("BJD", "Br J Dermatol"), ("NEJM", "N Engl J Med")], 2, tmp_path, NOW)
    assert [(a["journal"], a["pmid"]) for a in got] == [("BJD", "4"), (d.WIDER, "1")] and d.FAILED == []
    assert "有 2 篇的資料格式不對或沒有標題" in capsys.readouterr().err


def test_a_failure_while_ranking_the_big_journals_stays_there(tmp_path, monkeypatch):
    records = {"1": {"title": "Psoriasis", "source": "Lancet"}, "4": {"title": "Study"}}
    real = d._best
    monkeypatch.setattr(d, "_best", lambda ids, rec, name, *a: 1 / 0 if name == d.WIDER else real(ids, rec, name, *a))
    got = d.collect(pubmed({"dermatitis": ["1"], "Br J": ["4"]}, records), [("BJD", "Br J Dermatol"), ("NEJM", "N Engl J Med")], 2, tmp_path, NOW)
    assert [a["pmid"] for a in got] == ["4"] and d.FAILED == [d.WIDER]


def test_a_malformed_notice_does_not_hide_the_good_one(tmp_path):
    assert d.safety_notices(lambda *a, **k: Answer({"data": ["壞的", LITFULO]}), tmp_path, NOW)


@pytest.mark.parametrize("title", [["bad"], "   ", "", None, 5, {"a": 1}])
def test_a_record_without_a_real_title_is_skipped(tmp_path, title):
    get = pubmed({"Br J": ["1", "2"]}, {"1": {"title": title}, "2": {"title": "Study"}})
    assert [a["pmid"] for a in d.collect(get, [("BJD", "Br J Dermatol")], 2, tmp_path, NOW, wider=False)] == ["2"] and d.FAILED == []
    get = pubmed({"Br J": ["1"]}, {"1": {"title": title}})
    assert d.collect(get, [("BJD", "Br J Dermatol")], 2, tmp_path, NOW, wider=False) == [] and d.FAILED == ["BJD"]
