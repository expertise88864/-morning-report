"""2027-01-02 生產:DeepSeek 餘額用完,當天的信沒有分析,只剩英文錯誤碼與 20 則 CNBC 英文標題。"""
import datetime as dt
import gzip
import time

import pytest
import requests
import yaml
from pathlib import Path

import brief_blocks as bb
import call_ledger
import headlines_only as ho
import mail_design
import mail_subject
import morning_report as mr
import report_polish
from render_utils import _dim_source_citations, _md_to_html, _style_analysis_html
from tools import balance_alert as ba, quality_alert

ROOT = Path(__file__).resolve().parents[1]
CLEAN = mr._external_text


class _Refused(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}: Insufficient Balance (request_id: abc-123)")
        self.response = type("R", (), {"status_code": code})()


def _n(title, source="鉅亨網", **more):
    return {"title": title, "source": source, "link": f"https://example.com/{abs(hash(title))}", "importance": "normal", **more}


NEWS = [
    _n("Oil prices post biggest annual gain in 5 years", "CNBC Top News", importance="critical"),
    _n("聯準會喊再升息 不排除提高升幅", importance="critical"),
    _n("美國 2026 年 GDP 估增 2.4%", importance="critical"),
    _n("美國擬強化對中國晶片出口管制 供應鏈震盪", importance="high"),
    _n("布蘭特原油站上 90 美元 創五年最大年漲幅", importance="high"),
    _n("台積電上修資本支出 [法人看好]", importance="high", company_label="台積電", category="company_catalyst"),
]
EXTRA = {"world": [{**_n("Houthis deploy mines at oil chokepoint in southern Red Sea", "世界-國際要聞"), "world_cat": "國際要聞",
                    "zh": _n("葉門胡塞組織在紅海南部布雷", "中文報導", source_name="中央社")}],
         "tech": [_n("OpenAI 發表新一代推理模型", "科技新報")], "env": [_n("環境部公告碳費費率調整", "環境", source_name="公視")]}


def test_the_reader_is_told_what_is_missing_and_never_sees_the_raw_error():
    text = mr._fallback_analysis_text(NEWS, _Refused(402), EXTRA)
    assert "餘額不足" in text and ho.TOP_UP in text and "重跑不會好" in text
    for raw in ("request_id", "Insufficient", "HTTP 402", "RuntimeError", "預測與檢討"):
        assert raw not in text, raw
    assert ho.is_it(text)


def test_headlines_are_grouped_chinese_first_and_not_repeated():
    found = dict(ho.groups(NEWS, EXTRA))
    assert [n["title"] for n in found["世界"]] == ["葉門胡塞組織在紅海南部布雷"]
    assert all("Oil prices" not in n["title"] for n in found["經濟與市場"]), "中文夠多就不列英文"
    assert found["公司"][0]["company_label"] == "台積電"
    assert found["科技"] and found["環境"]
    titles = [n["title"] for rows in found.values() for n in rows]
    assert len(titles) == len(set(titles))


def test_english_headlines_are_kept_when_there_is_nothing_else():
    text = ho.text([_n("Oil drops more than 3%", "CNBC")], "", None, CLEAN)
    assert "Oil drops more than 3%" in text and "CNBC" in text


@pytest.mark.parametrize("news,extra", [([], None), (None, {}), ([{"title": ""}, "x"], {"world": None}), ([{"title": "只有標題"}], "x")])
def test_odd_input_still_gives_a_sendable_letter(news, extra):
    assert ho.text(news, "payment", extra, CLEAN).startswith("## 今天沒有分析文字")


def test_a_sorting_error_falls_back_to_the_plain_list(monkeypatch):
    monkeypatch.setattr(ho, "groups", lambda *a: 1 / 0)
    assert "聯準會喊再升息" in ho.text(NEWS, "", EXTRA, CLEAN)


def _page(text):
    urls = {n["link"] for n in NEWS} | {n["zh"]["link"] if "zh" in n else n["link"] for part in EXTRA.values() for n in part}
    return bb.reading(_dim_source_citations(_style_analysis_html(_md_to_html(text, trusted_urls=urls))))


