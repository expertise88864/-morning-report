"""備援證據核對(legacy_evidence)的寫法補強(2026-12-15、12-17 實信)。

  * 觀測站自結損益是表格:表頭寫「單位：億元」,表內只有「653.3」—— 數字本身沒有單位;
  * 「18億8000萬美元」是一個數字,不是 18 億與 8,000 萬兩個;「人民幣 2025 年」的 2025 是年份;
  * 「發改委安排 1 億元人民幣,中組部再撥 7,000 萬元」—— 第二個金額沿用前面的幣別。

純函式,不做網路呼叫;規則刻意窄,寧可多標「未核實」也不替寫錯的數字背書。
"""
from __future__ import annotations

import re
import unicodedata

#: 表頭的單位宣告。只認「元」:單位是「股」「張」的表不換算成金額。
_DECL = re.compile(r"單位\s*[:：]\s*(?:新台幣|新臺幣)?\s*(千億|百億|十億|億|千萬|百萬|十萬|萬|千)?\s*元")
_NUM = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
_RULE = re.compile(r"^[\s\-=─_]*$")
#: 欄名帶這些字的欄有自己的單位(EPS 是元、比率是 %),不套表頭的億元(PR #82 外審)。
_OWN_UNIT = re.compile(r"EPS|每股|%|％|率|[（(]元[)）]|股|張|人|戶")
#: 中文外幣名 → 種類(與 legacy_evidence._CURRENCY 一致)。英文 US$ 也算寫了美元。
_FOREIGN = {"人民幣": "cny", "美元": "usd", "美金": "usd", "US$": "usd", "日圓": "jpy", "日元": "jpy",
            "日幣": "jpy", "歐元": "eur", "港元": "hkd", "港幣": "hkd", "韓元": "krw"}
_TWD = re.compile(r"新台幣|新臺幣|台幣|臺幣|NT\$|TWD|NTD", re.I)


#: 接在數字後面:不是年月日(「月費」「日圓」「日薪」不算日期)。(?!\\d) 防止回溯成「202」+「5 年」。
NOT_DATE = r"(?!\d|\s*(?:年|月(?![費租薪付繳])|日(?![圓元幣薪租])))"
_INT = r"(?:\d{1,3}(?:,\d{3})+|\d+)"


def compounds(text: str, currencies: str) -> tuple[list[tuple], str]:
    """(複合金額, 遮掉它們的文字)。由大到小、逐級相接:兆→億、億→萬、萬→千或個位(個位緊貼「萬」且後面
    要有單位)。每筆與 legacy_evidence._QUANT 的欄位相同,原文數字保留整串(「18億8000」+「萬」)。
    整串取代各段:來源的 18.8 億不能替「18 億」「8,000 萬」背書。"""
    last = r"(?:\d{1,4}|\d,\d{3})(?![\d.]|,\d)"
    frac = r"(?:\d{1,4}|\d,\d{3})(?:\.\d+)?(?![\d.]|,\d)"   # 「1兆217.31億元」(12-15 金管會資料)
    nouns = "人次|人|用戶|戶|名|張|股|件|台|輛|支|次|位|個|顆|片|噸|桶|架|艘"
    big = rf"{_INT}\s*兆\s*"
    rx = re.compile(rf"({currencies})?\s*(?<![\d.,$])(?:"
                    rf"((?:(?:{big})?{_INT}\s*億\s*)?{_INT}\s*萬{last})(千|(?=\s*(?:元|{currencies}|{nouns})))"
                    rf"|((?:{big})?{_INT}\s*億\s*{frac})\s*(千萬|百萬|十萬|萬)"
                    rf"|({big}{frac})\s*(千億|百億|十億|億))"
                    rf"\s*(元|{currencies})?((?<=元)(?:{currencies}))?\s*({nouns})?")
    out = []

    def take(m):
        raw, mag = next((m.group(i), m.group(i + 1)) for i in (2, 4, 6) if m.group(i))
        out.append((m.group(1) or "", raw, mag, *(m.group(i) or "" for i in (8, 9, 10))))
        return "；" + " " * (len(m.group(0)) - 1)
    rest = rx.sub(take, text)
    return out, rest


