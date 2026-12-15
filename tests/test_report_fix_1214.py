"""12-14 實信:8 美元 ÷ 0.024 美元 = 333 倍,模型寫「價差逾 300 倍」,說法正確卻被標成未核實。"""
import legacy_evidence as le

ASTRA = {"title": "12-11 上架 openai/gpt-6.3-astra:輸入 $8/M・輸出 $40/M", "source_name": "OpenRouter",
         "link": "https://openrouter.ai/models"}
QWEN = {"title": "12-10 上架 qwen/qwen4-35b:輸入 $0.024/M・輸出 $0.1/M", "source_name": "OpenRouter",
        "link": "https://openrouter.ai/models"}


def _run(tail, sources=(ASTRA, QWEN)):
    le.reset()
    ids = "".join(le.tag(s).strip() for s in sources)
    text = ("## 八、科技板塊脈動\n**AI 模型競賽**：OpenAI 於 12 月 11 日上架 GPT-6.3 Astra，輸入每百萬 tokens 8 美元、"
            f"輸出 40 美元；同期 Qwen4-35B 輸入僅 0.024 美元，{tail} [OpenRouter]{ids}。\n")
    manifest = {}
    out = le.audit(text, {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def test_the_1214_sentence_is_backed():
    out, report = _run("價差逾 300 倍")
    assert "（未核實）" not in out and report["failed"] == 0 and report["marked"] == 0


def test_other_approximate_wordings_inside_the_window():
    for tail in ("價差超過 300 倍", "價差 300 倍以上", "價差將近 340 倍", "價差約 330 倍"):
        out, report = _run(tail)
        assert "（未核實）" not in out and report["failed"] == 0, tail


def test_approximate_wordings_outside_the_window_are_still_marked():
    # 333 倍不能寫成「逾 100 倍」(差太遠就不是約略)、「近 300 倍」(方向錯)、「約 400 倍」
    for tail, num in (("價差逾 100 倍", "100 倍"), ("價差近 300 倍", "300 倍"), ("價差約 400 倍", "400 倍")):
        out, report = _run(tail)
        assert num + "（未核實）" in out and report["marked"] == 1, tail


def test_a_bare_wrong_ratio_is_not_rescued():
    out, _ = _run("價差 300 倍")
    assert "300 倍（未核實）" in out


def test_operands_must_still_be_backed():
    """運算元 0.024 美元查不到來源時,約略倍數也不算有根據。"""
    out, report = _run("價差逾 300 倍", sources=(ASTRA,))
    assert "300 倍（未核實）" in out and "0.024 美元（未核實）" in out


def test_unsourced_numbers_record_what_the_cited_ids_were_registered_as():
    """12-14 實信:目標價 3,300 元判成查任何素材,事後查不出當時登錄的內容 —— 記下引用編號登錄的標題。"""
    out, report = _run("價差 300 倍")
    [row] = report["unsourced"]   # 12-15 起另附各欄位字數(〔摘要/節錄/全文 …〕)
    assert row["numbers"] == ["300倍"] and [c.split("〔")[0] for c in row["cited"]] == [
        "N1:" + ASTRA["title"], "N2:" + QWEN["title"]]
    le.reset()
    manifest = {}
    le.audit("## 八、科技板塊脈動\n" + "".join(f"**甲{i}**：營收 {i + 1}99 億元 [鉅亨][N9]\n\n" for i in range(9)), {}, manifest)
    rows = manifest["llm"]["legacy_evidence"]["unsourced"]
    assert len(rows) == le.EXAMPLES and rows[0]["cited"] == ["N9:(未登錄)"]
    _, clean = _run("價差逾 300 倍")
    assert "unsourced" not in clean or clean["unsourced"] == []


def test_window_helper_does_not_match_inside_a_longer_number():
    assert le._approx_window("300", "價差逾 1300 倍") is None
    assert le._approx_window("300", "價差逾 300.5 倍") is None
    assert le._approx_window("300", "價差逾 300 倍") == (1.0, 1.2)


def test_review_pr81_negated_comparisons_are_not_approximations():
    """外審 PR #81:333 倍時「不超過 300 倍」是錯的,不能套「超過」的範圍。"""
    for tail in ("價差不超過 300 倍", "價差未逾 300 倍", "價差並非約 330 倍", "價差不接近 340 倍",
                 "價差沒有超過 300 倍", "價差並沒有逾 300 倍", "價差未曾超過 300 倍", "價差不會超過 300 倍",
                 "價差不可能超過 300 倍", "價差不一定超過 300 倍", "價差不至於超過 300 倍", "價差不應該逾 300 倍"):
        out, _ = _run(tail)
        assert "倍（未核實）" in out, tail
    assert le._approx_window("340", "不接近 340 倍") is None
    # 外審第 3、5 輪:前面不相干的否定字(「不小，」「未稅」「非常」)不影響後面的約略用語
    for tail in ("價差不小，逾 300 倍", "未稅價差逾 300 倍", "價差非常接近 340 倍", "價差沒有再超過 300 倍"):
        out, report = _run(tail)
        assert ("（未核實）" in out) == ("沒有再" in tail) and report["failed"] == ("沒有再" in tail), tail


def test_review_pr81_each_occurrence_needs_its_own_qualifier():
    """外審 PR #81:同一條「逾 300 倍」與寫死的「300 倍」並存時,寫死的那處不能跟著放寬。"""
    out, report = _run("價差逾 300 倍，換算就是 300 倍")
    # 寫死的「300 倍」一定標;約略那處也一起標是保守退回,與修改前相同(這種混寫不放寬)
    assert "就是 300 倍（未核實）" in out and report["marked"] == 2
    assert le._approx_window("300", "逾 300 倍,為 300 倍") is None
    assert le._approx_window("300", "逾 300 倍,約 300 倍") is None   # 兩處範圍不同也不放寬


def test_review_pr81_duo_bei_is_not_an_approximation():
    """「N 多倍」的數字本來就抽不出來,這裡不宣稱支援。"""
    assert le._approx_window("300", "價差 300 多倍") is None
