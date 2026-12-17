"""12-17 實信:兩個說對的數字被標成「（未核實）」—— 來源與信裡的寫法核對器讀不懂。

  * 「數位人民幣 2025 年交易金額」→ 2025 被當成人民幣 2,025 元;
  * 來源「18億8000萬美元」被拆成 18 億與 8,000 萬 → 「18.8 億美元」對不上。
每條都附「X 不能替 Y 背書」的反例。
"""
import pytest

import evidence_units as eu
import legacy_evidence as le

DCEP = {"title": "數位人民幣交易金額 倍增", "link": "https://money.udn.com/money/story/5603/9944804",
        "fulltext": "中國人民銀行報告顯示，2025年數位人民幣交易金額人民幣10.1兆元，年增143.1%。"}
TSMC = {"title": "台積電砸518億美元擴張美日版圖", "link": "https://news.cnyes.com/news/id/6695185",
        "fulltext": "累計前11月總金額高達703億5942萬3000美元，年增93.84%。台積電分別以300億美元增資TSMC GLOBAL、"
                    "以200億美元增資TSMC ARIZONA，並以18億8000萬美元投資設立日本公司，三大案合計就超過518億美元；"
                    "酷澎增資7億9239萬3000美元。"}
AUM = {"title": "市場震盪金融業10月底AUM月減", "link": "https://news.example/aum",
       "fulltext": "累計有42檔主動式ETF，資產管理規模達1兆217.31億元；高資產客戶達1萬1261人。"}


