"""證據核對前的整理:引用寫法統一,以及兩種不在新聞原句裡的依據(2026-12-25 實信)。

  * `citations`:模型把兩個編號寫進同一個括號(`[鉅亨美股][N1／N168]`)或跟媒體名寫在一起
    (`[N105／台視]`),核對認不得,編號就印在信裡。先拆成一個括號一個編號。
  * `headline_currency`:條目標題寫了「1.3 兆元人民幣」,內文接著寫「7,336 億元」—— 原文是人民幣 7,336 億元,
    被當成新台幣而標未核實。
  * `lots`:「外資 30 日累積賣超 13.1 萬張」是本報自己的統計,提示詞給過,新聞裡當然查不到。
純函式,不做網路呼叫。
"""
from __future__ import annotations

import re

_BRACKET = re.compile(r"\[([^\[\]\n]{1,60})\](?!\()")
_SPLIT = re.compile(r"\s*[／/、,，;；|｜]\s*|\s+(?=N\d)|(?<=\d)\s+")
_CODE = re.compile(r"N\d{1,4}")
#: 緊接在引用後面、整個括號只有編號才算:「2 奈米（N2）」是製程。
_ONE = r"[（(]\s*N\d{1,4}(?:\s*[／/、,，]\s*N\d{1,4})*\s*[）)]"
_PAREN = re.compile(rf"(?<=\])\s*{_ONE}(?:\s*[／/、,，]?\s*{_ONE})*")
_JOINED = re.compile(r"(\[N\d{1,4}\])\s*[／/、,，]\s*(?=\[N\d{1,4}\])")


def citations(text: str, known) -> str:
    """`[媒體][N1／N168]`、`[N105／台視]`、`[媒體]（N1）` → `[媒體][N1][N168]`。認不得的括號原樣保留。"""
    def split(m: re.Match) -> str:
        parts = [p for p in _SPLIT.split(m[1].strip()) if p]
        ids = [p for p in parts if _CODE.fullmatch(p)]
        if not ids or not any(known(i) for i in ids):
            return m[0]
        media = "／".join(p for p in parts if p not in ids)
        return (f"[{media}]" if media else "") + "".join(f"[{i}]" for i in dict.fromkeys(ids))
    text = _PAREN.sub(lambda m: "".join(f"[{i}]" for i in _CODE.findall(m[0]))
                      if any(known(i) for i in _CODE.findall(m[0])) else m[0], str(text or ""))
    return _JOINED.sub(r"\1", _BRACKET.sub(split, text))


def headline_currency(text: str, foreign: dict, quantities) -> str | None:
    """條目第一句明寫、且全條唯一的外幣種類;出現新台幣或第二種外幣就回 None。"""
    if re.search(r"新?[台臺]幣|NT\$|TWD", text):
        return None
    foreign_kinds = set(foreign.values())

    def found(part: str) -> set:
        return {q[2] for q in quantities(part) if q[2] in foreign_kinds}
    head = found(re.split(r"[。；;！？\n]", text.strip(), maxsplit=1)[0])
    return head.pop() if len(head) == 1 and found(text) == head else None


_HOUSE_LOTS = (("外資", "foreign"), ("投信", "invest"), ("自營商", "dealer"))


def lots(block: str, quotes) -> str:
    """這一條提到的個股,本報統計的法人買賣超張數寫成句子;方向(買超/賣超)與期間要和條目寫的一致。"""
    rows = (quotes or {}).get("TW_UNIVERSE_SNAPSHOT") or []
    out = []
    for row in rows if isinstance(rows, list) else []:
        code = str(row.get("code") or "") if isinstance(row, dict) else ""
        if not code or not re.search(rf"(?<![\d.,]){re.escape(code)}(?![\d.,%])", block):
            continue
        for name, key in _HOUSE_LOTS:
            for suffix, period in (("_30d_lot", r"30\s*日"), ("_lot", "")):
                value = row.get(key + suffix)
                side = "買超" if isinstance(value, (int, float)) and value > 0 else "賣超"
                if (isinstance(value, (int, float)) and value and name in block and side in block
                        and re.search(period, block)):
                    out.append(f"{name}{side} {abs(value):,.0f} 張")
    return "；".join(out)


def house(block: str, quotes) -> str:
    """本報給模型的統計裡,這一條用得到的數字(個股張數、全市場金額與美債利率)。"""
    import big_day
    import market_facts
    facts = (quotes or {}).get("MARKET_FACTS") if isinstance(quotes, dict) else None
    return "；".join(x for x in (lots(block, quotes), market_facts.backing(block, facts), big_day.backing(block, quotes)) if x)
