"""分工寫稿第二版:失敗的步驟重試、跳過或借段;看法與舊說法傳到每一組;結論寄出前再核對(2026-12-28 第三輪研究)。

全程用假的模型回覆,不呼叫付費 API。
"""
import re
import threading

import pytest

import legacy_evidence as lev
import morning_report as mr
import newsroom as nr
import prose_lint
import reaction_table
import told_before
from tests.test_newsroom_1227 import Model as Base
from tests.test_newsroom_1227 import _k, _para, _top, is_current, run   # noqa: F401 - run 是 fixture


@pytest.fixture(autouse=True)
def _enough_time(monkeypatch):
    monkeypatch.setattr(mr, "_llm_remaining_seconds", lambda: 1300.0)


class Model(Base):
    def _plan(self, prompt):
        return super()._plan(prompt) + "\n主軸證據｜[N4][N8]"


def ours(text):
    return "企業擴大投資，供應商的訂單會先反映" in text and "現行版的標題" not in text


def failing(word, times=99):
    left, lock = [times], threading.Lock()

    def write(prompt):
        with lock:
            if word in re.search(r"═══ 你的工作 ═══\n只寫(.+?)。", prompt)[1] and left[0] > 0:
                left[0] -= 1
                raise RuntimeError("503")
        return Base()._write(prompt)
    return write


@pytest.mark.parametrize("step,reply", [("check", "我覺得還不錯"), ("check", RuntimeError("503")), ("polish", "整體寫得很好"),
                                        ("polish", RuntimeError("x")), ("close_check", RuntimeError("x"))])
def test_an_optional_step_does_not_throw_the_edition_away(run, step, reply):   # noqa: F811
    text, report, _ = run(Model(**{step: reply}))
    assert ours(text) and report["status"] == "used" and step in report["skipped"]


@pytest.mark.parametrize("section", ["七之二", "八", "九", "十"])
def test_a_failed_desk_borrows_that_section(run, section):   # noqa: F811
    text, report, _ = run(Model(write=failing(f"「{section}」段")))
    assert ours(text) and report["status"] == "used" and section in report["borrowed"]


def test_a_failed_desk_is_retried_before_borrowing(run):   # noqa: F811
    text, report, model = run(Model(write=failing("「八」段", 1)))
    assert ours(text) and "borrowed" not in report and sum(s == "write" for s, _ in model.asked) == 6


def test_the_top_three_are_never_borrowed(run):   # noqa: F811
    text, report, _ = run(Model(write=failing("「七」段")))
    assert is_current(text) and report["reason"] == "write:七"


@pytest.mark.parametrize("step,bad", [("plan", "今天很平靜"), ("close", "## 十一、我的明確立場\n立場")])
def test_a_required_step_gets_one_retry(run, step, bad):   # noqa: F811
    asked = []

    def once(prompt):
        asked.append(1)
        return bad if len(asked) == 1 else getattr(Model(), "_" + step)(prompt)
    text, report, _ = run(Model(**{step: once}))
    assert ours(text) and step + ":retry" in report["skipped"]


def test_a_slow_check_is_cut_so_the_closing_still_fits(run, monkeypatch):   # noqa: F811
    for name, value in (("SECONDS", 6.0), ("FLOOR", .1), ("CLOSE_NEEDS", 3.0), ("RETRY_NEEDS", 4.0), ("SPARE", .1)):
        monkeypatch.setattr(nr, name, value)
    release = threading.Event()
    text, report, _ = run(Model(check=lambda p: release.wait(20) and ""))
    release.set()
    assert ours(text) and report["skipped"]["check"] == "time"


def test_the_evidence_behind_the_line_reaches_the_closing(run):   # noqa: F811
    _, report, model = run(Model())
    close, checked = (next(p for s, p in model.asked if s == step) for step in ("close", "close_check"))
    assert report["proof"] == 2 and "# 主軸與反面的素材" in checked
    assert f"甲{_k(8)}公司宣布投資" in close.split("# 主軸與反面的素材")[1].split("# 已定稿")[0]


