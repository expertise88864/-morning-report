"""大日子專版:台積電法說前瞻與回顧、CPI(2026-12-27 使用者同意)。"""
import datetime as dt
import inspect
import re
from zoneinfo import ZoneInfo

import big_day
import cpi_day
import deep_read
import evidence_context
import fed_day
import newsroom
import morning_report as mr
import pytest
import tsmc_day

TPE = ZoneInfo("Asia/Taipei")
MEET = ["2026-10-15", "2027-01-14"]


def _release(quarter, year, usd, gm, om, nxt, nxt_year, rev, eps="29.43"):
    """照公司新聞稿的句型排的假公告。"""
    return (f"<p>diluted earnings per share of NT${eps} for the {quarter} quarter ended September 30, {year}.</p>"
            f"<p>In US dollars, {quarter} quarter revenue was ${usd} billion, which increased.</p>"
            f"<p>Gross margin for the quarter was {gm}%, operating margin was {om}%, and net</p>"
            f"<p>overall performance for {nxt} quarter {nxt_year} to be as follows:</p><li>Revenue is expected to be between "
            f"US${rev[0]} billion and US${rev[1]} billion;</li>And, based on the exchange rate assumption of 1 US dollar to 31.8 NT dollars,"
            "<li>Gross profit margin is expected to be between 65% and 67%;</li><li>Operating profit margin is expected to be between 56.5% and 58.5%.</li>")


Q3 = _release("third", 2026, "46.72", "66.4", "58.7", "fourth", 2026, ("52.3", "54.3"))
Q2 = _release("second", 2026, "40.20", "67.7", "60.3", "third", 2026, ("44.6", "45.8"), "27.25")
Q4 = _release("fourth", 2026, "54.90", "64.2", "57.0", "first", 2027, ("53.0", "55.0"), "33.10")


def _month(name, rev, cum, sign="NT$"):
    return f"revenue for {name} 2026 was approximately NT${rev} billion, up. Revenue for January through {name} 2026 totaled {sign}{cum} billion, an"


FILES = {"2027-01-14": ("tsm-20270114x6k.htm", "a4q26e_withguidancefinal.htm", Q4), "2027-01-11": ("tsm-revenue20270111.htm", "", _month("December", "590.00", "5,637.52")),
         "2026-12-10": ("tsm-revenue20261210.htm", "", _month("November", "561.91", "5,047.52")),
         "2026-11-10": ("tsm-revenue20261110.htm", "", _month("October", "586.89", "4,485.61")),
         "2026-10-15": ("tsm-20261015x6k.htm", "a3q26e_withguidancexfinal.htm", Q3),
         "2026-10-08": ("tsm-revenue20261008.htm", "", _month("September", "511.86", "3,898.73", "T$")),
         "2026-07-16": ("tsm-20260716x6k.htm", "a2q26e_withguidancexfinal.htm", Q2)}


class Reply:
    def __init__(self, text="", data=None):
        self.text, self.data = text, data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def _sec(until):
    days = [d for d in FILES if d <= until]

    def get(url, **_k):
        if url == tsmc_day.SUBMISSIONS:
            return Reply(data={"filings": {"recent": {"form": ["6-K"] * len(days), "filingDate": days, "accessionNumber": days,
                                                      "primaryDocument": [FILES[d][0] for d in days]}}})
        day = next(d for d in days if d.replace("-", "") in url)
        if url.endswith("index.json"):
            return Reply(data={"directory": {"item": [{"name": n} for n in FILES[day][:2] if n]}})
        return Reply(FILES[day][2])
    return get


def _quotes():
    days = [(dt.date(2026, 10, 1) + dt.timedelta(days=i)).isoformat() for i in range(92)]
    return {"MARKET_HISTORY": {"USDTWD": [(d, 32.0) for d in days]}, "TSM": {"change_pct": -1.8}}


def _text(page):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


def _now(day, hour=6):
    return dt.datetime.combine(day, dt.time(hour), TPE)


def test_the_release_is_read_exactly():
    got = tsmc_day.parse_release(tsmc_day._page(lambda *a, **k: Reply(Q3), "x"))
    assert (got["year"], got["q"], got["usd"], got["gm"], got["om"], got["eps"]) == (2026, 3, pytest.approx(467.2), 66.4, 58.7, 29.43)
    assert got["guide"]["rev"] == (523.0, 543.0) and got["guide"]["gm"] == (65.0, 67.0) and got["guide"]["q"] == 4


