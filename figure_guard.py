"""寄出前核對分析文字與本報自己的數字,不一致就改正(使用者 2026-12-24:「寄出前自動核對：改正」)。

表格與預測由 Python 算,文字由模型寫。12/24 實信:台積電預估 -1.1%,判斷標題卻寫「開盤小高」;
立場是中性,下面又寫「偏空判斷推翻」。這裡只改寫法固定、答案唯一的四種,其餘原樣:
  1. 單日漲跌的數字和行情表相同、方向卻寫反;
  2. 開盤方向(開高、小低…)與開盤預測相反;
  3. 引用的開盤估計點位、合理價與預測表不同;
  4. 用本報沒有的立場稱呼自己的判斷。
以 158 封存檔重播定出範圍:數字也不同的多半在說別天或別家公司,改了反而錯,所以不動;條件句
(若、站上、開高不追)與新聞連結文字也不動。純文字處理;失敗回原文 —— 晨報不可斷。
"""
from __future__ import annotations

import re

_ENTITY = {"SOX": r"費半|費城半導體(?:指數)?", "TSM": r"(?:台積電|TSM)\s*ADR|(?<![\w士])ADR", "TAIEX": r"加權(?:指數)?",
           "NIGHT": r"夜盤(?:台指期)?", "NDX": r"那斯達克\s*100", "GSPC": r"S&P\s*500|標普\s*500", "VIX": r"VIX"}
_UP = "上漲|大漲|收漲|勁揚|反彈|上揚|彈升|漲"
_DOWN = "下跌|大跌|收跌|重挫|回落|急跌|再跌|跌"
_FLIP = {"上漲": "下跌", "大漲": "大跌", "收漲": "收跌", "勁揚": "重挫", "反彈": "回落", "上揚": "回落", "彈升": "回落", "漲": "跌",
         "下跌": "上漲", "大跌": "大漲", "收跌": "收漲", "重挫": "大漲", "回落": "上漲", "急跌": "大漲", "再跌": "上漲", "跌": "漲"}
_DAY = r"單日|昨日|昨天|昨夜|昨晚|隔夜"
_CLAIM = re.compile(
    "(?P<name>" + "|".join(f"(?P<{key}>{pattern})" for key, pattern in _ENTITY.items()) + r")\s*(?P<mid>(?:" + _DAY + r"|再|續|也|則|又|\s){0,3})"
    r"(?:(?P<verb>" + _UP + "|" + _DOWN + r")(?:幅|了|約)?\s*|(?P<sign>[+\-−]))(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>[%％])")
#: 句子裡有這些字就不是「昨天發生的事實」,或說的是別天。
_SKIP = re.compile(r"若|如果|一旦|除非|逾|超過|以上|以下|低於|高於|至少|門檻|盤中|一度|盤前|盤後|期指|期貨|上次|前次|前天|前一|先前|"
                   r"預估|預期|可能|累計|週|月|年|五日|5 日|日來|情境|\d+/\d+")
_OPENING = re.compile(r"(?P<lead>開盤[^。；，,、\n｜|]{0,3}?)(?P<small>[小偏略微])(?P<way>[高低])(?!走|不|勿|別|時)|(?<![公離召展攤])開(?P<way2>[高低])(?![走於不勿別時])")
_OPENING_SKIP = re.compile(r"若|如果|一旦|能否|是否|昨|前一|上週|上次|美股|費半|日經|日股|韓股|KOSPI|那斯達克|標普|陸股|港股|歐股")
_TSMC = re.compile(r"2330|台積電(?!\s*ADR)")
_MARKET = re.compile(r"加權|大盤|台股|指數")
_LEVEL = (("TAIEX", re.compile(r"(加權(?:指數)?[^。；，,\n｜|]{0,10}(?:估計?|預估)[^。；，,\n｜|\d]{0,8})(\d{2},?\d{3}(?:\.\d+)?)(\s*點)")),
          ("2330", re.compile(r"((?:2330|台積電)[^。；，,\n｜|\d]{0,8}合理(?:參考)?(?:價|中樞)[^。；，,\n｜|\d]{0,6})(\d,?\d{3}(?:\.\d+)?)(\s*元)")))