def value(raw: str, mag: str, scale: dict) -> float:
    """原文數字 × 量級;複合金額把各段相加(「18億8000」+「萬」= 18.8 億)。"""
    *head, last = re.split(r"(?<=[兆億萬])", re.sub(r"\s|,", "", raw))
    return sum(float(p[:-1]) * scale[p[-1]] for p in head) + float(last) * scale.get(mag, 1.0)


def floors(claim: tuple, source: float, scale: dict) -> bool:
    """「逾 18 億」的 18 是不是來源(18.8 億)在同一單位捨去尾數的結果。"""
    raw, stated, _, mag, *_ = claim
    step = scale.get(mag, 1.0) * 10 ** -(len(raw.split(".", 1)[1]) if "." in raw else 0)
    return stated <= source < stated + step


def _table(lines: list[str]) -> list[tuple[str, str]]:
    """宣告之後緊接的一張表:(數值, 欄名)。表頭 = 第一個多欄、不含數值的列;資料列 = 一個名稱
    加上與表頭欄數對齊的數值。遇到第一個不是資料列的行(附註、下一個宣告、說明文字)就停。"""
    header, out, skipped = None, [], 0
    for line in lines:
        tokens = line.split()
        if re.search(r"單位\s*[:：]", line):
            break                  # 下一個單位宣告(含「單位：股」):這張表到此為止(外審 PR #82 第 2 輪)
        if header is None:
            if any(_NUM.fullmatch(t) for t in tokens) or skipped > 3:
                return []          # 表頭之前就有數值,或遲遲沒有表頭:不是這種表
            if len(tokens) >= 3:
                header = tokens
            else:
                skipped += 1       # 「------11月損益------」這類分隔行
            continue
        if _RULE.match(line):
            continue
        cells = tokens[1:]
        if not cells or len(cells) != len(header) - 1 or not all(_NUM.fullmatch(c) for c in cells):
            break
        out += [(c.lstrip("-"), header[j + 1]) for j, c in enumerate(cells)]
    return out


def table_quantities(text, scale: dict) -> list[tuple]:
    """「單位：億元」之後那張表的金額欄,換算成金額(EPS、比率等自有單位的欄不算)。"""
    text = unicodedata.normalize("NFKC", str(text or "")).replace("仟", "千")
    out = []
    for decl in _DECL.finditer(text):
        mag = decl.group(1) or ""
        rows = _table(text[decl.end():].splitlines()[1:])   # 宣告那一行之後
        out += [(raw, float(raw.replace(",", "")) * scale.get(mag, 1.0), "twd", mag, "元")
                for raw, column in rows if not _OWN_UNIT.search(column)]
    return out


def inherited(text: str, raw: str, mag: str, quantities) -> str | None:
    """沒標幣別的「N 萬元」要沿用的外幣:**每一處**同一句(。；！？或換行之內)的前文都已出現
    明寫外幣的金額、且只有一種、前文沒寫新台幣,才回那種外幣;否則 None(PR #82 外審:幣別
    寫在後面、只出現在無關名詞裡都不算)。"""
    text = unicodedata.normalize("NFKC", str(text or ""))
    kinds = set()
    named = "|".join(map(re.escape, [*_FOREIGN, "新台幣", "新臺幣", "台幣", "臺幣"]))
    for m in re.finditer(r"(?<![\d.,])" + re.escape(raw) + r"\s*" + re.escape(mag) + rf"\s*元(\s*(?:{named}))?", text):
        if m.group(1):
            return None    # 同額有一處在元後明寫幣別:分不出是哪一處,不沿用(外審 PR #82 第 2、3 輪)
        before = re.split(r"[。；;！？!?\n]", text[:m.start()])[-1]
        found = {q[2] for q in quantities(before) if q[2] in set(_FOREIGN.values())}
        if _TWD.search(before) or len(found) != 1:
            return None
        kinds |= found
    return kinds.pop() if len(kinds) == 1 else None


def describe(evidence_id: str, item: dict | None) -> str:
    """查無來源時記下的引用編號:標題 + 各欄位字數(12-14 目標價 3,300 元無從得知當時登錄了什麼)。"""
    if not isinstance(item, dict):
        return f"{evidence_id}:(未登錄)"
    sizes = "/".join(str(len(str(item.get(k) or ""))) for k in ("summary", "excerpt", "fulltext"))
    return f"{evidence_id}:{str(item.get('title') or '')[:80]}〔摘要/節錄/全文 {sizes} 字〕"