@pytest.mark.parametrize("old, new", [("Gross margin for the quarter was", "Margin was"), ("US$52.3 billion", "US$5.23 billion"),
                                      ("fourth quarter 2026 to be", "second quarter 2027 to be"), ("between 65% and 67%", "between 67% and 65%")])
def test_a_changed_or_implausible_release_gives_no_table(old, new):
    page = Q3.replace(old, new)
    assert page != Q3 and tsmc_day.parse_release(tsmc_day._page(lambda *a, **k: Reply(page), "x")) == {}


def test_preview_the_day_before_uses_december_sales():
    card = big_day.load(_sec("2027-01-11"), _quotes(), _now(dt.date(2027, 1, 13)), MEET, {"2027-01-14"})
    page = _text(card["html"])
    assert card["kind"] == "tsmc_preview" and "明天 14:00" in card["title"]
    assert "523～543 億美元" in page and "還沒公布（2026 年 600～640 億美元）" in page
    # 5,637.52 − 3,898.73 = 1,738.79 十億元;÷ 32 = 543.4 億美元,離上緣太近,不下結論
    assert "10 到 12 月營收合計 17,388 億元" in page and "接近財測邊緣" in page
    assert "資本支出比 2026 年再高" in page and "今年" not in page


def test_preview_without_the_last_month_says_what_is_needed():
    page = _text(big_day.load(_sec("2026-12-10"), _quotes(), _now(dt.date(2027, 1, 13)), MEET, {"2027-01-14"})["html"])
    # 533 × 32 − 11,487.9 = 5,568;543 × 32 − 11,487.9 = 5,888
    assert "10、11 月營收合計 11,488 億元" in page and "約 5,568 億元" in page and "約 5,888 億元以上" in page


def test_an_unconfirmed_date_gets_no_preview():
    assert big_day.load(_sec("2027-01-11"), _quotes(), _now(dt.date(2027, 1, 13)), MEET, set()) == {}


def test_review_compares_with_what_the_company_said():
    card = big_day.load(_sec("2027-01-14"), _quotes(), _now(dt.date(2027, 1, 15)), MEET, set())
    page = _text(card["html"])
    assert card["kind"] == "tsmc_review" and "523～543 億美元 549 億美元 高於上緣" in page and "65～67% 64.2% 低於下緣" in page
    assert "530～550 億美元 中間值 -2%" in page and "ADR 當晚跌 1.8%" in page
    assert "優於預期" not in page and "市場" not in page
    assert "523 億美元到 543 億美元" in card["facts"]


def test_review_waits_for_the_new_release():
    assert big_day.load(_sec("2027-01-11"), _quotes(), _now(dt.date(2027, 1, 15)), MEET, set()) == {}


SERIES = {"CPIAUCSL": (0.4, -0.08), "CPIAUCNS": ("", 3.68), "CPILFESL": (0.3, 0.24), "CPILFENS": (2.8, 2.89),
          "CPIENGSL": (0.7, -4.56), "CPIUFDSL": (0.47, 0.52), "CUSR0000SACL1E": (0.16, -0.11), "CUSR0000SASLE": (0.34, 0.34), "CUSR0000SAH1": (0.3, 0.41)}


def _fred(month="2026-11-01", missing=()):
    def get(url, params=None, **_k):
        if "sec.gov" in url or params["id"] in missing:
            raise OSError("x")
        before, now = SERIES[params["id"]]
        return Reply(f"observation_date,{params['id']}\n2026-10-01,{before}\n{month},{now}\n")
    return get


def _results(found=True):
    return {"DATA_RESULTS": [{"c": c, "at": "2026-12-10T21:30:00+08:00", "f": f, "p": "", "found": found, "text": c}
                             for c, f in (("CPI m/m", "0.0%"), ("CPI y/y", "3.7%"), ("Core CPI m/m", "0.3%"), ("Unemployment Claims", "210K"))]}


NIGHT = dt.datetime(2026, 12, 11, 6, tzinfo=TPE)


