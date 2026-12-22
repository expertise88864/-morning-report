"""把多個文字欄位接成一段,不更動用詞、數字與不確定語氣。"""


def sentences(parts):
    result = []
    for part in parts:
        text = str(part or "").strip().strip("、，,；; ")
        if text:
            result.append(text if text.endswith(("。", "！", "？", "!", "?", ".", "．")) else text + "。")
    return " ".join(result)