_LEVEL_SKIP = re.compile(r"若|站|破|守|低於|高於|以上|以下|上方|下方|上緣|下緣|支撐|壓力|上次|昨|原本|前次|區間")
_OWN = re.compile(r"(偏多|偏空)(?=(?:的)?(?:判斷|立場)(?:就|即|便)?(?:被)?(?:推翻|失效|不成立|成立))")
#: 這一句前面說的是假設、別天,或在問問題:句子裡的數字不是今天的事實。
_IF = re.compile(r"若|如果|一旦|除非|假如|假設|倘|要是|能否|是否")
_PAST = re.compile(r"昨|前天|前一|前次|上次|上週|原本|先前|當時|回測|\d+/\d+")
#: 「偏空判斷推翻」前面只有這些字,才確定說的是本報自己的判斷(「外資的偏空判斷失效」不是)。
_SELF = re.compile(r"(?:則|那麼|此時|就|代表|表示|即|本報|系統|我們|目前|今日|今天|的|這個|原|整體|「|[\s*#>\-•｜|])*")
#: 同一句前面提到別人(「外資表示：偏空判斷失效」),就是別人的看法。
_OTHERS = re.compile(r"外資|投信|自營商|法人|券商|投行|機構|分析師|市場人士|專家|媒體|大摩|小摩|高盛|花旗|美銀|瑞銀|表示|認為|指出|主張|看法")
#: 沒寫主詞的開盤方向,前面只能是這些字;出現別的字就可能是別家公司。
_NO_SUBJECT = re.compile(r"(?:今日|今天|今早|預估|預期|預計|估計|研判|可能|傾向|偏向|模型|判斷|結論|[一二三]|則|將|會|應|[\s*#>\-•｜|:：，,1-3])*")
_LINK = re.compile(r"\[[^\]\n]*\]\([^)\n]*\)")
#: 漲跌小於這個幅度(百分點)不判方向;開盤預測小於 `_FLAT` 視為平盤。
_PCT_GAP, _FLAT = 0.15, 0.3


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def facts(quotes: dict, predictions: dict | None = None) -> dict:
    """本報的權威數字:行情表的單日漲跌、開盤預測、系統立場。"""
    import market_table
    day = {row["key"]: row["d1"] for _, rows in market_table.rows(quotes) for row in rows if not row["rate"]}
    day["NIGHT"] = _num((quotes.get("NIGHT_TXF") or {}).get("night_pct"))
    taiex, tsmc = quotes.get("TAIEX_PRED") or {}, predictions or {}
    level = {"TAIEX": (_num(taiex.get("pred_open")), _num(taiex.get("last_close"))),
             "2330": (_num(tsmc.get("mid")), _num(tsmc.get("last_2330")))}
    return {"day": day, "level": level, "stance": str((quotes.get("STANCE_PY") or {}).get("label") or "")}


def _clause(text: str, start: int, end: int, stops: str = "。；;\n｜|") -> str:
    left = max(text.rfind(ch, 0, start) for ch in stops) + 1
    rights = [i for i in (text.find(ch, end) for ch in stops) if i >= 0]
    return text[left:min(rights, default=len(text))]


def _before(text: str, start: int, stops: str = "。；;\n") -> str:
    """同一句裡、這個寫法之前的文字。"""
    return text[max(text.rfind(ch, 0, start) for ch in stops) + 1:start]


def _in_link(text: str, position: int) -> bool:
    return any(m.start() <= position < m.end() for m in _LINK.finditer(text))


def _not_our_forecast(text: str, start: int) -> bool:
    """這一句前面說的是假設、別天或別人的看法,不是本報今天的預測。"""
    before = _before(text, start)
    return bool(_IF.search(before) or _PAST.search(before) or _OTHERS.search(before))


