"""12-15 實信:三個說對的數字被標成「（未核實）」—— 來源寫法核對器讀不懂。

  * 「營收破5千億」被讀成 5 千 → 「營收突破 5,000 億元」對不上;
  * 觀測站表格表頭「單位：億元」、表內「653.3」→ 「國泰人壽累計稅後 653.3 億元」對不上;
  * 來源「人民幣7000萬元」,信裡「1 億元人民幣…再撥 7,000 萬元」→ 幣別沿用,被當成新台幣。
另「1 億元人民幣」(幣別寫在元後)原本也被當成新台幣。每條都附「X 不能替 Y 背書」的反例。
"""
import evidence_units as eu
import legacy_evidence as le

QUAKE = {"title": "甘肅強震已釀62死 陸官方撥款救災、首批物資抵災區", "link": "https://money.udn.com/money/story/5603/9939936",
         "fulltext": "大陸國家發改委緊急安排人民幣1億元（約台幣5億元）中央預算內投資。\n"
                     "中共中央組織部也從代中央管理的黨費中撥出專項資金人民幣7000萬元（約台幣3.5億元）。"}
WISTRON = {"title": "林憲銘喊AI沒有泡沫！緯創營收破5千億、台灣擴廠加碼 - Yahoo新聞", "link": "https://news.example/wistron"}
MOPS = {"title": "公告本公司暨主要子公司115年11月自結合併稅後損益", "link": "https://mops.twse.com.tw/mops/", "code": "2882",
        "summary": "1.事實發生日:115/12/14\n7.其他應敘明事項(符合證券交易法施行細則第7條第9款):\n"
                   "公告115年11月本公司暨主要子公司自結合併稅後損益\n 單位：億元\n"
                   "------11月損益------累計1-11月損益------\n公司別  稅前  稅後  稅前  稅後  EPS(元)\n"
                   "國泰金控  57.3  39.1  1,418.6  1,183.5  7.83\n國泰人壽  16.1  7.8  752.9  653.3  10.27\n"
                   "附註:本表數字 3.5 為四捨五入"}


