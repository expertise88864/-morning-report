"""定期公布的數據附上前幾期(2026-12-22 實信:證券商單月獲利 274→188→75→14 億,信裡卻寫「維持高檔」)。"""
import pytest

import legacy_evidence as le
import news_research_runtime as runtime
import release_series as rs


def _row(title, day, excerpt=""):
    return {"title": title, "excerpt": excerpt, "published_at": f"{day}T06:00:00+00:00", "source": "x"}


BROKERS = [
    _row("全體證券商115年8月稅後淨利274.22億元，累計稅後淨利1,824.73億元", "2026-09-22"),
    _row("全體證券商115年9月稅後淨利187.81億元，累計稅後淨利2,012.54億元", "2026-10-22"),
    _row("全體證券商115年10月稅後淨利75.2億元，累計稅後淨利2,087.74億元", "2026-11-19"),
]
TODAY = _row("全體證券商115年11月稅後淨利14.02億元，累計稅後淨利2,101.76億元", "2026-12-21")


@pytest.fixture(autouse=True)
def _clean():
    rs.reset()
    yield
    rs.reset()


def test_monthly_collapse_is_laid_out_for_the_model():
    block = rs.prompt_block([TODAY], BROKERS)
    assert "8月 274.22 → 9月 187.81 → 10月 75.2 → 11月 14.02" in block
    assert "方向" in block


def test_gap_stops_the_chain_and_no_history_means_no_line():
    assert rs.lines([TODAY], BROKERS[:2]) == []            # 缺 10 月:不跳接
    assert "10月 75.2 → 11月 14.02" in rs.lines([TODAY], BROKERS[2:])[0]
    assert rs.prompt_block([TODAY], []) == "" and rs.prompt_block([], BROKERS) == ""


def test_old_release_is_not_repeated_after_a_few_days():
    recap = _row("回顧:全體證券商115年11月稅後淨利14.02億元", "2026-12-28")
    assert rs.lines([recap], BROKERS + [TODAY]) == []
    assert rs.lines([_row(TODAY["title"], "2026-12-22")], BROKERS + [TODAY])


@pytest.mark.parametrize("title,excerpt,expected", [
    ("〈外銷訂單〉21紅！10月外銷訂單1238億美元 續創單月新高",
     "10 月外銷訂單金額一舉衝上 1238.2 億美元。累計今年 1 至 10 月外銷訂單達 9430.2 億美元", 1238.2),
    ("外銷訂單連19紅", "經濟部公布10月外銷訂單統計，單月接單金額豪取1029.6億美元，較上月增加50.2億美元", 1029.6),
    ("10月外銷訂單突破1,000億美元", "", None),
    ("10月外銷訂單預估1,200億美元", "", None),
    ("前10月外銷訂單9,430億美元", "", None),
    # 外審 PR #97:預測寫在數字後面、變動量、別的年份、當月
    ("10月外銷訂單1,200億美元（預估）", "", None),
    ("10月外銷訂單1,200億美元為市場預期", "", None),
    ("10月外銷訂單1,200億美元，為市場預期", "", None),
    ("經濟部估10月外銷訂單達600億美元", "", None),
    ("10月外銷訂單年增100.5億美元，達600億美元", "", None),
    ("10月外銷訂單月增50.2億美元", "", None),
    ("較去年10月外銷訂單522.7億美元成長", "", None),
    ("2025年10月外銷訂單522.7億美元", "", None),
    ("11月外銷訂單529.2億美元", "", None),
    ("去年台灣10月外銷訂單522.7億美元", "", None),
    ("去年同期，10月外銷訂單522.7億美元", "", None),
    ("外銷訂單較去年成長，10月外銷訂單650億美元", "", 650.0),
])
def test_export_orders_only_take_an_exact_single_month(title, excerpt, expected):
    got = rs.read(_row(title, "2026-11-20", excerpt))
    assert [v for _, _, v in got] == ([] if expected is None else [expected])


@pytest.mark.parametrize("title,value", [
    ("美國非農爆冷！11月就業意外減少6千人 Fed升息路徑添變數", -0.6),
    ("非農意外減少！美國11月就業減少6000人", -0.6),
    ("美非農經濟仍強韌！11月非農新增就業16.5萬人", 16.5),
    ("美非農經濟仍強韌！11月非農新增就業16.5萬人遠超預期", None),   # 同一子句有「預期」:寧可不收
    ("美國11月非農就業較上月減少6萬人", None),
    ("2025年美國11月非農新增就業15萬人", None),
    ("非農前瞻：美國11月製造業就業減少2.1萬人", None),
    ("美國11月就業增加7.6萬人，這份小非農（ADP）數據不等於非農", None),
    ("美國11月小非農增加7.6萬人", None),
])
def test_payroll_sign_unit_and_adp(title, value):
    assert [v for _, _, v in rs.read(_row(title, "2026-12-05"))] == ([] if value is None else [value])