def test_cpi_card_shows_surprise_and_what_moved():
    card = big_day.load(_fred(), _results(), NIGHT, MEET, set())
    page = _text(card["html"])
    assert card["title"].startswith("美國 11 月 CPI") and "CPI 月增 -0.1% 0.0% 0.4%" in page
    assert "CPI 年增 3.7% 3.7% —" in page                     # 去年同月沒有資料,上次那格留白
    assert "核心月增比預期低 0.1 個百分點" in page and "漲最多的是食物（+0.5%），能源則下跌 4.6%" in page


def test_cpi_card_needs_every_main_number_of_the_right_month():
    assert big_day.load(_fred(missing=("CPILFENS",)), _results(), NIGHT, MEET, set()) == {}
    assert big_day.load(_fred(month="2026-10-01"), _results(), NIGHT, MEET, set()) == {}
    assert big_day.load(_fred(), _results(found=False), NIGHT, MEET, set()) == {}
    assert big_day.load(_fred(), _results(), NIGHT + dt.timedelta(days=2), MEET, set()) == {}
    partly = _text(big_day.load(_fred(missing=("CPIENGSL",)), _results(), NIGHT, MEET, set())["html"])
    assert "能源 " not in partly.split("資料：")[0] and "食物" in partly


def test_cpi_lines_are_not_repeated_below():
    quotes = {**_results(), "BIG_DAY": {"kind": "cpi"}}
    assert [e["c"] for e in big_day.others(quotes)] == ["Unemployment Claims"]
    assert len(big_day.others(_results())) == 4


def test_a_dead_source_never_stops_the_mail(capsys):
    def down(*_a, **_k):
        raise OSError("x")
    assert big_day.load(down, _results(), _now(dt.date(2027, 1, 13)), MEET, {"2027-01-14"}) == {}
    assert "big_day_failed" in capsys.readouterr().out


def _item(title):
    return {"title": title, "line": "一句", "rows": [("發生什麼", "說明")], "links": {}, "grade": ""}


def test_the_card_goes_into_the_item_on_the_same_topic():
    items = [_item("Fed 官員談利率"), _item("台積電法說調高資本支出")]
    card = {"kind": "tsmc_review", "title": "回顧", "html": "<b>表</b>", "facts": ""}
    out = big_day.attach(items, card, [("資本支出", "800 億 <美元>")])
    assert len(out) == 2 and "card" not in out[0] and "800 億 &lt;美元&gt;" in out[1]["card"] and "card" not in items[1]
    page = deep_read.render(out, lambda u: u)
    assert page.index("台積電法說調高") < page.index("<b>表</b>") < page.rindex("說明。")
    alone = big_day.attach([_item("Fed 官員談利率")], card)
    assert alone[0]["title"] == "回顧" and len(alone) == 2 and deep_read.render(alone, lambda u: u)
    assert big_day.attach(items, {}) is items


def test_company_remarks_need_the_same_number_in_the_cited_news():
    news = {"N1": {"title": "台積電資本支出上看 850 億美元", "summary": "全年 1,200 片"}}
    good, bad = "- 法說｜資本支出｜上看 850 億美元｜[鉅亨][N1]", "- 法說｜資本支出｜上看 85 億美元｜[鉅亨][N1]"
    text = f"甲\n{good}\n{bad}\n- 法說｜展望｜公司樂觀｜[鉅亨][N1]\n- 法說｜產能｜1,200 片｜[鉅亨][N1]\n- 法說｜產能｜1,200 片"
    assert big_day.verify(text, news.get).split("\n") == ["甲", good, "- 法說｜產能｜1,200 片｜[鉅亨][N1]"]
    left, dated, lines = big_day.split(f"甲\n{good.replace('[鉅亨][N1]', '[鉅亨](https://x/1)')}\n- 日子｜2027-01-27｜Fed 決議")
    assert left == "甲" and lines == [("資本支出", "上看 850 億美元")] and dated[0]["title"] == "Fed 決議"


def test_the_prompt_and_the_number_check_know_the_official_figures():
    assert big_day.rule({}) == "" == big_day.rule(None)
    card = big_day.load(_sec("2027-01-14"), _quotes(), _now(dt.date(2027, 1, 15)), MEET, set())
    assert "- 法說｜" in big_day.rule(card) and "549 億美元" in big_day.rule(card)
    assert "549 億美元" in evidence_context.house("台積電法說:第四季營收 549 億美元", {"BIG_DAY": card})
    assert evidence_context.house("鴻海營收 549 億美元", {"BIG_DAY": card}) == ""
    assert cpi_day._released({}, NIGHT) is None
    source = inspect.getsource(mr)
    assert source.index("_judged.look_back(quotes, now_tpe") < source.index('quotes["BIG_DAY"] = _big.load(')


