"""備援證據核對(legacy_evidence)的兩種寫法補強(2026-12-15 實信)。

  * 觀測站自結損益是表格:表頭寫「單位：億元」,表內只有「653.3」—— 數字本身沒有單位;
  * 「發改委安排 1 億元人民幣,中組部再撥 7,000 萬元」—— 第二個金額沿用前面的幣別。

純函式,不做網路呼叫;規則刻意窄,寧可多標「未核實」也不替寫錯的數字背書。
"""
from __future__ import annotations

import re
import unicodedata

#: 表頭的單位宣告。只認「元」:單位是「股」「張」的表不換算成金額。
_DECL = re.compile(r"單位\s*[:：]\s*(?:新台幣|新臺幣)?\s*(千億|百億|十億|億|千萬|百萬|十萬|萬|千)?\s*元")
#: 表格裡的數值:有小數點或千分位的才算(「115/12/14」「第7條第9款」「11月」不算)。
_CELL = re.compile(r"(?<![\d.,/])-?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)(?![\d.,/])")
#: 中文外幣名 → 種類(與 legacy_evidence._CURRENCY 一致)。英文 US$ 也算寫了美元。
_FOREIGN = {"人民幣": "cny", "美元": "usd", "美金": "usd", "US$": "usd", "日圓": "jpy", "日元": "jpy",
            "日幣": "jpy", "歐元": "eur", "港元": "hkd", "港幣": "hkd", "韓元": "krw"}
_TWD = re.compile(r"新台幣|新臺幣|台幣|臺幣|NT\$|TWD|NTD", re.I)


def table_quantities(text, scale: dict) -> list[tuple]:
    """「單位：億元」之後、**一列至少兩欄數值**的表格列裡的數字,換算成金額。
    只看宣告之後的列;單獨一個數字的行(條號、日期、說明文字)不算表格。"""
    text = unicodedata.normalize("NFKC", str(text or "")).replace("仟", "千")
    decl = _DECL.search(text)
    if not decl:
        return []
    mag = decl.group(1) or ""
    out = []
    for line in text[decl.end():].splitlines():
        cells = _CELL.findall(line)
        if len(cells) >= 2:
            out += [(raw, float(raw.replace(",", "")) * scale.get(mag, 1.0), "twd", mag, "元") for raw in cells]
    return out


def inherited(block: str) -> str | None:
    """條目裡只寫了**一種**外幣、而且完全沒寫新台幣時,回那種外幣:沒標幣別的「N 萬元」
    可以改用它對來源。寫了兩種外幣或寫了新台幣就不猜(回 None)。"""
    text = unicodedata.normalize("NFKC", str(block or ""))
    if _TWD.search(text):
        return None
    kinds = {kind for word, kind in _FOREIGN.items() if word in text}
    return kinds.pop() if len(kinds) == 1 else None


def describe(evidence_id: str, item: dict | None) -> str:
    """查無來源時記下的引用編號:標題 + 各欄位字數(12-14 目標價 3,300 元無從得知當時登錄了什麼)。"""
    if not isinstance(item, dict):
        return f"{evidence_id}:(未登錄)"
    sizes = "/".join(str(len(str(item.get(k) or ""))) for k in ("summary", "excerpt", "fulltext"))
    return f"{evidence_id}:{str(item.get('title') or '')[:80]}〔摘要/節錄/全文 {sizes} 字〕"