def test_what_we_said_before_reaches_the_writer_and_the_checker(run, monkeypatch):   # noqa: F811
    def mark(item, archive):
        if "第5件事" not in str(item.get("title")):
            return ""
        told_before.SAID[id(item)] = "〔12/14 已寫：投資案已經取消〕"
        return told_before.SAID[id(item)]
    monkeypatch.setattr(mr._told, "mark", mark)
    _, _, model = run(Model())
    for step, heading in (("write", "# 這幾則的素材"), ("check", "# 草稿引用的素材")):
        assert any("投資案已經取消" in p.split(heading)[1] for s, p in model.asked if s == step and heading in p), step
    told_before.SAID.clear()


# ---------- 看法與橋 ----------

def _plan(*extra):
    rows = ["主軸｜企業擴大投資", *extra]
    rows += [f"選題｜{s}｜事件{n}｜[N{n}]｜問題{n}" for n, s in enumerate(["七"] * 3 + ["七之二"] * 6 + ["八"] * 5 + ["九"] * 8, 1)]
    return nr.parse_plan("\n".join(rows), lambda i: int(i[1:]) < 60)


PARTS = {"data": "", "background": "", "rules": "", "layout": "", "specs": {}}


def test_the_view_and_its_counter_evidence_reach_the_top_desk():
    plan = _plan("看法｜[N1]｜第一季營收會先反映｜客戶縮減訂單｜[N40]｜1 月 14 日指引低於 5%", "看法｜[N2]｜影響有限｜無｜無｜看 2 月合約價")
    text = nr.writer_prompt(PARTS, plan, ("七",), lambda i: f"素材{i}")
    assert "看法:第一季營收會先反映｜反證:客戶縮減訂單｜什麼會改變看法:1 月 14 日指引低於 5% [N40]" in text and "素材N40" in text
    assert "反證:無" not in text and "素材N40" not in nr.writer_prompt(PARTS, plan, ("八",), lambda i: f"素材{i}")
    assert all("view" not in t for t in _plan()["topics"]), "總編漏寫看法時照舊只用選題"


def test_only_the_second_story_writes_the_link_and_only_when_it_is_real():
    plan = _plan("橋｜都跟稀土管制有關｜[N1][N12]")
    assert [t["title"] for t in plan["topics"] if t.get("bridge")] == ["事件12"]
    assert "都跟稀土管制有關" in nr.writer_prompt(PARTS, plan, ("八",), str) and "稀土" not in nr.writer_prompt(PARTS, plan, ("七",), str)
    for none in ("橋｜沒有", "橋｜同一天｜[N1][N59]", "橋｜同一則｜[N1][N1]"):
        assert not [t for t in _plan(none)["topics"] if t.get("bridge")]


# ---------- 查核 ----------

def test_the_checker_quote_is_verified_before_the_polisher_acts():
    found = nr.parse_issues("問題｜2｜法案已經生效｜法案送交總統簽署｜還沒生效\n問題｜3｜營收年增 50%｜公司說營收年增百分之五十沒錯｜寫錯\n"
                            "問題｜4｜史上最大｜素材沒寫｜沒有依據", 5, "眾院通過,法案送交總統簽署。")
    assert "核對" not in found[2][0] and "先自己核對" in found[3][0] and "先自己核對" not in found[4][0]