def _run(line, *sources):
    le.reset()
    ids = "".join(le.tag(s).strip() for s in sources)
    manifest = {}
    out = le.audit(f"## 九、其他類股資訊\n**【測試｜台灣】**：{line} [來源]{ids}。\n", {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def _ok(line, *sources):
    out, report = _run(line, *sources)
    return "（未核實）" not in out and report["failed"] == 0


# ── 1. 今天的三句 ──────────────────────────────────────────────

def test_the_1215_sentences_are_backed():
    assert _ok("發改委安排 1 億元人民幣中央預算內投資，中組部再撥 7,000 萬元黨費", QUAKE)
    assert _ok("董事長林憲銘表示 AI 沒有泡沫，公司營收突破 5,000 億元並加碼台灣擴廠", WISTRON)
    assert _ok("其中國泰人壽累計稅後 653.3 億元", MOPS)


# ── 2. 複合量級 ────────────────────────────────────────────────

def test_compound_magnitudes_scale_correctly():
    assert le._quantities("營收破5千億")[0][1] == 5e11
    assert le._quantities("募資3百萬美元")[0][1] == 3e6
    assert le._quantities("淨值增加949,512千元")[0][1] == 949512e3   # 單字量級不變
    assert le._quantities("湧入5千人")[0][2] == "count"


def test_five_thousand_yi_does_not_back_other_magnitudes():
    for wrong in ("公司營收突破 5,000 萬元", "公司營收突破 5 千萬元", "公司營收突破 500 億元"):
        assert not _ok(wrong, WISTRON), wrong


# ── 3. 幣別寫在「元」之後 ──────────────────────────────────────

def test_currency_written_after_yuan_is_that_currency():
    assert le._quantities("1 億元人民幣")[0][2] == "cny"
    assert le._quantities("3 億元 美元走強")[0][2] == "twd"   # 不緊貼就不算
    assert not _ok("另撥 1 億元人民幣", {"title": "政府撥款新台幣1億元", "link": "https://n.example/a"})


def test_an_unbacked_postfix_currency_amount_is_marked_after_the_currency():
    out, _ = _run("另撥 9 億元人民幣", QUAKE)
    assert "9 億元人民幣（未核實）" in out


# ── 4. 表頭單位 ────────────────────────────────────────────────

def test_table_unit_only_applies_to_multi_column_rows_after_the_declaration():
    values = {q[0] for q in eu.table_quantities(MOPS["summary"], le._SCALE)}
    assert {"653.3", "1,183.5", "57.3"} <= values
    assert not values & {"115", "12", "14", "7", "9", "11", "3.5", "7.83", "10.27"}


def test_review_pr82_columns_with_their_own_unit_are_not_money():
    assert not _ok("國泰人壽累計稅後 10.27 億元", MOPS)          # EPS(元) 欄


def test_review_pr82_the_declaration_stops_at_the_end_of_its_table():
    tail = "\n附註：年增 12.5%，營益率 8.3%\n單位：股\n項目 本月 累計\n持股 1,234.5 2,345.6"
    src = dict(MOPS, summary=MOPS["summary"].replace("\n附註:本表數字 3.5 為四捨五入", "") + tail)
    values = {q[0] for q in eu.table_quantities(src["summary"], le._SCALE)}
    assert "653.3" in values and not values & {"12.5", "8.3", "1,234.5", "2,345.6"}
    for wrong in ("年增 12.5 億元", "持股 1,234.5 億元"):
        assert not _ok(wrong, src), wrong
    assert eu.table_quantities("單位：億元\n說明 57.3 39.1\n公司別 稅前 稅後\n國泰 1.0 2.0", le._SCALE) == []
    # 第 2 輪:還沒找到表頭就遇到下一個宣告,也要停
    shares = "單位：億元\n無資料\n單位：股\n項目 本月 累計\n持股 1,234.5 2,345.6"
    assert eu.table_quantities(shares, le._SCALE) == []
    assert not _ok("持股 1,234.5 億元", dict(MOPS, summary=shares))


def test_table_numbers_do_not_back_wrong_units_or_stray_numbers():
    for wrong in ("國泰人壽累計稅後 653.3 萬元", "子公司共 11 億元", "條文規定 7 億元", "差額 3.5 億元"):
        assert not _ok(wrong, MOPS), wrong


def test_thousand_unit_tables_and_non_money_tables():
    src = "單位：新台幣仟元\n項目 本月 累計\n營收 949,512 8,123,456"
    assert {q[1] for q in eu.table_quantities(src, le._SCALE)} == {949512e3, 8123456e3}
    assert eu.table_quantities("單位：股\n持股 1,234.5 2,345.6", le._SCALE) == []
    assert eu.table_quantities("無單位宣告 1,234.5 2,345.6", le._SCALE) == []


# ── 5. 幣別沿用 ────────────────────────────────────────────────

def _inh(text):
    return eu.inherited(text, "7,000", "萬", le._quantities)


def test_a_bare_yuan_inherits_the_foreign_currency_of_an_earlier_amount_in_the_sentence():
    assert _inh("發改委安排 1 億元人民幣，中組部再撥 7,000 萬元") == "cny"
    assert _inh("人民幣 1 億元、美元 2 億元，另撥 7,000 萬元") is None      # 兩種外幣不猜
    assert _inh("人民幣 1 億元，另撥新台幣 7,000 萬元") is None             # 寫了新台幣不猜
    assert _inh("另撥 7,000 萬元") is None


def test_review_pr82_the_currency_must_come_first_and_be_an_amount_in_the_same_sentence():
    assert _inh("公司在台投資 7,000 萬元，另宣布美元債發行計畫") is None      # 幣別在後
    assert _inh("美元債發行計畫延後，公司在台投資 7,000 萬元") is None        # 只是名詞,不是金額
    assert _inh("發改委安排 1 億元人民幣。中組部再撥 7,000 萬元") is None     # 不同句
    assert _inh("撥 1 億元人民幣，再撥 7,000 萬元；另撥 7,000 萬元") is None   # 每一處都要符合
    usd = {"title": "公司海外投資 7,000 萬美元", "link": "https://n.example/usd"}
    assert not _ok("公司在台投資 7,000 萬元，另宣布美元債發行計畫", usd)
    # 第 2 輪:元後明寫新台幣也不沿用
    assert _inh("海外投資 1 億美元，另投資 7,000 萬元新台幣") is None
    usd2 = {"title": "海外投資 1 億美元、另投資 7,000 萬美元", "link": "https://n.example/usd2"}
    assert not _ok("海外投資 1 億美元，另投資 7,000 萬元新台幣", usd2)
    # 第 3 輪:同額重複、其中一處元後明寫新台幣 → 整個不沿用
    twice = "海外投資 1 億美元，再撥 7,000 萬元。國內另投資 7,000 萬元新台幣"
    assert _inh(twice) is None
    out, _ = _run(twice, usd2)
    assert "7,000 萬元新台幣（未核實）" in out


def test_inheritance_does_not_launder_other_currencies():
    yen = {"title": "日本政府撥款7000萬日圓", "link": "https://n.example/jp"}
    assert not _ok("發改委安排 1 億元人民幣，中組部再撥 7,000 萬元黨費", yen)        # 來源是日圓
    assert not _ok("另撥 7,000 萬元黨費", QUAKE)                                     # 條目沒寫外幣:仍是新台幣
    assert not _ok("人民幣 1 億元之外，另撥新台幣 7,000 萬元", QUAKE)


# ── 6. 診斷記錄 ────────────────────────────────────────────────

def test_unsourced_diagnostics_record_field_sizes():
    _, report = _run("另撥 9 億元人民幣", QUAKE)
    cited = report["unsourced"][0]["cited"][0]
    assert cited.startswith("N1:甘肅強震") and f"/{len(QUAKE['fulltext'])} 字" in cited
    assert eu.describe("N9", None) == "N9:(未登錄)"
