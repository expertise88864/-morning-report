"""新聞配圖的試行(2026-12-28 使用者同意先記錄一週):只核對、只記錄,信裡看不到。例子的新聞是虛構的。"""
import datetime as dt
import re

import pytest

import news_graphic as ng
import newsroom as nr
from tests.test_newsroom_1227 import Model, is_current, run   # noqa: F401 - fixture

DAY = dt.date(2026, 12, 28)
SOURCES = {
    "N1": {"day": "2026-12-22", "text": "甲國下議院 21 日以 331 票贊成、0 票反對通過晶片出口法案。上議院20日已經通過同一份法案。"},
    "N2": {"day": "2026-12-26", "text": "總統表示，法案送到桌上他就會很快簽署。若法案簽署生效，將有 150 天的緩衝期讓各國協調。"},
    "N3": {"day": "2026-12-27", "text": "乙銀行預估，AI 資本支出年增率將從 2026 年的 39%，降到 2027 年的約 33%；下行情境只剩 6.1%。" + "其他段落。" * 60 + "去年出貨 12%。"},
    "N4": {"day": "2026-12-27", "text": "乙銀行的下行情境只剩 9%，資本支出年增率降到 20%。"},
    "N5": {"day": "2026-12-27", "text": "總統說幾週內會決定是否採取軍事行動。軍方27日完成集結。"},
}
STEPS = """圖｜進度｜晶片出口法案：只差總統簽字
完成｜12/20｜上議院通過法案｜N1｜上議院20日已經通過同一份法案
完成｜12/21｜下議院 331 比 0 通過｜N1｜甲國下議院 21 日以 331 票贊成、0 票反對通過晶片出口法案
現在｜日期未定｜總統說會很快簽署｜N2｜總統表示，法案送到桌上他就會很快簽署
還沒｜簽署後150天｜緩衝期讓各國協調｜[N2]｜若法案簽署生效，將有 150 天的緩衝期讓各國協調"""
SIZES = """圖｜比｜AI 支出成長從 39% 降到 6.1%｜年增率；下行情境是假設
2026 年｜39｜%｜N3｜AI 資本支出年增率將從 2026 年的 39%，降到 2027 年的約 33%
2027 年｜33｜%｜N3｜AI 資本支出年增率將從 2026 年的 39%，降到 2027 年的約 33%
下行情境｜6.1｜%｜N3｜下行情境只剩 6.1%"""


def _why(text, rivals=lambda n: ()):
    try:
        ng.check(text.splitlines(), SOURCES.get, DAY, rivals)
    except ng.Bad as exc:
        return str(exc)
    return ""


def test_good_charts_pass():
    assert _why(STEPS) == "" and _why(SIZES) == ""


def test_every_changed_number_state_or_quote_is_refused():
    tried, missed = 0, []
    for text in (STEPS, SIZES):
        lines = text.splitlines()
        for i, line in enumerate(lines):
            cells = line.split("｜")
            shown = range(2, len(cells)) if i == 0 else range(len(cells) - 2)
            changed = [(j, cells[j][:m.start()] + f"{float(m[0]) + 3:g}" + cells[j][m.end():]) for j in shown for m in re.finditer(r"\d+(?:\.\d+)?", cells[j])]
            if i:
                changed.append((-1, cells[-1][:8] + "並" + cells[-1][8:]))
            if i and text is STEPS:
                changed += [(0, s) for s in ("完成", "現在", "還沒") if s != cells[0]]
            for j, new in changed:
                other = cells[:]
                other[j] = new
                tried += 1
                if not _why("\n".join([*lines[:i], "｜".join(other), *lines[i + 1:]])):
                    missed.append("｜".join(other))
    assert tried >= 25 and missed == []