def test_disagreeing_reports_drop_that_period():
    rows = [_row("美國上周初領失業金人數降至18.1萬人", "2026-12-17"), _row("美國初領失業金人數降至20.6萬人", "2026-12-17")]
    assert rs.collect(rows) == {}
    assert list(rs.collect(rows + rows[:1])["美國初領失業金人數"].values()) == [18.1]


def test_january_reads_last_december():
    (_, period, _), = rs.read(_row("全體證券商115年12月稅後淨利20億元", "2027-01-20"))
    assert period == (2026, 12)


def test_prior_periods_count_as_evidence_only_when_listed():
    le.reset()
    news = [{"title": TODAY["title"], "link": "https://example.com/1", "published": "2026-12-21"}]
    tag = le.tag(news[0]).strip()
    claim = f"- 證券商單月稅後淨利由 75.2 億元降到 14.02 億元 [證交所]{tag}"
    assert any("75.2" in p for p in le._check(claim, []))
    rs.prompt_block([TODAY], BROKERS)
    assert le._check(claim, []) == []
    assert any("75.2" in p for p in le._check(claim.replace("證券商", "某公司"), []))   # 沒提到該指標的條目不適用
    rs._FACTS["外資集中市場單週買賣超"] = [350.0]
    assert "350" not in rs.facts("某公司：外資報告估資本支出 350 億元") and all(
        "350" in rs.facts(f"外資{w}賣超 350 億元") for w in ("上週", "上周", "12/14 當週", "前周"))
    le.reset()


def test_prompt_hook_and_failure_never_break_the_report(monkeypatch):
    text = runtime.legacy({"NEWS_MEMORY": BROKERS}, [TODAY], sanitize=str)
    assert "11月 14.02" in text
    monkeypatch.setattr(rs, "lines", lambda *a: 1 / 0)
    assert rs.prompt_block([TODAY], BROKERS) == ""


def test_change_from_last_week_is_not_the_level():
    assert rs.read(_row("美國上週初領失業金人數增加1.5萬人至22.3萬人", "2026-12-17")) == []


def test_adp_in_the_body_is_not_the_official_payroll():
    row = _row("美股盤前：就業數據偏冷，週五非農成焦點", "2026-12-03", "俗稱「小非農」的美國11月ADP民間就業增加7.6萬人。市場關注週五官方非農報告。")
    assert rs.read(row) == []
    parts = _row("美非農遠超預期", "2026-12-05", "分項來看11月製造業就業減少2.1萬人。11月民間部門就業新增14萬人。")
    assert rs.read(parts) == []


def test_four_week_average_does_not_mix_with_the_weekly_claims():
    row = _row("美國上週初領失業金人數降至18.1萬人", "2026-12-18", "初領失業金4週移動平均為20.2萬人。")
    assert [v for _, _, v in rs.read(row)] == [18.1]


def test_weekly_claims_recap_before_the_next_release_is_not_a_new_period():
    archive = [_row("美國初領失業金人數20.6萬人", "2026-12-11"), _row("美國初領失業金人數降至18.1萬人", "2026-12-18")]
    recap = _row("美國初領失業金人數降至18.1萬人 債市評估降息節奏", "2026-12-21")
    assert rs.lines([recap], archive) == []                       # 週四晚上才公布新的一期
    assert "18.1" in rs.lines([archive[1]], archive[:1])[0]
    out = rs.lines([_row("美國初領失業金人數升至20.5萬人", "2026-12-25")], archive + [recap])
    assert out[0].endswith("20.5") and out[0].count("→") == 2


def test_thanksgiving_claims_come_out_on_wednesday():
    before = _row("美國初領失業金人數21.3萬人", "2026-11-20")
    early = {**_row("美國初領失業金人數22.5萬人", ""), "published_at": "2026-11-25T21:30:00+00:00"}   # 台北週四清晨
    assert rs.lines([early], [before])[0].endswith("22.5")
    after = _row("美國初領失業金人數升至23萬人", "2026-12-04")
    assert rs.lines([after], [before, early])[0].count("→") == 2


def test_other_years_are_told_apart():
    assert rs.read(_row("全體證券商114年11月稅後淨利120.5億元", "2026-12-21")) == []
    (_, period, _), = rs.read(_row("去年12月外銷訂單700億美元", "2027-01-20"))
    assert period == (2026, 12)


def test_live_articles_are_read_from_the_full_text():
    item = {"title": "外銷訂單連19紅", "summary": "外銷訂單連19紅 經濟日報", "published_at": "2026-11-20T06:00:00+00:00",
            "fulltext": "經濟部公布10月外銷訂單統計，單月接單金額豪取1029.6億美元，較上月增加50.2億美元"}
    assert [v for _, _, v in rs.read(item)] == [1029.6]


def test_an_earlier_wrong_report_does_not_make_the_real_release_old_news():
    wrong = _row("全體證券商115年11月稅後淨利99億元", "2026-12-02")
    seen: dict = {}
    rs.collect([wrong, TODAY, _row(TODAY["title"], "2026-12-22")], seen)
    assert seen["全體證券商單月稅後淨利", (2026, 11)].isoformat() == "2026-12-21"