def _run(line, *sources):
    le.reset()
    ids = "".join(le.tag(s).strip() for s in sources)
    manifest = {}
    out = le.audit(f"## 八、科技板塊脈動\n**測試**：{line} [來源]{ids}。\n", {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def _ok(line, *sources):
    out, report = _run(line, *sources)
    return "（未核實）" not in out and report["failed"] == 0


def _values(text):
    return [(q[1], q[2]) for q in le._quantities(text)]


# ── 1. 今天的兩句 ──────────────────────────────────────────────

def test_the_1217_sentences_are_backed():
    assert _ok("數位人民幣 2025 年交易金額人民幣 10.1 兆元、年增 143.1%", DCEP)
    assert _ok("前 11 月對外投資 703.59 億美元、年增 93.84%，300 億美元增資 TSMC GLOBAL、"
               "200 億美元增資 TSMC Arizona、18.8 億美元投資日本先進視覺半導體", TSMC)
    assert _ok("主動式 ETF 累計 42 檔、規模 1 兆 217 億元", AUM)


# ── 2. 幣別後面的年月日不是金額 ────────────────────────────────

@pytest.mark.parametrize("text", ["數位人民幣 2025 年", "台幣 12 月貶值", "台幣 17 日收在低點", "新台幣 1.5 年來最大貶幅", "人民幣 1,200 日", "美元 10 年期公債"])
def test_dates_after_a_currency_word_are_not_money(text):
    assert le._quantities(text) == []


def test_real_amounts_after_a_currency_word_still_count():
    assert _values("人民幣 2025 元") == [(2025, "cny")]
    assert _values("美元 99 月費") == [(99, "usd")]
    assert _values("3000 日圓") == [(3000, "jpy")]
    out, report = _run("數位人民幣 2025 年交易金額人民幣 12.1 兆元", DCEP)
    assert "人民幣 12.1 兆元（未核實）" in out and report["marked"] == 1


# ── 3. 複合金額是一個數字 ──────────────────────────────────────

@pytest.mark.parametrize("text, value, kind", [
    ("18億8000萬美元", 1.88e9, "usd"), ("18 億 8,000 萬美元", 1.88e9, "usd"),
    ("703億5942萬3000美元", 70359423000, "usd"), ("人民幣1億2000萬元", 1.2e8, "cny"),
    ("1億2000萬元人民幣", 1.2e8, "cny"), ("2兆3570億5000萬元", 2357050000000, "twd"),
    ("1兆217.31億元", 1021731000000, "twd"), ("12萬5千元", 125000, "twd")])
def test_compound_amounts_are_one_number(text, value, kind):
    got = _values(text)
    assert len(got) == 1 and got[0][1] == kind and abs(got[0][0] - value) < 1


@pytest.mark.parametrize("text", ["營收100億2027年展望", "募資5億 3名董事", "賺5億 20元股利", "成長5億 3%",
                                  "5000萬3億", "18億12000萬元", "1.5億2000萬", "普通股602萬6955股"])
def test_neighbouring_numbers_are_not_glued_together(text):
    assert not any(re_part in q[0] for q in le._quantities(text) for re_part in "兆億萬")


@pytest.mark.parametrize("wrong", ["18 億美元投資日本", "8,000 萬美元投資日本", "8.8 億美元投資日本", "188 億美元投資日本",
                                   "18.8 億元投資日本", "18.8 萬美元投資日本", "3,000 美元投資日本"])
def test_a_compound_source_does_not_back_its_parts_or_other_units(wrong):
    assert not _ok(wrong, TSMC)


def test_a_wrong_compound_claim_is_marked_at_the_end_of_the_amount():
    assert _ok("以 18億8000萬美元投資日本", TSMC)
    out, _ = _run("以 19億8000萬美元投資日本", TSMC)
    assert "19億8000萬美元（未核實）" in out


# ── 4. 其他核對路徑遇到複合金額不可出錯 ────────────────────────

def test_compound_amounts_mixed_with_ratio_and_target_price_do_not_break_the_audit():
    out, report = _run("以 18億8000萬美元投資日本，目標價 3,500 元，價差達 1.5 倍", TSMC)
    assert "18億8000萬美元（未核實）" not in out
    assert "3,500 元（未核實）" in out and report["failed"] == 1


def test_exact_value_helper():
    assert eu.exact("3,300", "億", le._SCALE) == 330_000_000_000
    assert eu.exact("18億8000", "萬", le._SCALE) == 1_880_000_000
    assert eu._CUR == le._ZH_CUR


# ── 5. 外審 PR #84 ─────────────────────────────────────────────

def test_review_pr84_a_compound_right_after_a_comma_is_still_one_number():
    source = {"title": "增資", "link": "https://n.example/a", "fulltext": "宣布增資，18億8000萬美元將投入日本"}
    assert _ok("18.8 億美元投入日本", source)
    assert not _ok("8,000 萬美元投入日本", source)
    assert _values("共1,218億8000萬元") == [(121880000000, "twd")]


def test_review_pr84_compound_amounts_are_ratio_operands():
    source = {"title": "投資", "link": "https://n.example/b", "fulltext": "投資18億8000萬美元，前期為9億4000萬美元。"}
    line = "投資 18億8000萬美元，相較前期 9億4000萬美元為 {} 倍"
    assert _ok(line.format(2), source)
    assert "3 倍（未核實）" in _run(line.format(3), source)[0]
    assert "2 倍（未核實）" in _run("損益 -18億8000萬美元，相較 9億4000萬美元為 2 倍", source)[0]   # 負號不算


@pytest.mark.parametrize("text, good, bad", [
    ("截至12/17，18億8000萬美元已投入日本", "18.8 億美元投入日本", "8,000 萬美元投入日本"),
    ("截至12/17,18億8000萬美元已投入日本", "18.8 億美元投入日本", "8,000 萬美元投入日本"),
    ("截至12/17，188億8000萬美元已投入日本", "188.8 億美元投入日本", "17,188.8 億美元投入日本"),
    ("截至12/17,188億8000萬美元已投入日本", "188.8 億美元投入日本", "17,188.8 億美元投入日本"),
    ("增幅 3.5，18億8000萬美元已投入日本", "18.8 億美元投入日本", "8,000 萬美元投入日本"),
    ("增幅 3.5，188億8000萬美元已投入日本", "188.8 億美元投入日本", "8,000 萬美元投入日本"),
    ("截至2026/12/17，188億8000萬美元已投入日本", "188.8 億美元投入日本", "17,188.8 億美元投入日本"),
    ("截至12/17，188億美元已投入日本", "188 億美元投入日本", "17,188 億美元投入日本")])
def test_review_pr84_a_comma_after_a_date_is_punctuation(text, good, bad):
    source = {"title": "增資", "link": "https://n.example/c", "fulltext": text}
    assert _ok(good, source)
    assert not _ok(bad, source)


def test_thousands_separators_still_work_in_half_and_full_width():
    for text in ("17,188億元", "１７，１８８億元", "17，188億元", "１７,１８８億元"):
        assert _values(text) == [(1718800000000, "twd")], text
    assert _values("1，218億8000萬元") == [(121880000000, "twd")]
    source = {"title": "投資", "link": "https://n.example/d", "fulltext": "投資1，218億8000萬元"}
    assert _ok("投資 1,218.8 億元", source) and not _ok("投資 218.8 億元", source)
    assert _values("1,218億8000萬元") == [(121880000000, "twd")]
    assert _values("949,512仟元") == [(949512000, "twd")]


@pytest.mark.parametrize("claim, shown", [
    ("截至12/17,19億8000萬美元已投入日本", "12/17,19億8000萬美元（未核實）"),
    ("截至12/17，19億8000萬美元已投入日本", "12/17，19億8000萬美元（未核實）"),
    ("截至12/17,188億9000萬美元已投入日本", "12/17,188億9000萬美元（未核實）"),
    ("已投入1，218億8000萬美元", "1，218億8000萬美元（未核實）")])
def test_review_pr84_unsupported_compounds_after_a_comma_are_visibly_marked(claim, shown):
    out, report = _run(claim, TSMC)
    assert shown in out and report["marked"] == 1


def test_marking_never_lands_inside_a_longer_number():
    out, report = _run("投資 1,200 億美元，另有 200 億日圓", {"title": "投資", "link": "https://n.example/e", "fulltext": "投資1,200億美元"})
    assert "1,200 億美元，" in out and "200 億日圓（未核實）" in out and report["marked"] == 1


def test_comma_view_keeps_positions():
    text = "截至12/17，188億、1，218億，第１，２３４名,3.5，18億"
    assert len(eu.commas(text)) == len(text)
    assert eu.commas(text) == "截至12/17、188億、1,218億、第1,234名,3.5、18億"


def test_review_pr84_slash_separated_prices_are_not_dates():
    for text in ("收盤價分別為1,200/1,300元", "收盤價分別為1，200/1，300元", "收盤價分別為900/1,300元"):
        source = {"title": "收盤", "link": "https://n.example/f", "fulltext": text}
        assert _ok("收盤價 1,300 元", source), text
        assert not _ok("收盤價 300 元", source), text


@pytest.mark.parametrize("lead", ["據報，12/17，", "據報,12/17,", "（12/17，", "第5，12/17，", "截至 2026/12/17，", "截至2026-12-17，",
                                  "據報，2026-12-17，", "截至10:30，", "12/17 10：30，", "12/17、", "１２／１７，"])
def test_review_pr84_dates_and_times_in_any_position_end_at_the_comma(lead):
    source = {"title": "增資", "link": "https://n.example/g", "fulltext": lead + "188億8000萬美元已投入日本"}
    assert _ok("188.8 億美元投入日本", source)
    assert not _ok("17,188.8 億美元投入日本", source) and not _ok("30,188.8 億美元投入日本", source)


def test_full_width_slash_prices_are_still_marked():
    """12-17 實信:「0.15／0.5 美元」查無來源時要標得出來;全形斜線轉半形後不能被當成網址跳過。"""
    for claim in ("模型價格為 0.15／0.5 美元", "模型價格為 8／40 美元"):
        out, report = _run(claim, TSMC)
        assert claim + "（未核實）" in out and report["marked"] == 1