@pytest.mark.parametrize("text, why", [
    (STEPS.replace("N1｜甲國", "N9｜甲國"), "沒有這則來源"),
    (STEPS.replace("只差總統簽字", "只差總統簽字" + "很" * 20), "太長"),
    ("\n".join(STEPS.splitlines()[:3]), "3～5 列"),
    ("圖｜路徑｜甲\n一｜二｜三｜N1｜甲國下議院 21 日以 331 票", "不認得的圖種"),
    ("圖｜進度｜下一步動武\n完成｜12/27｜軍方完成集結｜N5｜軍方27日完成集結\n現在｜日期未定｜總統幾週內決定｜N5｜總統說幾週內會決定是否採取軍事行動\n還沒｜日期未定｜採取軍事行動｜N5｜總統說幾週內會決定是否採取軍事行動", "是否"),
    ("圖｜比｜兩種算法\n資本支出｜39｜%｜N3｜AI 資本支出年增率將從 2026 年的 39%\n出貨｜12｜%｜N3｜其他段落。去年出貨 12%。", "同一段話"),
    ("圖｜比｜差不多\n2026 年｜39｜%｜N3｜AI 資本支出年增率將從 2026 年的 39%，降到 2027 年的約 33%\n2027 年｜33｜%｜N3｜AI 資本支出年增率將從 2026 年的 39%，降到 2027 年的約 33%", "差距"),
])
def test_unsafe_charts_are_refused_with_a_reason(text, why):
    assert why in _why(text)


def test_a_month_written_in_the_source_wins_over_the_publication_month():
    """外審 PR #145。"""
    pub = dt.date(2026, 12, 22)
    assert ng._said_days("下議院11月21日通過", pub) == {(2026, 11, 21)}
    assert ng._said_days("12月20至21日開會,明年的會在2027年1月8日", pub) == {(2026, 12, 20), (2026, 12, 21), (2027, 1, 8)}
    assert ng._said_days("21日通過", pub) == {(2026, 12, 21)} and ng._said_days("1月3日開會", pub) == {(2027, 1, 3)}
    for length in ("啟動為期120日的審查", "啟動為期20日的審查", "站上20日線", "20日內回覆", "連續20日上漲", "約20日可完成", "為期10至20日"):
        assert ng._said_days(length, pub) == set(), length
    for said in ("在12月21日的會議通過", "12月21日後生效", "12月20日至21日的會議", "12月20至21日的會議"):
        assert (2026, 12, 21) in ng._said_days(said, pub), said
    for said in ("自12月10日起20日內完成審查", "12月10日起20日完成", "12月10日後20日生效", "12月10日，20日內完成"):
        assert ng._said_days(said, pub) == {(2026, 12, 10)}, said
    told = {"text": "x", "day": "2026-12-22"}
    assert ng._date("11/21", "下議院上個月21日通過", told) == dt.date(2026, 11, 21)
    for shown, quote in (("12/21", "下議院11月21日通過"), ("12/21", "下議院去年12月21日通過"), ("2028/3", "2028年底前評估,2027年3月開會")):
        with pytest.raises(ng.Bad):
            ng._date(shown, quote, told)


@pytest.mark.parametrize("quote, rows, ok", [
    ("甲公司市占率為40%，乙公司市占率為20%", (("甲公司", 40), ("乙公司", 20)), True),
    ("甲公司市占率為40%，乙公司市占率為20%", (("甲公司", 20), ("乙公司", 40)), False),
    ("乙公司落後，甲公司市占率為40%，乙公司市占率為20%", (("甲公司", 20), ("乙公司", 40)), False),
    ("美占全球市場40%，日占全球市場20%", (("美", 40), ("日", 20)), True),
    ("美占全球市場40%，日占全球市場20%", (("美", 20), ("日", 40)), False),
    ("A公司和B公司的市占率是40%，C公司是20%", (("A公司", 40), ("C公司", 20)), True),          # 沒列出 B,看不出來
    ("A公司和B公司的市占率是40%，C公司是20%", (("A公司", 40), ("B公司", 40), ("C公司", 20)), False),
    ("2026年和2027年的成長率分別為39%和20%", (("2026 年", 39), ("2027 年", 20)), False),
    ("2026年Q1成長40%，2026年Q2成長30%，2027年Q1成長20%", (("2026 年 Q1", 40), ("2026 年 Q2", 30), ("2027 年 Q1", 20)), True),
    ("2026年Q1成長40%，2026年Q2成長30%，2027年Q1成長20%", (("2026 年 Q1", 20), ("2026 年 Q2", 30), ("2027 年 Q1", 40)), False),
    ("2026年Q1和2027年Q1分別成長40%和20%", (("2026 年 Q1", 40), ("2027 年 Q1", 20)), False),
    ("美國西部的市占率為40%，美國為20%", (("美國", 40), ("美國西部", 20)), False),
    ("市占率為40%，去年為20%，合計各地都一樣", (("—", 40), ("去年", 20)), False),
    ("甲公司和乙公司市占率分別為40%和20%", (("甲公司", 40), ("乙公司", 20)), False),      # 對應要靠讀者自己推,寧可不畫
])
def test_a_name_must_belong_to_its_number(quote, rows, ok):
    """外審 PR #145:兩家的數字互換也會通過。"""
    text = "圖｜比｜市占率\n" + "\n".join(f"{n}｜{v}｜%｜N1｜{quote}" for n, v in rows)
    try:
        ng.check(text.splitlines(), {"N1": {"text": quote, "day": "2026-12-27"}}.get, DAY)
        passed = True
    except ng.Bad:
        passed = False
    assert passed is ok


