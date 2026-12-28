"""第三輪第 3～6 項(2026-12-28 使用者同意):第三則寫滿、原因寫出處、公開更正、名詞白話。"""
import gzip
import json

import pytest

import call_ledger as cl
import cause_rule
import deep_read
import news_corrections as nc
import newsroom as nr
import plain_terms as pt


# ---------- 名詞白話 ----------

def test_a_term_is_explained_once_in_the_body():
    text = "## 八、科技\n**HBM 長約變多**：傳統 DRAM 報價鬆動。HBM 與 NAND 走勢分岔。\n次順位債可計入自有資本。"
    out, done = pt.explain(text)
    assert "**HBM 長約變多**" in out and "傳統 DRAM（電腦與伺服器的主記憶體）報價" in out
    assert "HBM（疊在 AI 晶片旁的高速記憶體）與 NAND 走勢" in out            # 一句最多補一個
    assert "次順位債（公司倒閉時較晚還的債）可計入" in out and done == ["DRAM", "HBM", "次順位債"]


@pytest.mark.parametrize("text", [
    "HBM（高頻寬記憶體）供不應求，HBM 報價上漲。", "SCFI 運價指數續揚。", "客製化 ASIC 訂單增加。", "晶圓投片量增加。", "他說「HBM 很缺」。",
    "- 重點｜HBM 長約變多｜SK 海力士 HBM 全數售罄。", "> HBM 供不應求", "| HBM | 3% |", "來源 [HBM 觀察](https://x.tw/HBM)", "EUVL 與 DDRAM5 不是同一個詞。"])
def test_titles_quotes_and_explained_terms_are_left_alone(text):
    assert pt.explain(text) == (text, [])


def test_the_mail_never_gets_heavy():
    text = "\n".join(f"第 {i} 段提到 {t} 的變化。" for i, t in enumerate(pt.TERMS))
    out, done = pt.explain(text)
    assert len(done) <= pt.MOST and len(out) - len(text) <= pt.BUDGET
    assert all(len(v) <= 16 for v in pt.TERMS.values())


def test_a_term_explained_this_week_is_not_repeated():
    history = [{"date": "2026-12-26", "terms": ["HBM"]}, {"date": "2026-12-10", "terms": ["EUV"]}]
    quotes = {"HISTORY": history, "REPORT_DAY": "2026-12-29"}
    assert pt.apply("HBM 缺貨。EUV 交期拉長。", quotes) == "HBM 缺貨。EUV（最先進晶片必備的曝光設備）交期拉長。" and quotes["TERMS_TOLD"] == ["EUV"]
    assert pt.apply("HBM 缺貨。", {"HISTORY": [None, {"terms": 3}], "REPORT_DAY": None}).startswith("HBM（")


# ---------- 原因要寫出處 ----------

@pytest.mark.parametrize("bad", [
    "昨日加權已先漲 2.12%，主因是早盤測低後電子權值買盤湧入。", "昨日加權重挫 2.50%、上漲家數占比僅 18.1%，主因是 AI 融資條件疑慮與多國央行升息預期。",
    "昨日受中東油輪遇襲推升油價帶動，逆勢上漲 1.76% [鉅亨][N3]。",
    "加權下跌 1.2%，歸因於升息壓力。", "分析師認為受升息預期影響，加權下跌 1.2%。", "據報導，加權下跌 1.2%，主因是升息壓力。", "市場人士指出，費半跌 2.1%，原因是財測不佳。",
    "費半下跌 2.1%，主因是企業獲利不佳（財報）。", "受《晶片安全法》影響，加權下跌 1.2%。", "費半下跌 2.1%，主因是財測（公司新聞稿）。",
    "費半下跌 2.1%，主因是財測不如預期（華爾街預期）。", "費半下跌 2.1%，主因是記憶體跌價（今日報價）。", "費半下跌 2.1%，主因是長約（重新報價）。"])
def test_a_cause_without_a_speaker_is_flagged(bad):
    assert len(cause_rule.notes(bad)) == 1


@pytest.mark.parametrize("fine", [
    "加權昨日漲 2.12%；Yahoo 股市整理的可能原因有四個，包括空單回補。", "費半跌 0.90%，目前沒有報導說明原因。", "若殖利率上漲 0.1 個百分點，會拖累成長股。",
    "外資買超 253 億元，加權收漲 0.8%。", "中央社引述分析師，受升息預期影響，加權下跌 1.2%。",
    "加權下跌 1.2%，摩根大通認為主因是升息壓力。", "加權下跌 1.2%，主因是升息壓力（中央社）。", "據路透報導，受財測影響，費半跌 2.1%。", "Bernstein 分析師指出，費半跌 2.1%，主因是財測。",
    "加權下跌 1.2%，主因是升息壓力（經濟日報）。", "加權下跌 1.2%，主因是升息壓力（華爾街日報）。", "加權下跌 1.2%，主因是升息壓力（科技新報）。", "《彭博》：受財測影響，費半跌 2.1%。"])
def test_attributed_or_conditional_sentences_pass(fine):
    assert cause_rule.notes(fine) == []