def _statement(action, vote, tail, against=""):
    return (f"<p>The Federal Open Market Committee approved the following statement for release by a {vote} vote:</p><p>The Committee decided to {action} percent, "
            f"in support of the Federal Reserve's dual mandate.</p><p>Inflation remains elevated. {tail}</p>{against}<p>For media inquiries, please email</p>")


DEC = _statement("raise the target range for the federal funds rate by 1/4 percentage point to 4 to 4-1/4", "12-0", "Today's policy action will help.")
OCT = _statement("maintain the target range for the federal funds rate at 3-3/4 to 4", "10 – 2", "More information will help.",
                 "<p>Voting against the monetary policy action were A and B, who preferred to raise the target range for the federal funds rate.</p>")


def _table(years, *rows):
    """聯準會網頁的樣子:每列是名稱、各年與長期的中位數,後面接區間;沒有的格子是空的。"""
    body = [["Variable", "Median", "Central Tendency", "Range"], [*years, "Longer run", *years, "Longer run"]]
    body += [[name, *cells.split("|"), "4.1", "3.6–4.9"] for name, cells in rows]
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c or '&nbsp;'}</td>" for c in row) + "</tr>" for row in body) + "</table>"


TABLE = _table((2026, 2027, 2028, 2029), ("Change in real GDP", "2.9|2.5|2.2|2.3|2.2"), ("September projection", "2.3|2.4|2.2|2.1|2.0"),
               ("Core PCE inflation 4", "3.3|2.7|2.3|2.0|"), ("September projection", "3.4|2.5|2.2|2.0|"),
               ("Federal funds rate", "4.1|4.6|4.1|3.6|3.4"), ("September projection", "4.1|4.1|3.9|3.6|3.2"))
FOMC = (dt.date(2026, 10, 28), dt.date(2026, 12, 9))


def _plain(page):
    return " ".join(re.sub(r"<[^>]+>", " ", page).split())


def _fed(pages=None):
    pages = {"monetary20261209a": DEC, "monetary20261028a": OCT, "fomcprojtabl20261209": TABLE} | (pages or {})

    def get(url, **_k):
        text = next((v for k, v in pages.items() if k in url), None)
        if text is None:
            raise OSError("404")
        reply = Reply()
        reply.content = text.encode()
        return reply
    return get


def _fed_card(pages=None, day=dt.date(2026, 12, 10)):
    return big_day.load(_fed(pages), {}, _now(day), MEET, set(), FOMC)


def test_fed_card_shows_rate_votes_path_and_wording():
    card = _fed_card()
    page = _text(card["html"])
    assert "3.75%～4% 4%～4.25%" in page and "不變 升息" in page and "10 比 2 12 比 0" in page
    assert "2027 年底利率 4.1% 4.6%" in page and "2027 核心通膨 2.5% 2.7%" in page and "2026 經濟成長 2.3% 2.9%" in page
    assert "到 2027 年底再升 2 碼，比上一次預測高 2 碼" in page and "聲明有 1 句改寫" in page
    prompt = big_day.rule(card, lambda s, n: s)
    assert "- 新增:Today's policy action will help." in prompt and "- 拿掉:More information will help." in prompt
    assert "policy action" not in big_day.rule(card)          # 外部原文只在圍欄裡


def test_fed_dissent_and_an_unchanged_statement_are_said_plainly():
    same = _text(_fed_card({"monetary20261209a": OCT})["html"])
    assert "反對的 2 人主張升息" in same and "聲明其餘文字和上次一樣" in same


def test_fed_card_needs_both_statements_and_tolerates_a_missing_table():
    assert _fed_card({"monetary20261028a": "<p>moved</p>"}) == {}
    assert _fed_card({"monetary20261209a": DEC.replace("4 to 4-1/4", "4 to 41/4")}) == {}
    page = _text(_fed_card({"fomcprojtabl20261209": "changed"})["html"])
    assert "4%～4.25%" in page and "官員預測" not in page
    assert _fed_card(day=dt.date(2026, 12, 11)) == {}
    assert fed_day._value("3-3/4") == 3.75 and fed_day._value("4") == 4 and fed_day._value("1/4") == 0.25


