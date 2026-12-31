"""數據「比平常差多少」與期貨押的聯準會機率(2026-12-31 使用者同意)。"""
import datetime as dt

import call_ledger
import data_watch as dw
import fed_odds
import market_table
import reaction_table

TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2027, 1, 9, 6, 10, tzinfo=TPE)
JOBS = {"c": "Non-Farm Employment Change", "at": "2027-01-08T21:30:00+08:00", "f": "80K", "p": "165K"}


class _Reply:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


def _csv(values: list, last: str = "2026-12-01") -> str:
    year, month = int(last[:4]), int(last[5:7])
    days = []
    for _ in values:
        days.append(f"{year}-{month:02d}-01")
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    return "d,v\n" + "\n".join(f"{d},{v}" for d, v in zip(reversed(days), values)) + "\n"


def _said(values: list, event: dict = JOBS, last: str = "2026-12-01") -> str:
    return dw.results({}, {"data_watch": [event]}, NOW, lambda url, **_: _Reply(_csv(values, last)))[0]["text"]


def test_the_gap_is_compared_with_the_usual_monthly_change():
    calm = [100 + (i % 2) * 20 for i in range(20)]            # 平常每月差 2 萬
    text = _said([*calm, 165, -6])
    assert "-0.6 萬人，低於預期的 8 萬人（前值 16.5 萬人）" in text
    assert "和預期差 8.6 萬人，這一項近兩年每期平均變動" in text and "差距很大" in text and "前一期由" not in text
    wild = [100 + (i % 2) * 200 for i in range(20)]           # 平常每月差 20 萬:同樣的差距不算大
    assert "差距不算大" in _said([*wild, 165, -6])


def test_the_revision_of_the_previous_month_is_written():
    assert "前一期由 16.5 下修為 14.4 萬人。" in _said([*[100, 120] * 10, 144, 80])


def test_nothing_is_said_without_enough_history_or_a_gap():
    assert "平均變動" not in _said([100, 165, -6])                       # 期數太少
    assert "平均變動" not in _said([*[100, 120] * 10, 165, 80])          # 符合預期
    assert "平均變動" not in _said([*[100, 120] * 10, 165, -6], {**JOBS, "f": ""})
    assert "還沒更新" in _said([*[100, 120] * 10, 165, -6], last="2026-11-01")


def test_percent_gaps_are_percentage_points():
    text = _said([*[0.1, 0.3] * 10, 0.2, 0.5], {**JOBS, "c": "Core CPI m/m", "f": "0.2%", "p": "0.2%"})
    assert "和預期差 0.3 個百分點" in text and "差距偏大" in text


# ---------- 期貨 ----------

def _futures(hike: float) -> dict:
    """1/27 會議押 `hike` 碼、之後不動;會議前 4.00%。"""
    after = 4.0 + 0.25 * hike
    jan = (4.0 * 27 + after * 4) / 31
    days = [f"2026-12-{d}" for d in (28, 29, 30)]
    return {f"ZQ{k}": [(d, 100 - v) for d in days] for k, v in {"2027-01": jan, "2027-02": after, "2027-03": after, "2027-04": after, "2027-05": after}.items()}


def test_the_odds_come_from_the_same_download():
    keys = fed_odds.symbols(dt.date(2026, 12, 31))
    assert list(keys) == ["ZQ2026-12", "ZQ2027-01", "ZQ2027-02", "ZQ2027-03", "ZQ2027-04"] and keys["ZQ2027-01"] == "ZQF27.CBT"
    assert not set(keys) & {k for _, rows in market_table.GROUPS for _, k, *_ in rows}


def test_the_odds_are_noted_and_remembered():
    rows = fed_odds.path(_futures(0.84))
    assert {r["meeting"] for r in rows} == {"2027-01-27", "2027-03-17"} and abs(rows[0]["bp"] - 21) < 0.2
    note = reaction_table.prompt_note({"MARKET_HISTORY": _futures(0.84)})
    assert "聯準會 1/27 會議,期貨押:12/28 升一碼約 84%、12/29 升一碼約 84%、12/30 升一碼約 84%" in note
    said = call_ledger.said({"MARKET_HISTORY": _futures(0.84)}, "標題", [], NOW)
    assert [r["day"] for r in said["fed_odds"]] == ["2026-12-30"] * 2


def test_missing_futures_leave_everything_else_alone():
    assert fed_odds.path({}) == [] and fed_odds.prompt_note(None) == "" and fed_odds.record({}) == []
    broken = _futures(0.84)
    broken.pop("ZQ2027-02"), broken.pop("ZQ2027-03")
    assert fed_odds.path(broken) == [] or all(abs(r["bp"]) < 60 for r in fed_odds.path(broken))


# ---------- 寫過的數字:只記錄 ----------

LETTERS = [(dt.date(2026, 12, 19), ["台積電宣布投資 226 億美元在德州新建 2 奈米廠，並獲蘋果與 AMD 公開支持，德州州長出席記者會。"]),
           (dt.date(2026, 12, 20), ["加權指數收盤 38,040 點，三大法人買超 226 億元，外資連三日買超台積電與聯發科，成交值放大。"])]


def test_the_same_numbers_again_are_logged_as_repeats():
    import same_facts
    old = "台積電德州布拉索斯郡 2 奈米新廠資本支出約 226 億美元，蘋果與 AMD 先前已公開支持這項投資。[鉅亨][N3]"
    assert [(r["day"], r["new"]) for r in same_facts.find(LETTERS, same_facts.paragraphs(old))] == [("2026-12-19", [])]
    more = old.replace("支持這項投資。", "支持這項投資，預計 2031 年量產。")
    assert same_facts.find(LETTERS, same_facts.paragraphs(more))[0]["new"] == ["2031", "量產"]


def test_market_numbers_and_stock_codes_are_not_repeats():
    import same_facts
    assert same_facts.paragraphs("期貨市場對 1 月升息 1 碼的機率在紀要公布後仍維持 85%，顯示多數已經提前消化完畢。") == []
    assert same_facts._facts("南亞科（2408，台灣 DRAM 廠）")[0] == set()


def test_the_log_never_stops_the_letter(capsys):
    import same_facts
    assert same_facts.note(None, "") == {} and same_facts.note([("壞掉",)], "x" * 40 + " 226 億美元") == {}
    assert "same-facts" in capsys.readouterr().err
