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


def test_media_that_disagree_block_the_chart():
    assert "別家寫的不一樣：下行情境 9%" in _why(SIZES, lambda n: [SOURCES["N4"]["text"]])


def test_the_drawing_never_stays_in_the_text():
    letter = "## 八、科技\n**甲公司**：內文 [N1]\n- 接下來看｜12/31 的數字"
    body, drafts = ng.take(f"{letter}\n\n圖說\n{STEPS}\n")
    assert body.strip() == letter and [len(d) for d in drafts] == [5]
    body, drafts = ng.take(f"**圖說**\n{SIZES}\n## 八、科技\n**甲公司**：內文")            # 寫錯位置也拿得掉,後面的段落要留著
    assert body.strip() == "## 八、科技\n**甲公司**：內文" and len(drafts) == 1
    assert ng.take(letter) == (letter, [])
    assert ng.take(letter + "\n圖說\n沒有合適的") == (letter + "\n", [])


def test_a_record_never_fails():
    got = ng.record(["圖"], SOURCES.get, DAY)
    assert got["ok"] is False and got["why"]
    assert ng.record(STEPS.splitlines(), lambda n: {"text": SOURCES[n]["text"], "day": ""}, DAY)["why"] == "ValueError"


@pytest.mark.usefixtures("run")
def test_the_trial_only_reaches_the_run_record(run):   # noqa: F811
    drawing = "\n\n圖說\n圖｜進度｜甲公司擴廠：還沒動工\n完成｜12/24｜宣布投資｜N1｜宣布投資"
    plain, _, first = run()
    text, report, model = run(Model(write=lambda p: Model()._write(p) + drawing))
    assert text == plain and "圖｜" not in text and not is_current(text)
    assert len(report["graphics"]) == 5 and all(not g["ok"] and "3～5 列" in g["why"] for g in report["graphics"])
    writers = [p for step, p in model.asked if step == "write"]
    assert sum(ng.ASK in p for p in writers) == 4 and len(writers) == 5                # 「十」那一組不畫
    assert all("圖說" not in p for step, p in model.asked if step not in ("write",))   # 查核、潤稿、結論都看不到
    assert first.asked and nr.CLOSED.is_set()
