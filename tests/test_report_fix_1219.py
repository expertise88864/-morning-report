"""12-19 實信:美光「上季營收 636 億美元」數字正確,但撰稿模型引用的兩則新聞都沒寫營收,
真正的出處是當天另一則鉅亨新聞,品質告警「查其他新聞」。

使用者選「自動補上正確來源」:有量級的金額/數量只在別則新聞找得到、且那則提到這一條的主體時,
把那則補成這一條的來源連結,重新核對。
"""
import pytest

import evidence_autocite
import legacy_evidence as le

# 12-19 正式晨報引用的兩則(盤後、HBM 售罄),都沒有營收數字
CLOSE = {"title": "〈美股盤後〉科技股領軍連3紅！道瓊飆逾600點 那指週漲5.5% 美光重摔逾6%",
         "link": "https://news.cnyes.com/news/id/6698439",
         "excerpt": "道瓊勁揚逾 600 點，那指大漲近 2%，標普上漲近 1.5%。記憶體族群遭遇沉重賣壓，美光重挫逾 6%。"}
HBM = {"title": "美光明年HBM賣光了！股價為何還跌？華爾街盯上2028年", "link": "https://news.cnyes.com/news/id/6698709",
       "excerpt": "美光(MU-US)執行長透露，公司直到2027年底的高頻寬記憶體(HBM)已全數售罄。"}
# 真正的出處(當天另一則)
EARNINGS = {"title": "美光財報後一度崩跌近10% 為何反而是AI產業好兆頭？", "link": "https://news.cnyes.com/news/id/6698921",
            "excerpt": "截至 12 月 3 日止的 2027 會計年度第一季，美光營收年增 366% 至創紀錄的 636 億美元，"
                       "每股盈餘年增 737% 至 39.93 美元。"}
# 同樣寫 636 億美元,但講的是別家公司
OTHER = {"title": "某雲端業者資本支出636億美元", "link": "https://news.example/other",
         "excerpt": "某雲端業者（ABCD-US）宣布明年資本支出 636 億美元。"}

LINE = "美光（MU，全球第三大 DRAM 廠）上季營收 636 億美元、年增 366%，同一場法說透露 2027 年底前 HBM 已售罄"