def test_titles_are_links_with_the_publisher_below(capsys):
    body = _page(ho.text(NEWS, "payment", EXTRA, CLEAN))
    blocks = mail_design.parse(f"<div>{body[body.index('<h2', body.index(ho.TITLE) + 1):]}</div>").tags()
    rows = mail_design._checked("新聞標題：世界", [b for b in blocks[0].tags() if b.name == "ul"][:1], "", [])
    shown = "".join(mail_design.dump(r) for r in rows)
    assert "warning" not in capsys.readouterr().out
    assert "葉門胡塞組織在紅海南部布雷<br>" in shown and "中央社</u>" in shown and "•" not in shown and "<li" not in shown


def test_resolved_and_late_headlines_stay_clickable():
    """外審 PR #165:還原過的網址不在來源索引裡,索引也只收前 600 則,最重要的標題反而不能點。"""
    from render_utils import build_news_link_index
    from source_link_policy import collected_urls
    filler = [_n(f"填充新聞第{i}則") for i in range(620)]
    resolved = {**_n("聯準會宣布緊急升息一碼", importance="critical"), "link": "https://news.google.com/rss/articles/CBMi" + "a" * 60, "resolved_url": "https://news.example/fed"}
    late = _n("美國國會通過晶片出口管制法案", importance="critical")
    news = [resolved, *filler, late]
    text = ho.text(news, "payment", {}, CLEAN)
    quotes = {"NEWS_LINK_INDEX": build_news_link_index(news), "CITED_URLS": ho.links(text)}
    page = bb.reading(_dim_source_citations(_style_analysis_html(_md_to_html(text, trusted_urls=collected_urls(quotes)))))
    assert 'href="https://news.example/fed"' in page and f'href="{late["link"]}"' in page
    wired = Path(mr.__file__).read_text(encoding="utf-8")
    assert 'quotes["CITED_URLS"] = _headlines_only.links(analysis)' in wired


def test_headlines_listed_today_are_still_news_tomorrow(tmp_path):
    """只列過標題不算寫過:不然儲值後第一封會把前一天的大新聞整批略過。"""
    page = _page(ho.text(NEWS, "payment", EXTRA, CLEAN)) + '<h2>台股關注名單</h2><a href="https://example.com/kept">x</a>'
    (tmp_path / "2027-01-02.html.gz").write_bytes(gzip.compress(page.encode("utf-8")))
    seen = report_polish.load_previous(tmp_path, dt.date(2027, 1, 3))
    assert seen["links"] == ["https://example.com/kept"]
    assert report_polish.fresh_news(NEWS, seen) == NEWS


def test_the_subject_and_the_next_prompt_do_not_use_a_day_without_analysis():
    quotes = {"SAID": {"headline": ""}, "TAIEX_PRED": {"pred_open": 38578, "last_close": 38835}}
    assert mail_subject.weekday(quotes, "2027-01-02").startswith("加權估 38,578")
    assert mail_subject.event("目前資料不足，暫不提供方向性結論；請留意後續資料更新。") == ""
    block = call_ledger.prompt_block({"HISTORY": [{"date": "2027-01-01", "headline": "週一開盤承壓"}, {"date": "2027-01-02", "headline": "目前資料不足，暫不提供方向性結論"}],
                                      "TARGET_SESSION": "2027-01-04", "REPORT_DAY": "2027-01-03"}, CLEAN)
    assert "週一開盤承壓" in block and "資料不足" not in block


def test_a_day_with_only_old_calls_names_the_section_after_them():
    before = '<div style="font-size:15px;">上次的判斷</div><div>12/29（二）說…</div>'
    page = bb.calls([], "", before)
    assert page.count("上次的判斷") == 1 and "今天的判斷" not in page and "12/29" in page
    assert bb.calls([("標題", "根據", "反面", "條件")], "", before).startswith("<h2>今天的判斷</h2>")
    assert bb.calls([], "", "") == ""


def test_a_long_unpunctuated_line_does_not_hang_the_layout():
    """「1～16 個字」再重複的寫法,遇到全形空格後面一長串沒標點的字會比對到停不下來。"""
    started = time.perf_counter()
    bb.reading("<p>開頭　" + "很長的一句話沒有任何標點符號" * 20 + "<b>尾</b>，</p>")
    assert time.perf_counter() - started < 2
    assert bb._SOURCES.search('內文。　鉅亨網　<a href="u">彭博</a>')[1] == '鉅亨網　<a href="u">彭博</a>'


# ---------- 餘額預警 ----------