def test_a_missing_label_may_be_added_but_nothing_else_may_change():
    lev.reset()
    for n in ({"title": f"第{i}件事:甲{i}公司宣布投資 {i * 10} 億元", "link": f"https://a.example/{i}"} for i in range(1, 4)):
        lev.tag(n)
    full = _top(2)
    short = full.replace("  另一種可能｜目前沒有找到相反的證據。\n", "")
    check, source = lev.checker({}), nr.source_text("N2", lambda t, limit=0: str(t))
    assert nr.acceptable("七", short, full, source, check)
    assert not nr.acceptable("七", full, short, source, check)
    swapped = short.replace("  接下來看｜", "  另一種可能｜目前沒有找到相反的證據。\n  接下來看｜").replace("  為什麼重要｜", "  額外說明｜")
    assert not nr.acceptable("七", short, swapped, source, check)
    assert not nr.acceptable("八", _para(2), _para(2, "這與上一條互相呼應。"), source, check), "潤稿不可帶進新的壞句子"


# ---------- 文風與「還沒完成寫成完成」 ----------

@pytest.mark.parametrize("text", ["這與上一條的海外擴產互為因果。", "金額未揭露，量級看不出來。", "傳導機制是毛利率。", "延續 12/14 緯創這條線，今日董事長表示。",
                                  "觀察重點是芬蘭是否公布結果，以及北約是否召開會議。", "這是硬幣的兩面。", "接下來看：市場怎麼反應。"])
def test_sentences_our_own_rules_used_to_produce_are_listed(text):
    assert prose_lint.notes(text)


@pytest.mark.parametrize("text", ["台積電的訂單能見度先受惠，營收要到量產才看得到。", "先進製程差了兩個量級。", "接下來看：1 月 14 日法說會公布的資本支出。",
                                  "航線那條路徑恢復通航。", "公司還沒公布合約金額。"])
def test_plain_sentences_are_left_alone(text):
    assert not prose_lint.notes(text) and prose_lint.trim(text) == text


def test_the_redundant_half_is_cut_and_process_names_survive():
    assert prose_lint.trim("報導未揭露下修幅度與金額，目前看不出量級，但 2330 五日已漲 7.07%。") == "報導未揭露下修幅度與金額，但 2330 五日已漲 7.07%。"
    assert prose_lint.trim("三奈米（N3）量產，另有報導（N41）。") == "三奈米（N3）量產，另有報導。"


@pytest.mark.parametrize("text", ["公告未揭露單價，目前無法判斷 1 月 14 日法說會是否上修資本支出。",
                                  "無人機訂單放量，今年出貨看增 30%，市場暫無法估算 2027 年毛利率能否守住 50%。",
                                  "公司未公布單價，目前無法判斷是否影響毛利。", "公司未公布金額，目前無法估算影響但已停止接單。", "公司未公布金額，目前無法估算影響到何時。",
                                  "記憶體缺貨延續到明年，市場無法估算影響多大。"])
def test_a_half_that_says_something_else_is_never_cut(text):
    """外審 PR #136:刪贅句不可以連日期、數字或另一件事一起刪。"""
    assert prose_lint.trim(text) == text


def test_an_unfinished_process_written_as_done_is_caught():
    waiting = "眾院 331 比 0 通過法案,送交川普簽署。"
    assert prose_lint.unfinished("晶片法案", "這項法案確定落地。", waiting) and prose_lint.unfinished("晶片法案", "把禁令正式寫入法律。", waiting)
    assert prose_lint.unfinished("輝達 Vera Rubin 改以租代售", "輝達將改為只租不賣。", "")
    for title, body, source in (("晶片法案", "若川普簽署，法案才正式生效。", waiting), ("晶片法案", "法案已生效。", "總統已簽署,法案生效。"),
                                ("輝達擬改以租代售", "輝達將改為只租不賣。", ""), ("台積電通過配息", "董事會核准配息 5 元。", "")):
        assert not prose_lint.unfinished(title, body, source), title


# ---------- 結論核對(12/26 實信的兩個錯) ----------