def test_numbers_from_neighbouring_paragraphs_are_not_compared():
    """外審 PR #145。"""
    a, b = "甲公司今年營收年增40%", "乙公司去年獲利年增20%"
    text = f"圖｜比｜年增率\n甲公司｜40｜%｜N1｜{a}\n乙公司｜20｜%｜N1｜{b}"
    for gap, why in (("\n", "同一段話"), ("；", "")):
        try:
            ng.check(text.splitlines(), {"N1": {"text": a + gap + b, "day": "2026-12-27"}}.get, DAY)
            got = ""
        except ng.Bad as exc:
            got = str(exc)
        assert (why in got) if why else got == ""


def test_the_trial_ends_by_itself():
    """外審 PR #145:使用者只同意一週。"""
    assert ng.ask("七", dt.date(2027, 1, 4)) == ng.ASK and ng.ask("七", dt.date(2027, 1, 5)) == "" and ng.ask("十", DAY) == ""


def test_media_that_disagree_block_the_chart():
    assert "別家寫的不一樣：下行情境 9%" in _why(SIZES, lambda n: [SOURCES["N4"]["text"]])


def test_the_drawing_never_stays_in_the_text():
    letter = "## 八、科技\n**甲公司**：內文 [N1]\n- 接下來看｜12/31 的數字"
    body, drafts = ng.take(f"{letter}\n\n圖說\n{STEPS}\n")
    assert body.strip() == letter and [len(d) for d in drafts] == [5]
    body, drafts = ng.take(f"**圖說**\n{SIZES}\n## 八、科技\n**甲公司**：內文")            # 寫錯位置也拿得掉,後面的段落要留著
    assert body.strip() == "## 八、科技\n**甲公司**：內文" and len(drafts) == 1
    assert ng.take(letter) == (letter, [])
    assert ng.take(letter + "\n" + STEPS.splitlines()[1]) == (letter + "\n", [])                 # 兩個標頭都漏寫(外審 PR #145)
    assert ng.take(letter + "\n圖說\n沒有合適的") == (letter + "\n", [])


def test_a_record_never_fails():
    got = ng.record(["圖"], SOURCES.get, DAY)
    assert got["ok"] is False and got["why"]
    assert ng.record(STEPS.splitlines(), lambda n: {"text": SOURCES[n]["text"], "day": ""}, DAY)["why"] == "ValueError"


@pytest.mark.usefixtures("run")
def test_the_trial_only_reaches_the_run_record(run, monkeypatch):   # noqa: F811
    monkeypatch.setattr(ng, "LAST_DAY", dt.date.max)
    drawing = "\n\n圖說\n圖｜進度｜甲公司擴廠：還沒動工\n完成｜12/24｜宣布投資｜N1｜宣布投資"
    plain, _, first = run()
    text, report, model = run(Model(write=lambda p: Model()._write(p) + drawing))
    assert text == plain and "圖｜" not in text and not is_current(text)
    assert len(report["graphics"]) == 5 and all(not g["ok"] and "3～5 列" in g["why"] for g in report["graphics"])
    writers = [p for step, p in model.asked if step == "write"]
    assert sum(ng.ASK in p for p in writers) == 4 and len(writers) == 5                # 「十」那一組不畫
    assert all("圖說" not in p for step, p in model.asked if step not in ("write",))   # 查核、潤稿、結論都看不到
    assert first.asked and nr.CLOSED.is_set()
