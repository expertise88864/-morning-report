"""12-18 實信:初領失業金人數「18.1 萬」被標成「（未核實）」。

來源標題寫「降至18.1萬人」(人數),信裡省略了「人」,核對器把它當成沒有單位的數字,只拿去對金額。
沒寫單位的數字可以由同值的人數/件數背書;反過來,寫了「人」就要對到人數,不能由金額背書。
"""
import legacy_evidence as le

JOBLESS = {"title": "美國初領失業金人數降至18.1萬人　創1969年以來最低", "link": "https://www.cna.com.tw/news/aopl/1",
           "excerpt": "（中央社華盛頓17日綜合外電報導）美國勞工部今天公布數據指出，國內上週初次申領失業救濟金人數"
                      "較前一週減少1萬4000人，來到18萬1000人，這顯示裁員情況仍不普遍。"}
MONEY = {"title": "某公司募資18.1萬美元", "link": "https://news.example/money", "excerpt": "公司宣布募資18.1萬美元。"}


def _run(line, *sources):
    le.reset()
    ids = "".join(le.tag(s).strip() for s in sources)
    manifest = {}
    out = le.audit(f"## 七、昨夜三大\n- **測試**：{line} [來源]{ids}\n", {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def _ok(line, *sources):
    out, report = _run(line, *sources)
    return "（未核實）" not in out and report["failed"] == 0


def test_todays_sentence_is_backed_by_the_headcount_in_the_title():
    line = "美國 10 年期公債利率升至 4.971%，初領失業金人數降至 18.1 萬、為 1969 年以來最低"
    out, report = _run(line, JOBLESS)
    assert "18.1 萬（未核實）" not in out
    assert all("18.1萬" not in n for u in report.get("unsourced", []) for n in u["numbers"])


def test_writing_the_unit_still_works():
    assert _ok("初領失業金人數降至 18.1 萬人", JOBLESS)


def test_a_wrong_bare_number_is_still_marked():
    out, report = _run("初領失業金人數降至 17.1 萬、為 1969 年以來最低", JOBLESS)
    assert "17.1 萬（未核實）" in out and report["marked"] == 1


def test_a_headcount_claim_is_not_backed_by_money():
    out, report = _run("裁員人數達 18.1 萬人", MONEY)
    assert "18.1 萬人（未核實）" in out and report["marked"] == 1


def test_a_bare_number_is_still_backed_by_money():
    assert _ok("公司募資 18.1 萬", MONEY)


def test_ratio_still_needs_the_same_unit():
    """倍數驗算不受影響:沒寫單位的 18.1 萬除以 9.05 萬人,不能算出「2 倍」。"""
    source = {"title": "人數", "link": "https://news.example/r", "excerpt": "上週18.1萬，前週9.05萬人。"}
    out, _ = _run("上週 18.1 萬，是前週 9.05 萬人的 2 倍", source)
    assert "2 倍（未核實）" in out


def test_review_pr85_a_headcount_does_not_become_a_money_operand():
    """外審 PR #85:人數替沒寫單位的「18.1 萬」背書後,不能再被當成金額去除美元算倍數。"""
    source = {"title": "混合", "link": "https://news.example/m", "excerpt": "失業人數18.1萬人；原先募資9.05萬美元。"}
    out, _ = _run("募資 18.1 萬，是原先 9.05 萬美元的 2 倍", source)
    assert "2 倍（未核實）" in out
    money = {"title": "募資", "link": "https://news.example/n", "excerpt": "募資18.1萬美元；原先募資9.05萬美元。"}
    assert _ok("募資 18.1 萬，是原先 9.05 萬美元的 2 倍", money)   # 金額對上金額照樣能驗算