SOURCE = "2330 三大法人:外資買超 3,015 張、自營商買超 653 張、投信買超 134 張。費城半導體 9,743.25 前一日 9,831.27 -0.90%"
REAL = ("## 十一、我的明確立場\n> **立場：資料不足**\n但美股 12/25 休市，TSM ADR -0.50%、費半持平，美股訊號沒有更新。\n"
        "- 判斷｜外資還沒有回來｜30 日外資仍賣超 2330 達 16.6 萬張，本地買盤由投信主導，延續性弱於外資回頭。｜週四上漲家數占比 59.8%。｜加權指數收盤跌破 37,250 點\n\n"
        "## 十二、一句話總結\n量縮等外資回來再說\n")


def _line(word):
    return re.search(r"【(\d+)】[^\n]*" + word, nr.numbered(REAL))[1]


def test_two_real_errors_in_the_closing_are_corrected():
    reply = (f"更正｜{_line('投信主導')}｜外資買超 3,015 張、自營商買超 653 張、投信買超 134 張｜30 日外資仍賣超 2330 達 16.6 萬張，週四買超以外資 3,015 張最多、投信只有 134 張，延續性仍弱\n"
             f"更正｜{_line('費半持平')}｜費城半導體 9,743.25 前一日 9,831.27 -0.90%｜但美股 12/25 休市，TSM ADR -0.50%、費半 -0.90%，美股訊號沒有更新")
    out, used, refused = nr.correct_closing(REAL, reply, SOURCE)
    assert (used, refused) == (2, 0) and "投信主導" not in out and "費半 -0.90%" in out
    assert out.count("｜") == REAL.count("｜") and out.count("\n") == REAL.count("\n") and "> **立場：資料不足**" in out


def _one(old, quote, new):
    return nr.correct_closing(old, f"更正｜1｜{quote}｜{new}", quote)


def test_a_source_sentence_with_bars_is_not_pasted_into_the_closing():
    """外審 PR #136:深度解讀的每一行都有「｜」,原句的後半曾被當成改好的句子。"""
    assert _one("台積電法說在 1/14，已公布今年資本支出。", "台積電法說 1/14｜尚未公布資本支出", "台積電法說在 1/14，尚未公布今年資本支出") == (
        "台積電法說在 1/14，尚未公布今年資本支出。", 1, 0)
    assert _one("但費半持平，美股訊號沒有更新。", "市場反映了多少｜費半收跌 0.90%，並非持平", "但費半收跌 0.90%，美股訊號沒有更新")[1:] == (1, 0)


@pytest.mark.parametrize("old, new, out", [
    ("台股呈現「投信主導買盤」。", "台股呈現「外資主導買盤」", "台股呈現「外資主導買盤」。"),
    ("（台股呈現投信主導買盤）。", "（台股呈現外資主導買盤）", "（台股呈現外資主導買盤）。"),
    ("- 台股呈現投信主導買盤。", "「台股呈現外資主導買盤」", "- 台股呈現外資主導買盤。"),
    ("（台股呈現投信主導買盤）。", "台股呈現外資主導買盤）", "（台股呈現投信主導買盤）。"),
    ("## 十二、一句話總結與展望\n", "十二、一句話總結與未來展望", "## 十二、一句話總結與展望\n")])
def test_brackets_and_headings_survive_a_correction(old, new, out):
    assert _one(old, "台股週四外資買超主導盤勢", new)[0] == out


