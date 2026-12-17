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

@pytest.mark.parametrize("text", ["數位人民幣 2025 年", "台幣 12 月貶值", "台幣 17 日收在低點", "美元 10 年期公債"])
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
    ("1兆217.31億元", 1021731000000, "twd"), ("12萬5千元", 125000, "twd"), ("1萬1261人", 11261, "count")])
def test_compound_amounts_are_one_number(text, value, kind):
    got = _values(text)
    assert len(got) == 1 and got[0][1] == kind and abs(got[0][0] - value) < 1


@pytest.mark.parametrize("text", ["營收100億2027年展望", "募資5億 3名董事", "賺5億 20元股利", "成長5億 3%",
                                  "5000萬3億", "18億12000萬元", "1.5億2000萬"])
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


# ── 4. 「逾 18 億」對 18.8 億 ──────────────────────────────────

@pytest.mark.parametrize("line", ["逾 18 億美元投資日本", "超過 18 億美元投資日本", "總額突破 703 億美元", "規模突破 1 兆元"])
def test_truncated_lower_bounds_are_backed(line):
    assert _ok(line, TSMC, AUM)


@pytest.mark.parametrize("line", ["逾 17 億美元投資日本", "逾 20 億美元投資日本", "未逾 18 億美元投資日本", "約 18 億美元投資日本",
                                  "逾 18 億美元，其中 18 億美元投資日本", "逾 18 億日圓投資日本"])
def test_other_wordings_do_not_get_the_truncation_allowance(line):
    assert not _ok(line, TSMC)


def test_value_and_floor_helpers():
    assert eu.value("3,300", "億", le._SCALE) == 3.3e11
    assert eu.value("18億8000", "萬", le._SCALE) == 1.88e9
    assert eu.floors(("18.8", 1.88e9, "usd", "億", "美元"), 1.885e9, le._SCALE)
    assert not eu.floors(("18.8", 1.88e9, "usd", "億", "美元"), 1.89e9, le._SCALE)