def _day_claims(text: str, day: dict, log: list) -> str:
    def fix(m: re.Match) -> str:
        key = next(k for k in _ENTITY if m[k])
        truth = day.get(key)
        near = _clause(text, m.start(), m.end(), "。；;\n｜|，,、")
        if truth is None or _SKIP.search(near) or _IF.search(_before(text, m.start())) or _in_link(text, m.start()):
            return m[0]
        down = bool(m["verb"] and re.fullmatch(_DOWN, m["verb"])) or bool(m["sign"] and m["sign"] != "+")
        said = -float(m["number"]) if down else float(m["number"])
        if said * truth >= 0 or abs(truth) < _PCT_GAP or abs(abs(said) - abs(truth)) > _PCT_GAP / 3:
            return m[0]
        log.append(m[0])
        at = m.start("sign") if m["sign"] else m.start("verb")
        word = ("+" if truth > 0 else "-") if m["sign"] else _FLIP[m["verb"]]
        return text[m.start():at] + word + text[at + len(m["sign"] or m["verb"]):m.end()]
    return _CLAIM.sub(fix, text)


def _openings(text: str, level: dict, log: list) -> str:
    moves = {k: (pred / last - 1) * 100 if pred and last else None for k, (pred, last) in level.items()}

    def fix(m: re.Match) -> str:
        clause = _clause(text, m.start(), m.end())
        if _OPENING_SKIP.search(clause) or _not_our_forecast(text, m.start()) or _in_link(text, m.start()):
            return m[0]
        if _TSMC.search(clause):
            known = [moves["2330"]] + ([moves["TAIEX"]] if _MARKET.search(clause) else [])
        elif _MARKET.search(clause):
            known = [moves["TAIEX"]]
        elif _NO_SUBJECT.fullmatch(_before(text, m.start(), "。；;\n｜|")):
            known = list(moves.values())
        else:
            return m[0]     # 「聯發科今日開高」:本報沒有這家公司的預測
        sign = 1 if (m["way"] or m["way2"]) == "高" else -1
        if any(v is None or abs(v) < _FLAT or v * sign > 0 for v in known):
            return m[0]
        log.append(m[0])
        return m[0][:-1] + ("低" if sign > 0 else "高")
    return _OPENING.sub(fix, text)


def _levels(text: str, level: dict, log: list) -> str:
    for key, pattern in _LEVEL:
        pred = level[key][0]

        def fix(m: re.Match, pred=pred) -> str:
            said = float(m[2].replace(",", ""))
            if not pred or not 0.001 < abs(said / pred - 1) < 0.1 or _LEVEL_SKIP.search(m[1]) or _LEVEL_SKIP.match(text[m.end():]):
                return m[0]
            if _not_our_forecast(text, m.start()) or _in_link(text, m.start()):
                return m[0]
            log.append(m[0])
            return f"{m[1]}{pred:,.0f}{m[3]}"
        text = pattern.sub(fix, text)
    return text


def correct(text: str, known: dict) -> tuple[str, list]:
    """回傳 (改正後文字, 改了哪些原文)。"""
    log: list = []
    text = _day_claims(text, known["day"], log)
    text = _openings(text, known["level"], log)
    text = _levels(text, known["level"], log)

    def own(m: re.Match) -> str:
        if (not known["stance"] or m[1] == known["stance"] or _in_link(text, m.start())
                or _OTHERS.search(_before(text, m.start())) or not _SELF.fullmatch(_before(text, m.start(), "。；;\n，,、：:"))):
            return m[0]
        log.append(text[m.start():m.end() + 6])
        return "上述"
    return _OWN.sub(own, text), log


def safe(text: str, quotes: dict, predictions: dict | None = None) -> str:
    """呼叫端用這個;每一處更正都寫進執行紀錄。"""
    try:
        import day_words
        import futures_desk
        import record_words
        fixed, log = correct(str(text or ""), facts(quotes, predictions))
        fixed, records = record_words.correct(fixed, quotes.get("MACRO"))   # 「一年新高」要是真的(12-27)
        fixed, turned = futures_desk.correct(fixed, quotes.get("TAIFEX_OI"))   # 外資淨空的增減寫反(12-28)
        fixed, days = day_words.correct(fixed, quotes)      # 日期配錯收盤、把昨天寫成「前日」(12-31)
        log += records + turned + days
        for item in log[:10]:
            print(f"::warning::figure_guard_corrected:{item}", flush=True)
        return fixed
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::figure_guard_failed:{type(exc).__name__}", flush=True)
        return text
