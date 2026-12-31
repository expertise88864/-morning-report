"""2026-12-30 使用者同意的七項版面改動:主旨、段號與結束記號、電腦兩欄、四張新圖、法人逐日紀錄。全部離線。"""
import datetime as dt
import json
import re

import pytest

import daily_figures as df
import mail_figures as mf
import mail_subject as ms
import mail_wayfinding as way
import mail_wide
import market_facts
import week_figures as wf
from email_inline import dump, parse

DAY = dt.date(2026, 12, 30)
DAYS = ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29"]


def _text(page: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


# ---------- 主旨 ----------

@pytest.mark.parametrize("headline,tops,said", [
    ("Google AI 模型程式碼遭竊壓抑費半，台股開盤承壓還缺現貨確認", [], "Google AI 模型程式碼遭竊壓抑費半"),
    ("晶片法案待簽、反制清單未明：夜盤先跌 0.78%", [], "晶片法案待簽、反制清單未明"),
    ("台股開盤承壓，等外資回來", ["美軍空襲古巴，油價跳漲 5%"], "美軍空襲古巴"),
    ("先觀望，不追高", ["美光財測優於預期"], "美光財測優於預期"),
    ("外資賣超 1,200 億元，創今年新高", [], "外資賣超 1,200 億元"),
    ("《晶片安全法，2026 年版》通過，設備股受壓", [], "《晶片安全法，2026 年版》通過"),
])
def test_the_subject_opens_with_what_happened(headline, tops, said):
    assert ms.weekday({"SAID": {"headline": headline}, "TOP_TITLES": tops}, "2026-12-30 (Wed)") == f"{said}｜台股晨報 12/30（三）"


def test_a_subject_without_an_event_still_says_something_true():
    quotes = {"TAIEX_PRED": {"pred_open": 38510.2, "last_close": 38774.44}}
    assert ms.weekday(quotes, "2026-12-30") == "加權估 38,510 −0.7%｜台股晨報 12/30（三）"
    assert ms.weekday({}, "2026-12-30") == "台股晨報 12/30（三）"
    assert ms.weekday({"SAID": {"headline": "x" * 90}}, "讀不懂的日期") == "台股晨報 讀不懂的日期"


def test_the_preview_line_puts_each_change_beside_its_estimate():
    rows = [("加權估", 38510, 38774.44, 0), ("2330", None, 2140, 0), ("0050", 90.29, 90.80, 2), ("00662", 23.56, 2.3, 2)]
    assert ms.preview(rows, "開盤偏弱・波動普通") == "加權估 38,510 −0.7%　0050 90.29 −0.6%　00662 23.56　開盤偏弱・波動普通"
    assert ms.preview(rows, "開盤偏弱・波動偏大").startswith("開盤偏弱・波動偏大　加權估")
    assert ms.preview([], "") == "" == ms.hidden("")


def test_the_sunday_subject_uses_the_first_story_of_the_week():
    page = ("<div>台股一週跌 1.0%（−397 點）；美股漲</div><h3>這週推動市場的事</h3>\n<ul><li><b>還沒有答案</b></li>"
            "<li><b>美國國會通過晶片管制法案，晶片股先跌</b>：說明</li></ul>")
    soon = [{"date": dt.date(2027, 1, 8), "short": "台積電營收"}, {"date": dt.date(2027, 1, 8), "short": "非農就業"}]
    assert ms.sunday(page, "2027-01-03 (Sun)", soon) == ("美國國會通過晶片管制法案｜週日綜合 1/3（日）", "台股一週跌 1.0%　下週：1/8 台積電營收、1/8 非農就業")
    assert ms.sunday(page.split("<h3>")[0], "2027-01-03", []) == ("台股一週跌 1.0%｜週日綜合 1/3（日）", "")
    assert ms.sunday("<b>台股一週持平（+3 點）</b>", "2027-01-03", []) == ("台股一週持平｜週日綜合 1/3（日）", "")
    assert ms.sunday("", "2027-01-03", None) == ("週日綜合 1/3（日）", "")


# ---------- 段號與結束記號 ----------

def _cell(names: str, heads: list):
    core = f"<div><div>核心到這裡</div><div>以下約 20 分，挑想看的讀：{names}。</div></div>"
    return parse("<h2>先看這裡</h2><p>一</p>" + core + "".join(f"<h2>{h}</h2><p>內文</p>" for h in heads))


def test_the_index_and_the_headings_share_the_same_numbers():
    cell = _cell("世界大事 8 則、預測市場觀點", ['世界大事<small>8 則・約 3 分</small>', "預測市場觀點"])
    way.add(cell)
    said = _text(dump(cell))
    assert "共 2 段，標題旁有段號，挑想看的讀：1 世界大事 8 則 2 預測市場觀點" in said
    assert "第 1 段・8 則・約 3 分" in said and "第 2 段" in said
    assert said.rstrip().endswith("今天的晨報到這裡，2 段都在。") and "回信" not in said       # 12/31 使用者:不用請讀者回信


def test_numbers_are_left_out_when_the_index_does_not_match(capsys):
    cell = _cell("世界大事、科技", ["世界大事"])
    way.add(cell)
    said = _text(dump(cell))
    assert "第 1 段" not in said and "挑想看的讀：世界大事、科技。" in said and "今天的信到這裡。" in said
    assert "不寫段號" in capsys.readouterr().out


def test_a_page_without_sections_gets_no_end_mark():
    cell = parse("<p>極簡版</p>")
    way.add(cell)
    assert dump(cell) == "<p>極簡版</p>"


# ---------- 電腦兩欄 ----------

def _wide(body: str):
    root = parse(f'<table style="max-width:680px"><tr><td lang=zh-Hant-TW>{body}</td></tr></table>')
    return root, root.all("td")[0]


STORIES = "<h2>世界大事</h2>" + "".join(f'<div style="margin:0 0 32px"><h3>第 {n} 則</h3><p>內文 <a href="https://example.com/{n}">來源</a></p></div>' for n in range(1, 6))


def test_stories_sit_side_by_side_without_losing_a_word_or_a_link():
    root, cell = _wide("<div>信頭</div>" + STORIES)
    before = mail_wide._said(cell)
    mail_wide.widen(root, cell)
    page = dump(root)
    assert page.count("columns:340px") == 3 and "max-width:1000px" in page      # 2+2+1
    assert mail_wide._said(cell) == before
    assert [int(n) for n in re.findall(r"第 (\d) 則", page)] == [1, 2, 3, 4, 5]


def test_the_end_mark_and_the_status_line_stay_below_the_last_section():
    papers = "<h2>醫學文獻速報</h2>" + "".join(f"<h4>期刊 {n}</h4><p>論文</p>" for n in (1, 2, 3))
    root, cell = _wide("<div>信頭</div>" + papers + '<div style="margin:20px 0 4px">程式狀況：甲</div>')
    way.add(cell)
    mail_wide.widen(root, cell)
    kids = cell.tags()
    assert kids[-3].css.get("columns") and [k.text()[:4] for k in kids[-2:]] == ["程式狀況", "今天的信"]


def test_a_mail_that_is_too_large_stays_in_one_column(monkeypatch, capsys):
    root, cell = _wide("<div>信頭</div>" + STORIES)
    before = dump(root)
    monkeypatch.setattr(mail_wide, "LIMIT", 10)
    mail_wide.widen(root, cell)
    assert "columns" not in dump(root) and dump(root) == before and "信太大" in capsys.readouterr().out


def test_any_failure_puts_the_page_back(monkeypatch, capsys):
    root, cell = _wide("<div>信頭</div>" + STORIES)
    before = dump(root)
    good = mail_wide._layout
    monkeypatch.setattr(mail_wide, "_layout", lambda kids, chosen: good(kids, chosen)[:-1])      # 掉了一塊
    mail_wide.widen(root, cell)
    assert dump(root) == before and "mail_wide_kept" in capsys.readouterr().out


# ---------- 離看錯還有多遠 ----------

CALLS = [{"m": "TAIEX", "op": "below", "lv": 37700.0, "due": "2026-12-31", "on": "2026-12-29"},
         {"m": "TAIEX", "op": "below", "lv": 36000.0, "due": "2027-01-04", "on": "2026-12-28"},
         {"m": "TAIEX", "op": "above", "lv": 39400.0, "due": "2026-12-31", "on": "2026-12-30"},
         {"m": "TAIEX", "op": "above", "lv": 38900.0, "due": "2026-12-29", "on": "2026-12-28"},      # 已到期
         {"m": "2330", "op": "below", "lv": 2105.0, "due": "2027-01-04", "on": "2026-12-29"}]


def _markets():
    old = [((dt.date(2026, 5, 1) + dt.timedelta(days=i)).isoformat(), 38000 + (i % 2) * 380) for i in range(150)]
    return {"TAIEX": [*old, ("2026-12-29", 38774.44), ("2026-12-30", 99999.0)], "2330": [("2026-12-29", 2140.0)]}


def test_the_nearest_condition_on_each_side_is_measured_from_the_last_close():
    rows = df.targets(CALLS, _markets(), {"TAIEX": 38510, "2330": 2135}, DAY)
    assert rows[0]["last"] == 38774.44 and rows[0]["below"] == (37700.0, "2026-12-31", "12/29") and rows[0]["above"] == (39400.0, "2026-12-31", "今天")
    said = _text(df.bounds(rows))
    assert "加權再漲 1.6%，今天的判斷就算錯" in said and "跌破 37,700 −2.8%" in said and "這邊沒有門檻" in said
    assert "加權平常一天漲跌約 1.0%" in said


def test_an_estimate_beyond_the_line_leads_and_a_crossed_line_is_not_drawn():
    assert "加權照預估開盤，就先跌破 37,700 的門檻" in _text(df.bounds(df.targets(CALLS, _markets(), {"TAIEX": 37600}, DAY)))
    crossed = [{**CALLS[0], "lv": 38900.0}]
    assert df.bounds(df.targets(crossed, _markets(), {}, DAY)) == "" == df.bounds([])


def test_the_marker_is_named_after_what_is_drawn():
    only = [CALLS[-1]]
    assert "藍色塊是昨天收盤" in _text(df.bounds(df.targets(only, _markets(), {"TAIEX": 38510}, DAY)))      # 加權沒有門檻、沒有畫
    assert "沒有預估的用昨收" in _text(df.bounds(df.targets(CALLS, _markets(), {"TAIEX": 38510}, DAY)))
    assert "藍色塊是今天的開盤預估" in _text(df.bounds(df.targets(CALLS, _markets(), {"TAIEX": 38510, "2330": 2135}, DAY)))


def test_stale_closes_draw_nothing():
    assert df.targets(CALLS, {"TAIEX": [["2026-12-01", 38000.0]]}, {}, DAY) == []


# ---------- 外資近 8 個交易日 ----------

CLOSES = [("2026-12-16", 36868.0), *zip(DAYS, (38267.0, 38437.0, 39520.0, 38667.0, 37271.0, 38040.0, 37870.0, 38774.0))]
MONEY = {d: {"外資": v, "投信": 1.0, "自營商": 1.0} for d, v in zip(DAYS, (-96.2, 207.7, 505.6, -158.1, 104.4, 253.0, 17.1, 224.4))}


def test_eight_days_of_foreign_money_beside_the_index():
    rows = df.sessions(MONEY, CLOSES, DAYS[-1])
    assert [r[0] for r in rows] == DAYS and rows[-1][2] == pytest.approx(2.387, abs=.01)
    said = _text(df.foreign(rows))
    assert "外資連 4 天買超，合計 599 億" in said and "8 天裡有 5 天和加權同方向" in said and "對作" not in said
    assert "最後一天約 120 億是和投信等量對作" in _text(df.foreign(rows, 120.4))


def test_a_missing_day_is_not_skipped_over():
    gap = {k: v for k, v in MONEY.items() if k != "2026-12-23"}
    assert [r[0] for r in df.sessions(gap, CLOSES, DAYS[-1])] == DAYS[-3:]
    assert df.foreign(df.sessions(gap, CLOSES, DAYS[-1])) == ""
    assert df.sessions(MONEY, CLOSES, "2026-12-30") == []      # 收盤還沒到那一天


FLOW_BODY = "<h2>市場數字</h2><p>12/29 全市場法人：外資買超 224 億元、投信買超 83 億元、自營商買超 73 億元。</p>"


def _placed(body, **data):
    root = parse(f"<table><tr><td lang=zh-Hant-TW><div>2026-12-30</div>{body}</td></tr></table>")
    shown = mf.place(root, root.all("td")[0], {"today": DAY, **data})
    return _text(dump(root)), shown


def test_the_new_chart_replaces_the_one_day_chart_and_keeps_the_sentence():
    facts = {"flows": {"date": DAYS[-1], "外資": 224.4, "投信": 83.2, "自營商": 73.4}, "past": MONEY}
    said, shown = _placed(FLOW_BODY, facts=facts, markets={"TAIEX": CLOSES})
    assert "flows" in shown and "外資連 4 天買超" in said and "投信買超 83 億元、自營商買超 73 億元" in said
    said, shown = _placed(FLOW_BODY, facts={**facts, "past": {}}, markets={"TAIEX": CLOSES})
    assert "外資連 4 天買超" not in said and "flows" in shown      # 歷史不夠:仍畫當天那一張


# ---------- 法人逐日紀錄 ----------

class _Reply:
    def __init__(self, day):
        self.day = day

    def raise_for_status(self):
        pass

    def json(self):
        table = [["自營商(自行買賣)", 1e8], ["自營商(避險)", 1e8], ["投信", 2e8], ["外資及陸資(不含外資自營商)", 3e8], ["外資自營商", 0], ["合計", 7e8]]
        return {"stat": "OK", "date": self.day, "fields": ["單位名稱", "買進金額", "賣出金額", "買賣差額"],
                "data": [[n, "0", "0", f"{int(v):,}"] for n, v in table]}


def test_missing_sessions_are_filled_from_the_exchange_a_few_at_a_time(tmp_path):
    path, asked, saved = tmp_path / "flows.json", [], []
    path.write_text(json.dumps({d: MONEY[d] for d in DAYS[:2]}), encoding="utf-8")

    def get(url, **_):
        asked.append(url.split("dayDate=")[1])
        return _Reply(asked[-1])
    now = {"date": DAYS[-1], "外資": 224.4, "投信": 83.2, "自營商": 73.4}
    kept = market_facts.past(get, now, DAYS, path, lambda p, text: saved.append(json.loads(text)))
    assert asked == ["20261223", "20261224", "20261228"] and saved == [kept]
    assert kept["2026-12-24"] == {"外資": 3.0, "投信": 2.0, "自營商": 2.0} and kept[DAYS[-1]]["外資"] == 224.4


def test_a_refused_day_still_keeps_today(tmp_path, capsys):
    def get(url, **_):
        raise OSError("refused")
    kept = market_facts.past(get, {"date": DAYS[-1], "外資": 1.0, "投信": 1.0, "自營商": 1.0}, DAYS, tmp_path / "flows.json", lambda *a: None)
    assert list(kept) == [DAYS[-1]] and "補抓失敗" in capsys.readouterr().err


@pytest.mark.parametrize("content", ["{壞掉", "[]", '{"昨天": {}}', '{"2026-12-28": {"外資": 1.0}}', '{"2026-12-28": 3}'])
def test_an_unreadable_record_is_reported_and_never_overwritten(tmp_path, capsys, monkeypatch, content):
    path, saved = tmp_path / "flows.json", []
    path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(market_facts, "rates", lambda *a: {})
    out = market_facts.fetch(lambda url, **_: _Reply("20261229"), DAYS[-1], DAY, None, (path, lambda *a: saved.append(a), CLOSES))
    assert out["flows"]["外資"] == 3.0 and "past" not in out and not saved
    assert "法人逐日紀錄失敗" in capsys.readouterr().err


# ---------- AI 模型競賽 ----------

def _odds(first, last):
    return {(DAY - dt.timedelta(days=7 * i)).isoformat(): (last if i < 2 else first) for i in range(5)}


def test_the_ai_race_shows_only_when_the_lead_changes_or_moves_a_lot():
    names = {"a": "OpenAI", "b": "Google"}
    assert "領先的從 Google 換成 OpenAI，87%" in _text(df.lead(_odds({"a": 20., "b": 70.}, {"a": 87., "b": 10.}), names, DAY))
    assert "OpenAI 一路領先，4 週從 70% 升到 87%" in _text(df.lead(_odds({"a": 70., "b": 20.}, {"a": 87., "b": 10.}), names, DAY))
    assert df.lead(_odds({"a": 80., "b": 15.}, {"a": 87., "b": 10.}), names, DAY) == ""      # 變動不到 10 個百分點
    assert df.lead(_odds({"a": 20., "b": 70.}, {"a": 87., "b": 10.}), {"b": "Google"}, DAY) == ""      # 不知道領先者叫什麼
    assert df.lead({}, names, DAY) == ""


# ---------- 每月漲跌 ----------

def _year(moves, start=(2025, 12)):
    out, value, (y, m) = [], 100.0, start
    for move in (0, *moves):
        value *= 1 + move / 100
        out.append((f"{y}-{m:02d}-28", value))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def test_the_year_by_month():
    said = _text(wf.months(_year([11, 10, -10, 23, 15, 3, -6, 7, 4, -6, -9, -8]), dt.date(2027, 1, 3)))
    assert "加權 2026 年漲" in said and "但最近 3 個月連跌" in said and "最好 4 月 +23.0%，最差 3 月 −10.0%" in said
    assert "1 2 3 4 5 6 7 8 9 10 11 12" in said
    assert wf.months(_year([1, 2, 3]), dt.date(2027, 1, 3)) == ""


def test_a_month_that_has_just_begun_is_not_drawn():
    closes = [*_year([1] * 12), ("2027-01-04", 200.0)]
    assert "100" not in _text(wf.months(closes, dt.date(2027, 1, 10))) and "1 月算到" not in _text(wf.months(closes, dt.date(2027, 1, 10)))
