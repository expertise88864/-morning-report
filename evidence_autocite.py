"""引用錯新聞時補上正確來源(2026-12-19 使用者選「自動補上正確來源」)。

12-19 實信:美光「上季營收 636 億美元」數字正確,出自鉅亨另一則新聞,撰稿模型卻只引用兩則沒寫營收的
新聞,讀者點連結找不到這個數字,品質告警「查其他新聞」。這種情況近 30 天約 13 次。

數字是金額或數量(不是漲跌幅、倍數),只在當天別則新聞找得到,而且那則提到這一條的主體(名稱或代號)
時,把那則的編號接在這一條的引用後面(之後照常轉成連結),由呼叫端重新核對。漲跌幅太容易撞數字,
不拿來找新聞;但補上的新聞也能替同一條的漲跌幅背書。純函式,不做網路呼叫。
"""
from __future__ import annotations

import re

#: 條目主體:開頭的「美光（MU，」「台積電（2330，」「【金融｜台灣】中信金（2891，」。代號後面要接逗號與簡介,
#: 「（CNBC）」「（MOPS）」這類來源標記與「（OSAT）」這類縮寫不算(12-19 重播:句中有 20 種這樣的括號)。
_ENTITY = re.compile(r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9&\-]{1,11})\s*[（(]\s*([A-Z]{1,5}|\d{4,6}[A-Z]?)\s*[，,]")
#: 主體要在條目開頭這麼多字之內(去掉 Markdown 與【類別】之後),句中順帶提到的公司不算。
LEAD = 40
#: 拿來找新聞的數字:有量級的金額與數量(「636 億美元」「18.1 萬人」)。
_ANCHOR = {"usd", "twd", "cny", "jpy", "eur", "hkd", "krw", "amt", "count"}
#: 一條最多補幾則。
MAX_ADDED = 2


def entities(block: str) -> list[tuple[str, str]]:
    """這一條的主體(最多一個):條目開頭第一個「名稱（代號，簡介）」。"""
    head = re.sub(r"^[\s\-*]*(?:\*\*)?(?:【[^】]{0,20}】)?", "", block)
    m = _ENTITY.search(head)
    return [m.groups()] if m and m.start() <= LEAD else []


def _code(code: str) -> str:
    """代號的寫法。英文代號前後不接英數字(「MU-US」算,「MUSK」不算);數字代號要寫成代號的樣子
    (「(2330)」「2330-TW」),否則「2002年」「營收 2330 億元」「（2330.5 億元）」都會被當成提到這家公司(外審 PR #86)。"""
    c = re.escape(code)
    return (rf"[（(]\s*{c}\s*[）)]|(?<![\d.]){c}[-.]TWO?(?![A-Za-z])" if code[:1].isdigit()
            else rf"(?<![A-Za-z0-9]){c}(?![A-Za-z0-9])")


def mentions(text: str, subjects: list[tuple[str, str]]) -> bool:
    """新聞是否提到這一條的主體:名稱出現(名稱前面可能黏著別的字,「與台積電」也認「台積電」,至少三個字),
    或代號(見 `_code`)。"""
    return any(any(name[k:] in text for k in range(len(name) - min(3, len(name)) + 1))
               or re.search(_code(code), text) for name, code in subjects)


def _backs(claim: tuple, quantities: list[tuple], supported) -> bool:
    """寫了量詞的數量要同一個量詞:「18.1 萬人」不能由「18.1 萬台」補來源(外審 PR #86)。"""
    if claim[2] == "count":
        quantities = [q for q in quantities if q[2] != "count" or q[4] == claim[4]]
    return bool(supported(claim, quantities))


def _anchor(claim: tuple) -> bool:
    """要有量級:沒有量級的股價(「2,155.39 元」)在 0.5% 容許誤差內太容易撞到別則新聞的數字(12-19 重播)。"""
    _, value, kind, mag, *_ = claim
    return kind in _ANCHOR and value > 0 and bool(mag)


def add(block: str, claims: list[tuple], sources: dict, text_of, supported, id_rx) -> tuple[str, list[str]]:
    """回傳(補上編號的條目, 補上的編號)。呼叫端重新核對時,補上的新聞的數字要先過 `strict`。

    `claims` 是只在別則新聞找得到的數字,`sources` 是 編號 → 那則新聞的數字,`text_of(編號)` 是新聞原文,
    `supported(數字, 數字表)` 判斷對不對得上。沒有引用(無處可接)或看不出主體的條目不補。
    出錯就不補(只影響這一條;不可讓整封信的來源連結一起退回原文)。"""
    try:
        return _add(block, claims, sources, text_of, supported, id_rx)
    except Exception as exc:   # noqa: BLE001
        print(f"::warning::evidence_autocite_failed:{type(exc).__name__}", flush=True)
        return block, []


def _add(block, claims, sources, text_of, supported, id_rx):
    cited = id_rx.findall(block)
    subjects = entities(block)
    if not cited or not subjects:
        return block, []
    added: list[str] = []
    left = list(claims)
    while len(added) < MAX_ADDED and any(_anchor(c) for c in left):
        anchors = [c for c in left if _anchor(c)]
        best = max(((sum(_backs(c, qs, supported) for c in left), -int(i[1:]), i) for i, qs in sources.items()
                    if i not in cited and i not in added and any(_backs(a, qs, supported) for a in anchors)
                    and mentions(text_of(i), subjects)), default=None)
        if best is None:
            break
        added.append(best[2])
        left = [c for c in left if not _backs(c, sources[best[2]], supported)]
    if not added:
        return block, []
    end = list(id_rx.finditer(block))[-1].end()
    return block[:end] + "".join(f"[{i}]" for i in added) + block[end:], added


def strict(quantities: list[tuple]) -> list[tuple]:
    """補上的新聞的數量帶著量詞比對(種類寫成「count:台」):核對器比數量不看量詞,新聞因營收對上而補上時,
    不能順便讓「18.1 萬台」替「18.1 萬人」背書,也不能拿來算「是去年的 2 倍」(外審 PR #86 第 2、3 輪)。"""
    return [(*q[:2], f"count:{q[4]}", *q[3:]) if q[2] == "count" else q for q in quantities]