def _run(line, cited, others=()):
    """`cited` 是撰稿模型引用的新聞,`others` 是同一份提示詞裡登錄、但沒被引用的新聞。"""
    le.reset()
    ids = "".join(le.tag(s).strip() for s in cited)
    for s in others:
        le.tag(s)
    manifest = {}
    out = le.audit(f"## 七、昨夜三大\n- **美光財報創高**：{line} [鉅亨美股]{ids}\n", {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def test_todays_block_gets_the_right_source_and_passes():
    out, report = _run(LINE, [CLOSE, HBM], [EARNINGS])
    assert report["failed"] == 0 and report["autocited"] == 1
    assert "](https://news.cnyes.com/news/id/6698921)" in out   # 補上的新聞轉成可點的連結
    assert "](https://news.cnyes.com/news/id/6698439)" in out and "](https://news.cnyes.com/news/id/6698709)" in out
    assert "（未核實）" not in out and "[N" not in out


def test_an_article_about_another_company_is_not_added():
    out, report = _run(LINE, [CLOSE, HBM], [OTHER])
    assert report["autocited"] == 0 and report["failed"] == 1
    assert "news.example/other" not in out


def test_a_correctly_cited_block_is_unchanged():
    out, report = _run(LINE, [EARNINGS], [OTHER])
    assert report["failed"] == 0 and report["autocited"] == 0
    assert out.count("](http") == 1


def test_a_percentage_alone_does_not_pull_in_an_article():
    """漲跌幅太容易撞數字:只有百分比對得上時不補(補上的新聞仍可替同一條的百分比背書,見第一條)。"""
    out, report = _run("美光（MU，全球第三大 DRAM 廠）年增 366%", [CLOSE], [EARNINGS])
    assert report["autocited"] == 0 and report["failed"] == 1


def test_a_price_without_magnitude_does_not_pull_in_an_article():
    """12-19 重播:台積電「區間 2,105.29 至 2,155.39 元」在 0.5% 誤差內撞到處置股新聞的數字。"""
    source = {"title": "台積電處置新規", "link": "https://news.example/tsmc", "excerpt": "台積電(2330)股價 2,150 元。"}
    out, report = _run("台積電（2330，晶圓代工龍頭）區間 2,155.39 元", [CLOSE], [source])
    assert report["autocited"] == 0 and "news.example/tsmc" not in out


def test_a_number_found_nowhere_is_still_marked():
    out, report = _run("美光（MU，全球第三大 DRAM 廠）上季營收 999 億美元", [CLOSE, HBM], [EARNINGS])
    assert "999 億美元（未核實）" in out and report["autocited"] == 0


def test_entities_and_mentions():
    assert evidence_autocite.entities("- **x**：美光（MU，全球第三大）與台積電（2330，晶圓代工）") == [("美光", "MU")]   # 只認開頭的主體
    assert evidence_autocite.entities("【金融｜台灣】中信金（2891，民營金控）：") == [("中信金", "2891")]
    assert evidence_autocite.mentions("台積電宣布赴美投資", [("與台積電", "9999")])   # 名稱前面黏著「與」也認得
    assert not evidence_autocite.mentions("積電", [("與台積電", "9999")])
    assert evidence_autocite.mentions("美光(MU-US)周四宣布", [("Micron", "MU")])
    assert not evidence_autocite.mentions("MUSK 與 EMU 都不是", [("Micron", "MU")])


def test_source_tags_and_acronyms_are_not_subjects():
    """12-19 重播:「（CNBC）」「（MOPS）」「人工智慧（AI）」都被當成主體,任何提到 CNBC 的新聞都會被補上。"""
    assert evidence_autocite.entities("也傳出大規模異常（CNBC）。輝達宣布") == []
    assert evidence_autocite.entities("**外溢**：帶動封測廠（OSAT）與人工智慧（AI）") == []
    assert evidence_autocite.entities("明年（2027）資本支出") == []
    assert evidence_autocite.entities("一段很長很長的開場白" * 5 + "，鴻海（2317，代工）") == []   # 句中順帶提到的不算


def test_a_year_in_the_article_is_not_the_ticker():
    """中鋼代號 2002:新聞裡的「2002年」不算提到中鋼。"""
    assert not evidence_autocite.mentions("鋼價創 2002年以來新高", [("某鋼廠", "2002")])
    assert evidence_autocite.mentions("中鋼(2002)公布營收", [("某鋼廠", "2002")])


def test_review_pr86_a_numeric_ticker_inside_an_amount_is_not_a_mention():
    """外審 PR #86 P1:主體是台積電（2330），數字「2330 億元」不能讓寫著「營收 2330 億元」的別家新聞被補上。"""
    other = {"title": "某公司營收創高", "link": "https://news.example/x", "excerpt": "某公司今年營收 2330 億元。"}
    out, report = _run("台積電（2330，晶圓代工）海外投資 2330 億元", [CLOSE], [other])
    assert report["autocited"] == 0 and "news.example/x" not in out
    assert evidence_autocite.mentions("台積電(2330-TW)宣布", [("某某某", "2330")])
    assert evidence_autocite.mentions("鴻海（2317）表示", [("某某某", "2317")])


def test_review_pr86_a_ratio_that_becomes_supported_is_not_marked():
    """外審 PR #86 P2:補上的新聞讓「2 倍」算得出來時,不能還留著「2 倍（未核實）」。"""
    cited = {"title": "雲端公司去年營收", "link": "https://news.example/a", "excerpt": "雲端公司去年同期營收 50 億美元。"}
    extra = {"title": "雲端公司營收創高", "link": "https://news.example/b", "excerpt": "雲端公司（ABCD-US）本季營收 100 億美元。"}
    out, report = _run("雲端公司（ABCD，雲端業者）本季營收 100 億美元，是去年同期 50 億美元的 2 倍", [cited], [extra])
    assert report["autocited"] == 1 and report["failed"] == 0
    assert "（未核實）" not in out and not report.get("unsourced")


def test_review_pr86_a_headcount_is_not_sourced_from_shipments():
    """外審 PR #86 P2:「18.1 萬人」不能由同一家公司的「18.1 萬台」補來源。"""
    shipments = {"title": "美光出貨", "link": "https://news.example/s", "excerpt": "美光(MU-US)上季出貨 18.1 萬台。"}
    out, report = _run("美光（MU，記憶體廠）員工 18.1 萬人", [CLOSE], [shipments])
    assert report["autocited"] == 0 and "news.example/s" not in out


def test_review_pr86_r2_a_parenthesized_decimal_is_not_a_ticker():
    """外審 PR #86 第 2 輪:「（2330.5 億元）」不是台積電的代號。"""
    other = {"title": "某公司營收", "link": "https://news.example/y", "excerpt": "某公司營收（2330.5 億元）創高。"}
    out, report = _run("台積電（2330，晶圓代工）海外投資 2330 億元", [CLOSE], [other])
    assert report["autocited"] == 0 and "news.example/y" not in out
    assert evidence_autocite.mentions("台積電(2330.TW)", [("某某某", "2330")])


def test_review_pr86_r2_an_added_article_does_not_back_a_different_count_unit():
    """外審 PR #86 第 2 輪:營收對上而補上的新聞,不能讓「18.1 萬台」替「18.1 萬人」背書。"""
    other = {"title": "美光財報", "link": "https://news.example/z", "excerpt": "美光(MU-US)營收 636 億美元，出貨 18.1 萬台。"}
    out, report = _run("美光（MU，記憶體廠）營收 636 億美元，員工 18.1 萬人", [CLOSE], [other])
    assert report["autocited"] == 1 and report["failed"] == 1
    assert "18.1萬人" in report["examples"][0]


def test_review_pr86_r3_an_added_article_does_not_back_a_ratio_with_another_count_unit():
    """外審 PR #86 第 3 輪:補上的新聞的「20 萬台」不能拿來算「20 萬人是去年 10 萬人的 2 倍」。"""
    cited = {"title": "美光員工", "link": "https://news.example/c", "excerpt": "美光去年員工 10 萬人。"}
    other = {"title": "美光財報", "link": "https://news.example/d", "excerpt": "美光(MU-US)營收 636 億美元，出貨 20 萬台。"}
    out, report = _run("美光（MU，記憶體廠）營收 636 億美元，員工 20 萬人，是去年 10 萬人的 2 倍", [cited], [other])
    assert report["autocited"] == 1 and report["failed"] == 1
    assert "2 倍（未核實）" in out


def test_review_pr86_r4_a_unitless_number_is_backed_by_an_added_headcount():
    """外審 PR #86 第 4 輪:沒寫單位的「18.1 萬」照 12-18 規則可由補上新聞的「18.1萬人」背書。"""
    other = {"title": "美光員工", "link": "https://news.example/e", "excerpt": "美光(MU-US)全球員工 18.1萬人。"}
    out, report = _run("美光（MU，記憶體廠）員工人數 18.1 萬", [CLOSE], [other])
    assert report["autocited"] == 1 and report["failed"] == 0 and "（未核實）" not in out


def test_review_pr86_r4_strict_counts_follow_the_operand_rule():
    """外審 PR #86 第 4 輪:補上新聞的「20 million users」不能讓「2000 萬」成為金額倍數的運算元。"""
    users = evidence_autocite.strict(le._quantities("20 million users"))
    bare = ("2000", 2e7, "amt", "萬", "")
    assert le._supported(bare, users) and not le._supported(bare, users, headcount=False)
    people, units = evidence_autocite.strict(le._quantities("18.1萬人")), evidence_autocite.strict(le._quantities("18.1萬台"))
    claim = le._quantities("18.1 萬人")[0]
    assert le._supported(claim, people) and not le._supported(claim, units)


def test_review_pr87_names_are_not_matched_by_their_tail():
    """Gemini 試審:英文名截成字尾(Broadcom→com)、中文名截成後段(超微半導體→半導體)都會撞到別家公司的新聞。"""
    m = evidence_autocite.mentions
    assert not m("新聞網址 example.com 報導", [("Broadcom", "AVGO")])
    assert not m("Micronesia 觀光", [("Micron", "MUU")])
    assert m("Broadcom 公布財報", [("Broadcom", "AVGO")])
    assert not m("半導體類股走強", [("超微半導體", "9999")])
    assert m("超微半導體公布財報", [("超微半導體", "9999")])
    assert not m("ADR 溢價擴大", [("台積電ADR", "TSMQ")])
    assert m("台積電宣布擴產", [("輝達與台積電", "9999")])   # 連接詞後面那段仍認得
    assert m("台積電宣布擴產", [("台積電、聯電", "9999")]) is False   # 「、」後面是聯電,不是台積電
    assert m("聯電宣布擴產", [("台積電、聯電", "9999")])


def test_review_pr87_one_or_two_letter_tickers_need_ticker_form():
    """Gemini 試審:「C」「F」單獨出現(Type-C、F-16)不是提到花旗、福特。"""
    m = evidence_autocite.mentions
    assert not m("新 iPhone 改用 Type-C 接頭", [("花旗", "C")])
    assert not m("F-16 戰機交機", [("福特", "F")])
    assert m("花旗(C-US)上調評等", [("某某", "C")])
    assert m("Citigroup (NYSE: C) said", [("某某", "C")])
    assert m("美光（MU）財報", [("某某", "MU")])
    assert not m("MU 值為 3", [("某某", "MU")])
    assert m("NVDA 大漲", [("某某", "NVDA")])   # 三個字母以上照舊


def test_review_pr87_added_source_goes_after_a_known_citation():
    """Gemini 試審:接在不明編號「[CNBC][N99]」後面,補上的新聞會被標成 CNBC;要接在登錄過的編號後面。"""
    block = "- 美光（MU，記憶體）上季營收 636 億美元[鉅亨][N1],另見[CNBC][N99]。"
    claims = [("636", 636.0, "usd", "億", "美元")]
    sources = {"N1": [], "N2": [("636", 636.0, "usd", "億", "美元")]}
    out, added = evidence_autocite.add(block, claims, sources, lambda i: "美光（MU）營收 636 億美元",
                                       lambda c, qs: any(q[1] == c[1] for q in qs), le._ID)
    assert added == ["N2"]
    assert "[N1][N2]" in out and "[N99][N2]" not in out
    out, added = evidence_autocite.add("- 美光（MU，記憶體）營收 636 億美元[CNBC][N99]。", claims, sources,
                                       lambda i: "美光（MU）營收 636 億美元",
                                       lambda c, qs: any(q[1] == c[1] for q in qs), le._ID)
    assert added == [] and "[N2]" not in out


@pytest.mark.parametrize("name, word", [("東和鋼鐵", "鋼鐵"), ("大和證券", "證券"), ("長和集團", "集團"),
                                        ("第一共和銀行", "銀行"), ("和泰車", "泰車")])
def test_review_pr88_he_inside_a_company_name_is_not_a_joiner(name, word):
    """外審 PR #88:「和」常是公司名稱的一部分,不可切成「鋼鐵」「證券」這類泛稱去撞別家的新聞。"""
    assert not evidence_autocite.mentions(f"{word}類股今日走強", [(name, "9999")])
    assert evidence_autocite.mentions(f"{name}公布營收", [(name, "9999")])