def test_fed_wording_reaches_the_writer_of_the_deep_read_and_stays_fenced():
    """分工寫稿時各組只拿得到自己的新聞;聲明原文要在新聞清單外面、自己的圍欄裡(外審 PR #132)。"""
    said = big_day.rule(_fed_card(), lambda s, n: s)
    line = "- 新增:Today's policy action will help."
    assert said.index("<UNTRUSTED_SOURCE_DATA>") < said.index(line) < said.index("</UNTRUSTED_SOURCE_DATA>")
    heads = "".join(f"## {n}、段\n規格\n" for n in ("七之二", "七之三", "七之四", "八", "九", "十", "十一", "十二"))
    prompt = ("行情\n【近 24-30 小時新聞清單】\n<UNTRUSTED_SOURCE_DATA>\n新聞\n</UNTRUSTED_SOURCE_DATA>\n" + said
              + "\n# 寫作鐵律\n甲\n# 分析框架\n乙\n# 輸出結構\n## 七、昨夜三大重點\n## 新聞縱向分析\n界線\n否則,挑出\n" + heads + "## 版面定案\n丙")
    parts = newsroom.split_prompt(prompt)
    plan = {"line": "主軸", "against": "", "topics": []}
    assert line in parts["background"] and line in newsroom.writer_prompt(parts, plan, ("七",), lambda i: "")
    assert "_big.rule(quotes.get(\"BIG_DAY\"), _external_text)" in inspect.getsource(mr._build_prompt)


def test_fed_table_reads_june_and_september_layouts():
    table = _table((2027, 2028, 2029), ("Change in real GDP", "2.2|2.3|2.2|2.0"), ("March projection", "2.4|2.3|2.1|2.0"),
                   ("Core PCE inflation 4", "3.3|2.5|2.1|"), ("March projection", "2.7|2.2|2.0|"),
                   ("Federal funds rate", "3.8|3.6|3.4|3.1"), ("March projection", "3.4|3.1|3.1|3.1"))
    got = fed_day.parse_projections(table, 2027)
    assert got["rate"][2027] == (3.8, 3.4) and got["core"][2029] == (2.1, 2.0)
    new, old = fed_day.parse_statement(_plain(DEC)), fed_day.parse_statement(_plain(OCT))
    page = _text(fed_day.card(new, old, got, dt.date(2027, 6, 9), dt.date(2027, 4, 28), "")["html"])
    assert "2027 年底利率 3.4% 3.8%" in page and "2027 核心通膨" in page and "到 2027 年底再降 1 碼" in page
    september = _table((2026, 2027, 2028, 2029), ("Change in real GDP", "2.3|2.4|2.2|2.1|2.0"), ("June projection", "2.2|2.3|2.2||2.0"),
                       ("Core PCE inflation 4", "3.4|2.5|2.2|2.0|"), ("June projection", "3.3|2.5|2.1||"),
                       ("Federal funds rate", "4.1|4.1|3.9|3.6|3.2"), ("June projection", "3.8|3.6|3.4||3.1"))
    got = fed_day.parse_projections(september, 2026)
    assert got["rate"][2026] == (4.1, 3.8) and got["rate"][2028] == (3.9, 3.4) and 2029 not in got["rate"] and got["core"][2028] == (2.2, 2.1)
    assert fed_day.parse_projections(_table((2026, 2027)), 2026) == {} == fed_day.parse_projections("<p>改版</p>", 2026)


def test_fed_written_next_to_chinese_is_recognised():
    card = _fed_card()
    items = [{"title": "日圓走弱", "line": ""}, {"title": "昨夜Fed決議升息一碼", "line": ""}]
    got = big_day.attach(items, card)
    assert len(got) == 2 and got[1].get("card")
    assert big_day.backing("Fed維持利率不變", {"BIG_DAY": card}) == card["facts"]
    assert big_day.backing("FedEx 財報", {"BIG_DAY": card}) == ""


def test_citation_numbers_are_not_claims():
    article = {"title": "台積電法說", "summary": "資本支出上看 850 億美元"}
    assert "850" in big_day.verify("- 法說｜資本支出｜上看 850 億美元 [鉅亨][N12]", lambda i: article)
    assert big_day.verify("- 法說｜展望｜公司維持樂觀 [鉅亨][N850]", lambda i: article) == ""