def test_a_sign_or_decimal_point_can_never_be_flipped():
    """外審 PR #136:比對原句時正負號被去掉,捏造的「+0.90%」曾通過,結論會寫成相反方向。"""
    source, old = "費城半導體指數收盤 -0.90%，9,743.25 點", "費城半導體指數上一個交易日收盤持平。"
    for quote, new in (("費城半導體指數收盤 +0.90%", "費城半導體指數上一個交易日收盤 +0.90%"),
                       ("費城半導體指數收盤 -0.90%", "費城半導體指數上一個交易日收盤 +0.90%"),
                       ("費城半導體指數收盤 -0.90%", "費城半導體指數上一個交易日收盤上漲 0.90%"),
                       ("費城半導體指數收盤 -9.0%", "費城半導體指數上一個交易日收盤 -9.0%")):
        assert nr.correct_closing(old, f"更正｜1｜{quote}｜{new}", source)[1] == 0, new
    for new in ("費城半導體指數上一個交易日收盤下跌 0.90%", "費城半導體指數上一個交易日收盤 −0.90%"):
        assert nr.correct_closing(old, f"更正｜1｜費城半導體指數收盤 -0.90%｜{new}", source)[1] == 1, new
    dated = nr.correct_closing(old, "更正｜1｜2026-12-24 費城半導體指數收盤 -0.90%｜12 月 24 日費城半導體指數收盤，下跌 0.90%", "2026-12-24 " + source)
    assert dated[1] == 1


@pytest.mark.parametrize("source, quote, new, used", [
    # 千分位寫法不同,仍要認得是同一個數字
    ("大額交易人前10大淨部位: -12345 口", "大額交易人前10大淨部位: -12345 口", "大額交易人前 10 大淨部位為 +12,345 口", 0),
    ("外資台指期未平倉 -99,484 口", "外資台指期未平倉 -99,484 口", "外資台指期未平倉 +99484 口", 0),
    ("外資台指期淨額 -100,空單增加", "外資台指期淨額 -100,空單增加", "外資台指期淨額 +100，空單減少", 0),
    ("期交所把這一夜記在 12/28,信上不可寫", "期交所把這一夜記在 12/28，信上不可寫", "期交所把這一夜記在 12/28 的帳上", 1),
    # 原句漏抄「+」,不可以借機改成下跌
    ("費城半導體指數收盤 +0.90%，9,743.25 點", "費城半導體指數收盤 0.90%", "費城半導體指數上個交易日收盤 -0.90%", 0),
    ("費城半導體指數收盤 +0.90%，9,743.25 點", "費城半導體指數收盤 0.90%", "費城半導體指數上個交易日下跌 0.90%", 0),
    ("費城半導體指數收盤 +0.90%，9,743.25 點", "費城半導體指數收盤 0.90%", "費城半導體指數上個交易日上漲 0.90%", 1),
    # 負號緊接在「S&P500」後面;公司名稱裡的「高」不是上漲(外審 PR #137 第二輪)
    ("美股主要指數 S&P500-0.90%", "美股主要指數 S&P500+0.90%", "美股主要指數上個交易日 S&P500 上漲 0.90%", 0),
    ("美股主要指數 S&P500-0.90%", "美股主要指數 S&P500-0.90%", "美股主要指數上個交易日 S&P500 上漲 0.90%", 0),
    ("美股主要指數 S&P500-0.90%", "美股主要指數 S&P500-0.90%", "美股主要指數上個交易日 S&P500 下跌 0.90%", 1),
    ("高通股價收盤 +0.90%", "高通股價收盤 +0.90%", "高通股價上個交易日收盤下跌 0.90%", 0),
    ("高通股價收盤 -0.90%", "高通股價收盤 -0.90%", "高通股價上個交易日收高 0.90%，成交量增加", 0),
    ("高通股價收盤 +0.90%", "高通股價收盤 +0.90%", "高通股價上個交易日收盤上漲 0.90%", 1),
    # 「收低」「收高」也是方向;看不出方向的寫法一律不改(外審 PR #137 第三輪)
    ("費城半導體指數收盤 +0.90%", "費城半導體指數收盤 +0.90%", "費城半導體指數上個交易日收低 0.90%", 0),
    ("費城半導體指數收盤 +0.90%", "費城半導體指數收盤 +0.90%", "費城半導體指數上個交易日收高 0.90%", 1),
    ("費城半導體指數收盤 -0.90%", "費城半導體指數收盤 -0.90%", "費城半導體指數上個交易日收低 0.90%", 1),
    ("費城半導體指數收盤下跌 0.90%", "費城半導體指數收盤下跌 0.90%", "費城半導體指數上個交易日收高 0.90%", 0),
    ("費城半導體指數收盤 +0.90%", "費城半導體指數收盤 +0.90%", "費城半導體指數上個交易日失守 0.90%", 0),
    # 沒有正負號,看漲跌字眼
    ("費城半導體指數收盤下跌 0.90%", "費城半導體指數收盤下跌 0.90%", "費城半導體指數上個交易日上漲 0.90%", 0),
    ("12 月 24 日投信賣超 8,888 張、外資買超 3,015 張", "12 月 24 日投信賣超 8,888 張、外資買超 3,015 張", "12 月 24 日外資買超 3,015 張", 1),
])
def test_the_direction_comes_from_the_source(source, quote, new, used):
    """外審 PR #137。"""
    assert nr.correct_closing("這一句是原本寫錯的結論，先前寫成持平。", f"更正｜1｜{quote}｜{new}", source)[1] == used