def test_the_rule_reaches_every_prompt_that_writes():
    import writing_rules
    for text in (writing_rules.LEGACY_RULES, writing_rules.LUNA_WRITING):
        assert "目前沒有報導說明原因" in text
    assert "為什麼漲跌" in nr.CHECK


# ---------- 第三則也寫滿 ----------

def test_every_deep_read_has_the_same_five_labels():
    assert "每則都寫滿五個標籤" in deep_read.FORMAT and "只寫「發生什麼」" not in deep_read.FORMAT and "只寫 2 則" in deep_read.FORMAT
    unit = "- 重點｜記憶體長約拉長｜美光在手訂單 1,720 億美元\n  發生什麼｜美光公布長約 [N1]。\n  為什麼重要｜影響南亞科。\n  接下來看｜若 1/15 報價續跌就推翻。"
    desk = nr.Desk.__new__(nr.Desk)
    desk._describe = lambda i: ""
    assert [x for x in desk._style("七", unit) if "市場反映了多少" in x] and nr.NEED["七"] == 3


@pytest.mark.parametrize("day, us, tw, least", [
    ("2026-12-28", True, "2026-12-24", 2),        # 12/25 週五兩地都休市,週一早上
    ("2026-12-28", True, "2026-12-25", 3), ("2026-12-28", False, "2026-12-24", 3),        # 只有一地休市
    ("2026-12-24", False, "2026-12-23", 3), ("2026-12-28", True, "", 3), ("", True, "2026-12-24", 3)])        # 平日;讀不到
def test_two_deep_reads_are_enough_only_after_both_markets_were_closed(day, us, tw, least):
    need = nr.needed({"REPORT_DAY": day, "US_HOLIDAY": {"detected": us}, "LAST_TRADING_SESSION": tw})
    assert need["七"] == least and need["八"] == 3
    two = "主軸｜利率往上\n" + "\n".join(f"選題｜{s}｜{s}第 {i} 件｜[N{n * 10 + i}]｜問題" for n, s in enumerate(("七", "七之二", "八", "九"), 1) for i in range(2 if s == "七" else 3))
    if least == 2:
        assert len(nr.parse_plan(two, bool, need)["topics"]) == 11
    else:
        with pytest.raises(nr.Failed):
            nr.parse_plan(two, bool, need)


# ---------- 公開更正 ----------

ROW = {"mail": "2026-12-25", "wrong": "晶片法案確定落地", "right": "國會已通過，還沒有簽署", "source": "https://example.com/a", "confirmed": "2026-12-28"}


def _setup(tmp_path, *rows, body="<p>美國<b>晶片法案</b>確定落地，影響設備商。</p>"):
    (tmp_path / "c.json").write_text(json.dumps(list(rows), ensure_ascii=False), encoding="utf-8")
    with gzip.open(tmp_path / "2026-12-25.html.gz", "wt", encoding="utf-8") as f:
        f.write(body)
    return tmp_path / "c.json"


def test_a_confirmed_error_is_corrected_once(tmp_path):
    path = _setup(tmp_path, ROW)
    fixes = nc.load("2026-12-29", tmp_path, [], path)
    front = cl.front({"calls": [], "news_fixes": fixes}, {})
    assert "更正" in front and "12/25 的信寫「晶片法案確定落地」。正確是：國會已通過，還沒有簽署。" in front
    saved = cl.said({"CALL_REVIEW": {"news_fixes": fixes}, "TERMS_TOLD": ["HBM"]}, "標題", [], __import__("datetime").datetime(2026, 12, 29, 6))
    assert saved["terms"] == ["HBM"]
    assert nc.load("2026-12-30", tmp_path, [{"date": "2026-12-29", **saved}], path) == []          # 隔天不再印
    assert nc.load("2026-12-29", tmp_path, [{"date": "2026-12-29", **saved}], path) == fixes        # 同一天重跑仍要印


def test_a_correction_must_match_what_was_sent(tmp_path):
    assert nc.load("2026-12-29", tmp_path, [], _setup(tmp_path, ROW, body="<p>晶片法案送交簽署</p>")) == []
    for change in ({"source": ""}, {"confirmed": "2026-12-01"}, {"confirmed": "2027-01-05"}, {"mail": "2026-12-26"}, {"right": None}):
        assert nc.load("2026-12-29", tmp_path, [], _setup(tmp_path, ROW | change)) == [], change


def test_a_broken_file_only_loses_the_corrections(tmp_path, capsys):
    review: dict = {"calls": []}
    nc.attach(review, "bad-day", tmp_path, None)
    assert review == {"calls": []} and "corrections_failed" in capsys.readouterr().out
    assert isinstance(json.loads(nc.FILE.read_text(encoding="utf-8")), list)


def test_added_explanations_can_be_taken_out_again():
    """跨日回顧拿模型原文和信件比對;補的白話沒拿掉,隔天就少記一則(12-28 全套測試抓到)。"""
    text = "稼動率先降，先進封裝的 TEU 需求下修。次順位債的利率較高。\n投片（作者自己寫的括號）不動。"
    out, done = pt.explain(text)
    assert len(done) == 2 and out != text
    assert pt.strip(out).replace(" ", "") == text.replace(" ", "")
