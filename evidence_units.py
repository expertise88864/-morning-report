"""備援證據核對(legacy_evidence)的寫法補強(2026-12-15、12-17 實信)。

  * 觀測站自結損益是表格:表頭寫「單位：億元」,表內只有「653.3」—— 數字本身沒有單位;
  * 「18億8000萬美元」是一個數字,不是 18 億與 8,000 萬兩個;「人民幣 2025 年」的 2025 是年份;
  * 「發改委安排 1 億元人民幣,中組部再撥 7,000 萬元」—— 第二個金額沿用前面的幣別;
  * 新聞用國字寫金額:「台北市由七千萬元提高至八千萬元」就是「7,000 萬元」(12-21 實信)。

純函式,不做網路呼叫;規則刻意窄,寧可多標「未核實」也不替寫錯的數字背書。
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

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


#: 接在數字後面:不是年月日(「月費」「日圓」「日薪」不算日期)。前半防止回溯成「202」+「5 年」「1」+「.5 年」。
NOT_DATE = r"(?![.,]?\d|\s*(?:年|月(?![費租薪付繳])|日(?![圓元幣薪租])))"


#: 合理的月/日(可帶年)後面的逗號是標點;「1,200/1,300元」是兩個價格,不是日期。其餘「1～3 位數，恰好三位數」
#: 才是千分位(全形、半形、混用都算),小數「3.5，188億」的 5 不是開頭(PR #84 外審)。
#: 日期前面可以是標點(「據報，12/17，」);時間「10:30，」與「2026-12-17，」同理。
_HALF = str.maketrans("０１２３４５６７８９．／：－", "0123456789./:-")
_MONTH, _DAY = r"(?:1[0-2]|0?[1-9])", r"(?:3[01]|[12]\d|0?[1-9])"
_DATE_COMMA = re.compile(rf"(?<!\d)(?<!\d[./])((?:\d{{2,4}}\s*/\s*)?{_MONTH}\s*/\s*{_DAY}"
                         rf"|\d{{4}}-{_MONTH}-{_DAY}|(?:2[0-3]|[01]?\d):[0-5]\d)[,，](?=\d)")
_THOUSANDS = re.compile(r"(?<![\d.])(\d{1,3}(?:，\d{3})+)(?!\d)")


def commas(text) -> str:
    """數字與千分位逗號一律半形,其他中文逗號與日期後的逗號換成頓號;長度不變,位置可對回原文。否則「增資，18億」
    「12/17，18億」半形化後會與數字黏在一起(PR #84 外審)。"""
    text = _DATE_COMMA.sub(r"\1、", str(text or "").translate(_HALF))
    return _THOUSANDS.sub(lambda m: m.group(1).replace("，", ","), text).replace("，", "、")


def normalize(text) -> str:
    return unicodedata.normalize("NFKC", commas(text)).replace("仟", "千")


_INT = r"(?:\d{1,3}(?:,\d{3})+|\d+)"


_CUR = "美元|美金|新台幣|台幣|人民幣|日圓|日元|日幣|歐元|港元|港幣|韓元"   # 與 legacy_evidence._ZH_CUR 相同(測試釘住)


_CJK_DIGIT = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CJK_D = "[一二兩三四五六七八九]"
#: 標準寫法的 1–9999:千>百>十由大到小、各至多一次,跳位要寫「零」(「一千零五」);「兩千五」「一百五」
#: 這類省略寫法、「七千八千」概數、「二〇〇」位值寫法都不算(外審 PR #92)。
_CJK_NUM = (rf"(?:{_CJK_D}千(?:{_CJK_D}百(?:{_CJK_D}十{_CJK_D}?|零{_CJK_D})?|零(?:{_CJK_D}十{_CJK_D}?|{_CJK_D}))?"
        rf"|{_CJK_D}百(?:{_CJK_D}十{_CJK_D}?|零{_CJK_D})?|{_CJK_D}?十{_CJK_D}?|{_CJK_D})")
#: 整段由大到小(兆→億→萬),後面**緊接元或幣別**才轉;前面是數字、小數點、英文字母、星期/序數的不轉
#: (「一點五億元」「Q4兩億元」「週三億光」「數十億」);「一萬五千元」「兩萬億元」「一兆五千萬元」也不轉(外審 PR #92)。
_CJK_AMOUNT = re.compile(rf"(?<![\d.．點A-Za-z零〇一二兩三四五六七八九十百千萬億兆數幾週周期拜初唯之第])"
                         rf"(?:({_CJK_NUM})兆)?(?:({_CJK_NUM})億)?(?:({_CJK_NUM})萬)?(?=元|{_CUR})")


def _cjk_int(text: str) -> int:
    total = current = 0
    for ch in text:
        if ch in _CJK_DIGIT:
            current = _CJK_DIGIT[ch]
        else:
            total, current = total + (current or 1) * {"十": 10, "百": 100, "千": 1000}[ch], 0
    return total + current


def cjk_amounts(text) -> str:
    """新聞來源裡國字寫的金額換成阿拉伯數字:「七千萬元」→「7000萬元」、「一億兩千萬元」→「1億2000萬元」。

    只用在**來源**那一側(報告本文不轉,避免多核對、標不回原文的位置)。12-21 實信:引用的自由時報寫
    「台北市由七千萬元提高至八千萬元」,撰稿寫「7,000 萬元」被標成「未核實」。整段不合標準寫法就原樣保留。"""
    def value(m) -> str:
        if not any(m.groups()) or (m.group(1) and m.group(3) and not m.group(2)):
            return m.group(0)
        return "".join(f"{_cjk_int(g)}{mag}" for g, mag in zip(m.groups(), "兆億萬") if g)
    return _CJK_AMOUNT.sub(value, str(text or ""))


_NOUN = "人次|人|用戶|戶|名|張|股|件|台|輛|支|次|位|個|顆|片|噸|桶|架|艘"
_LAST = r"(?:\d{1,4}|\d,\d{3})(?![\d.]|,\d)"
_FRAC = r"(?:\d{1,4}|\d,\d{3})(?:\.\d+)?(?![\d.]|,\d)"   # 「1兆217.31億元」(12-15 金管會資料)
#: 複合金額,由大到小、逐級相接:兆→億、億→萬、萬→千或個位(個位緊貼「萬」且後面是幣別;「602萬6955股」
#: 照舊讀成 602 萬)。前面是半形逗號時,後面剛好三位數才可能是千分位(「12/17,18億」的 18 不是;PR #84 外審)。
COMPOUND = re.compile(rf"({_CUR})?\s*(?<!\d)(?<!\d\.)(?<!\$)(?:(?<!\d,)|(?!\d{{3}}(?!\d)))(?:"
                      rf"((?:(?:{_INT}\s*兆\s*)?{_INT}\s*億\s*)?{_INT}\s*萬{_LAST})(千|(?=\s*(?:元|{_CUR})))"
                      rf"|((?:{_INT}\s*兆\s*)?{_INT}\s*億\s*{_FRAC})\s*(千萬|百萬|十萬|萬)"
                      rf"|({_INT}\s*兆\s*{_FRAC})\s*(千億|百億|十億|億))"
                      rf"\s*(元|{_CUR})?((?<=元)(?:{_CUR}))?\s*({_NOUN})?")


def mask(text: str) -> str:
    """把複合金額遮掉(長度不變):整串取代各段,來源的 18.8 億不能替「18 億」「8,000 萬」背書。"""
    return COMPOUND.sub(lambda m: "；" + " " * (len(m.group(0)) - 1), text)


def compounds(text: str) -> tuple[list[tuple], str]:
    """(複合金額, 遮掉它們的文字)。欄位與 legacy_evidence._QUANT 相同,原文數字保留整串(「18億8000」+「萬」)。"""
    if not re.search(r"[兆億萬]\s*\d", text):
        return [], text            # 多數新聞沒有複合金額,不必跑整套規則
    out = [(m.group(1) or "", *next((m.group(i), m.group(i + 1)) for i in (2, 4, 6) if m.group(i)),
            *(m.group(i) or "" for i in (8, 9, 10))) for m in COMPOUND.finditer(text)]
    return out, mask(text)


def exact(raw: str, mag: str, scale: dict) -> Decimal:
    """原文數字 × 量級;複合金額把各段相加(「18億8000」+「萬」= 18.8 億)。"""
    *head, last = re.split(r"(?<=[兆億萬])", re.sub(r"\s|,", "", raw))
    return sum((Decimal(p[:-1]) * int(scale[p[-1]]) for p in head), Decimal(last) * int(scale.get(mag, 1)))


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
    text = normalize(text)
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
    text = normalize(text)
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
