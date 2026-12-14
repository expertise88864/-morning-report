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
    for tail in ("價差超過 300 倍", "價差 300 多倍", "價差 300 倍以上", "價差將近 340 倍", "價差約 330 倍"):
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
    assert report["unsourced"] == [{"numbers": ["300倍"],
                                    "cited": ["N1:" + ASTRA["title"], "N2:" + QWEN["title"]]}]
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
