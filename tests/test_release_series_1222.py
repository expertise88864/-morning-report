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
])
def test_export_orders_only_take_an_exact_single_month(title, excerpt, expected):
    got = rs.read(_row(title, "2026-11-20", excerpt))
    assert [v for _, _, v in got] == ([] if expected is None else [expected])


@pytest.mark.parametrize("title,value", [
    ("美國非農爆冷！11月就業意外減少6千人 Fed升息路徑添變數", -0.6),
    ("非農意外減少！美國11月就業減少6000人", -0.6),
    ("美非農經濟仍強韌！11月新增就業16.5萬人遠超預期", None),   # 同句有「預期」:寧可不收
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
    le.reset()


def test_prompt_hook_and_failure_never_break_the_report(monkeypatch):
    text = runtime.legacy({"NEWS_MEMORY": BROKERS}, [TODAY], sanitize=str)
    assert "11月 14.02" in text
    monkeypatch.setattr(rs, "lines", lambda *a: 1 / 0)
    assert rs.prompt_block([TODAY], BROKERS) == ""
