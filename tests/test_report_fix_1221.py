"""12-21 實信:撰稿寫「台北市由 7,000 萬元提高至 8,000 萬元」,引用的自由時報其實有這幾個數字,
但寫成國字「七千萬元」「八千萬元」,核對對不上,三個數字被標「未核實」。

來源那一側把國字金額換成阿拉伯數字再抽數字;報告本文不轉,成語與概數不轉。
"""
import pytest

import evidence_units
import legacy_evidence as le

# 12-21 正式晨報引用的 N30(節錄,原文照抄)
LTN = {"title": "豪宅令鬆綁 中、高價住宅買氣看旺", "link": "https://ec.ltn.com.tw/article/paper/1783005",
       "excerpt": "〔記者徐義平／台北報導〕央行逾十二年來罕見調高高價住宅（豪宅）限貸門檻，全數上調一千萬元。"
                  "永慶房屋研展中心副理陳金萍指出，此次央行調高高價住宅（豪宅）認定標準，自十二月十八日起，"
                  "台北市由七千萬元提高至八千萬元、新北市由六千萬元提高至七千萬元，其他地區則由四千萬元提高至五千萬元，"
                  "高價住宅貸款成數也由三成提高至四成。"}
LINE = ("**【房市政策｜台灣】高價住宅限貸門檻**：央行 12 月 18 日起調高豪宅認定標準，台北市由 7,000 萬元"
        "提高至 8,000 萬元、新北市由 6,000 萬元提高至 7,000 萬元")


def _run(line, cited):
    le.reset()
    ids = "".join(le.tag(s).strip() for s in cited)
    manifest = {}
    out = le.audit(f"## 九、其他類股\n- {line} [自由時報]{ids}\n", {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def test_amounts_written_in_chinese_numerals_back_the_report():
    out, stats = _run(LINE, [LTN])
    assert le.MARK not in out
    assert stats["failed"] == 0 and stats["marked"] == 0


def test_a_number_the_article_does_not_have_is_still_marked():
    out, stats = _run(LINE.replace("8,000 萬元", "9,000 萬元"), [LTN])
    assert "9,000 萬元" + le.MARK in out and out.count(le.MARK) == 1
    assert stats["failed"] == 1 and stats["marked"] == 1


@pytest.mark.parametrize("text,expected", [
    ("台北市由七千萬元提高至八千萬元", "台北市由7000萬元提高至8000萬元"),
    ("七千萬至八千萬元有七十七件", "7000萬至8000萬元有七十七件"),
    ("全數上調一千萬元", "全數上調1000萬元"),
    ("一億兩千萬元", "1億2000萬元"),
    ("一千零五萬", "1005萬"),
    ("二十一萬", "21萬"),
    ("三十億美元", "30億美元"),
    ("兩萬人", "2萬人"),
])
def test_chinese_numeral_amounts_become_digits(text, expected):
    assert evidence_units.cjk_amounts(text) == expected


@pytest.mark.parametrize("text", ["千萬不要", "百萬富翁", "十萬火急", "萬一", "第一季營收", "十二月十八日起",
                                  "九成", "四五千萬元", "七十七件"])
def test_idioms_ranges_and_non_amounts_are_left_alone(text):
    assert evidence_units.cjk_amounts(text) == text


def test_only_the_source_side_is_converted():
    """報告本文寫國字時不轉:多核對一個標不回原文位置的數字,比漏核更糟。"""
    assert le._quantities("台北市由七千萬元提高") == []