def _answer(amount, currency="USD", ok=True):
    return {"is_available": ok, "balance_infos": [{"currency": currency, "total_balance": str(amount)}]}


@pytest.mark.parametrize("answer,expected", [
    (_answer("10.00"), ("ok", 40)), (_answer("1.00"), ("low", 4)), (_answer("0.10"), ("empty", 0)), (_answer("-0.02"), ("empty", 0)),
    (_answer("10.00", ok=False), ("empty", 0)), (_answer("73", "CNY"), ("ok", 40))])
def test_the_balance_is_turned_into_days(answer, expected):
    assert ba.level(answer, 0.25) == expected


@pytest.mark.parametrize("answer", [{}, [], {"balance_infos": []}, {"balance_infos": [{"currency": "EUR", "total_balance": "9"}]},
                                    {"balance_infos": [{"currency": "USD", "total_balance": "abc"}]}, _answer("nan")])
def test_an_unreadable_answer_is_not_treated_as_zero(answer, monkeypatch, capsys):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setattr(ba, "fetch", lambda key: answer)
    monkeypatch.setattr(quality_alert, "send", lambda msg: pytest.fail("不可寄"))
    assert ba.main() == 0
    assert "balance_check_failed" in capsys.readouterr().out


@pytest.mark.parametrize("amount,schedule,mails", [("50", ba.ONCE_A_DAY, 0), ("1.00", "30 19 * * *", 0), ("1.00", ba.ONCE_A_DAY, 1), ("0.01", "30 19 * * *", 1)])
def test_when_a_reminder_is_sent_and_what_the_public_log_shows(amount, schedule, mails, monkeypatch, capsys):
    sent = []
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("SCHEDULE", schedule)
    monkeypatch.setattr(ba, "fetch", lambda key: _answer(amount))
    monkeypatch.setattr(ba, "daily_cost", lambda: 0.25)
    monkeypatch.setattr(ba.quality_alert, "send", lambda msg: sent.append(msg) or True)
    assert ba.main() == 0 and len(sent) == mails
    log = capsys.readouterr().out
    assert amount not in log and "天" not in log
    if sent:
        assert ho.TOP_UP in sent[0].get_content() and amount not in sent[0].get_content()


def test_a_reminder_that_cannot_be_sent_fails_the_step(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setattr(ba, "fetch", lambda key: _answer("0"))
    monkeypatch.setattr(ba.quality_alert, "send", lambda msg: False)
    assert ba.main() == 1


def test_the_balance_request_retries_and_only_reads_the_account():
    tried = []

    def get(url, headers, timeout):
        tried.append((url, headers["Authorization"]))
        if len(tried) < 3:
            raise requests.exceptions.ConnectTimeout("slow")
        return type("R", (), {"raise_for_status": lambda self: None, "json": lambda self: _answer("5")})()
    assert ba.fetch("k", get=get, sleep=lambda s: None) == _answer("5")
    assert tried == [("https://api.deepseek.com/user/balance", "Bearer k")] * 3


def test_a_cheap_fallback_day_does_not_make_the_balance_look_enough(tmp_path):
    path = tmp_path / "m.json"
    path.write_text('{"llm": {"cost_summary": {"total_usd": 0.03}}}', encoding="utf-8")
    assert ba.daily_cost(path) == ba.DAILY_USD
    path.write_text('{"llm": {"cost_summary": {"total_usd": 0.6}}}', encoding="utf-8")
    assert ba.daily_cost(path) == 0.6
    assert ba.daily_cost(tmp_path / "none.json") == ba.DAILY_USD


def test_the_workflow_checks_the_balance_every_run_unless_already_refused():
    steps = yaml.safe_load((ROOT / ".github/workflows/podcast-digest.yml").read_text(encoding="utf-8"))["jobs"]["digest"]["steps"]
    step = next(s for s in steps if s.get("name") == "DeepSeek 餘額預警")
    assert "always()" in step["if"] and "steps.digest.outputs.refused == ''" in step["if"]
    assert step["run"] == "python tools/balance_alert.py" and step["env"]["SCHEDULE"] == "${{ github.event.schedule }}"
    flow = (ROOT / ".github/workflows/podcast-digest.yml").read_text(encoding="utf-8")
    assert f'cron: "{ba.ONCE_A_DAY}"' in flow