def test_a_number_the_quote_never_mentions_keeps_its_direction():
    reply = "更正｜1｜台股週四外資買超主導盤勢｜外資主導買盤，費半上漲 0.90%"
    assert nr.correct_closing("投信主導買盤，費半下跌 0.90%。", reply, "台股週四外資買超主導盤勢")[1] == 0


def test_each_view_stays_on_its_own_topic():
    """外審 PR #136:「要回答」留空或相同時,看法曾全部貼到第一則。"""
    topics = [{"section": "七", "title": f"事件{i}", "ids": [f"N{i}"], "ask": ask, "view": f"V{i}", "but_ids": [f"N{i + 5}"]}
              for i, ask in ((1, ""), (2, ""), (3, ""))]
    parts = {"data": "", "background": "", "rules": "", "layout": "", "specs": {}}
    prompt = nr.writer_prompt(parts, {"line": "主軸", "against": "", "topics": topics}, ("七",), lambda i: "")
    for i in (1, 2, 3):
        assert f"- 七｜事件{i}｜[N{i}]｜要回答:｜看法:V{i} [N{i + 5}]\n" in prompt + "\n"


@pytest.mark.parametrize("line", ["更正｜{n}｜投信買超 9,999 張居冠最多的買盤｜本地買盤由投信主導，延續性弱於外資回頭，30 日外資仍賣超",
                                  "更正｜{n}｜外資買超 3,015 張、自營商買超 653 張｜30 日外資仍賣超 2330 達 16.6 萬張，週四外資買超 8,888 張，延續性弱",
                                  "更正｜{n}｜外資買超 3,015 張、自營商買超 653 張｜改掉", "更正｜99｜外資買超 3,015 張、自營商｜隨便寫的一句話放在這裡", "沒有問題"])
def test_an_unproven_correction_changes_nothing(line):
    out, used, _ = nr.correct_closing(REAL, line.format(n=_line("投信主導")), SOURCE)
    assert used == 0 and out == REAL


# ---------- 反應表 ----------

def test_the_reaction_table_adds_up_and_needs_enough_history():
    days = [f"2026-{9 + i // 28:02d}-{i % 28 + 1:02d}" for i in range(80)]
    closes = [100 * (1.01 if i % 2 else 1.0) for i in range(75)] + [101, 99, 98, 97, 96]
    rows = reaction_table.rows({"SOX": list(zip(days, closes)), "TAIEX": list(zip(days[:30], closes[:30])), "GSPC": []})
    assert [r["name"] for r in rows] == ["費半"] and abs(rows[0]["total"] - (96 / closes[-6] - 1) * 100) < 1e-9 and len(rows[0]["days"]) == 5
    note = reaction_table.prompt_note({"MARKET_HISTORY": {"SOX": list(zip(days, closes))}})
    assert "五日累計 -4.0%" in note and "不寫「因為」" in note and reaction_table.prompt_note({}) == ""
