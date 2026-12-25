"""引用錯新聞時補上正確來源(2026-12-19 使用者選「自動補上正確來源」;12-19 實信美光營收數字對、引用錯,近 30 天約 13 次)。

金額或數量(不是漲跌幅、倍數)只在當天別則新聞找得到,而那則提到這一條的主體(名稱或代號)時,把那則的編號接在
這一條的引用後面(之後照常轉成連結),由呼叫端重新核對;補上的新聞也能替同一條的漲跌幅背書。純函式,不做網路呼叫。
12-26 實信再加兩種:國際事件沒有公司主體,改看標題是不是同一件事;整條忘了附編號的個股,要同一則新聞
對得上兩個以上的數字才補。
"""
from __future__ import annotations

import re

#: 條目主體:開頭的「美光（MU，」「台積電（2330，」「【金融｜台灣】中信金（2891，」。代號後面要接逗號與簡介,
#: 「（CNBC）」「（MOPS）」這類來源標記與「（OSAT）」這類縮寫不算(12-19 重播:句中有 20 種這樣的括號)。
_ENTITY = re.compile(r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9&\-]{1,11})\s*[（(]\s*([A-Z]{1,5}|\d{4,6}[A-Z]?)\s*[，,]")
LEAD = 40   # 主體要在條目開頭這麼多字之內(去掉 Markdown 與【類別】之後),句中順帶提到的公司不算
_ANCHOR = {"usd", "twd", "cny", "jpy", "eur", "hkd", "krw", "amt", "count"}   # 有量級的金額與數量才拿來找新聞
MAX_ADDED = 2   # 一條最多補幾則
#: 沒有公司主體的條目:粗體標題的相鄰兩字,要有這個比例出現在那則新聞的標題裡,才算同一件事。
SAME_EVENT = 0.5
_HEADLINE = re.compile(r"\*\*(?:【[^】]{0,20}】)?\s*([^*：:]{6,60})")


def _pairs(text: str) -> set[str]:
    return {text[i:i + 2] for i in range(len(text) - 1) if re.fullmatch(r"[\u4e00-\u9fff]{2}", text[i:i + 2])}


def same_event(block: str, title: str) -> bool:
    """條目標題與新聞標題講的是不是同一件事;標題太短(不到五組)容易撞字,不判。"""
    m = _HEADLINE.search(block)
    mine = _pairs(m[1]) if m else set()
    return len(mine) >= 5 and len(mine & _pairs(title)) / len(mine) >= SAME_EVENT


def entities(block: str) -> list[tuple[str, str]]:
    """這一條的主體(最多一個):條目開頭第一個「名稱（代號，簡介）」。"""
    head = re.sub(r"^[\s\-*]*(?:\*\*)?(?:【[^】]{0,20}】)?", "", block)
    m = _ENTITY.search(head)
    return [m.groups()] if m and m.start() <= LEAD else []


_EXCHANGE = r"(?:NYSE|NASDAQ|Nasdaq|AMEX|Amex)\s*[:：]\s*"   # 「(NYSE:C)」「(NASDAQ: MU)」


def _code(code: str) -> str:
    """代號的寫法。數字代號要寫成「(2330)」「2330-TW」,否則「2002年」「營收 2330 億元」都算提到(外審 PR #86);
    一兩個字母的英文代號(Type-C、F-16)要寫成「(C)」「C-US」「NYSE: C」,其餘前後不接英數字(外審 PR #87 試審)。"""
    c, b = re.escape(code), r"(?![A-Za-z0-9])"
    if code[:1].isdigit():
        return rf"[（(]\s*{c}\s*[）)]|(?<![\d.]){c}[-.]TWO?(?![A-Za-z])"
    if len(code) <= 2:
        return rf"[（(]\s*(?:{_EXCHANGE})?{c}\s*[）)]|(?<![A-Za-z0-9]){c}[-.]US(?![A-Za-z])|{_EXCHANGE}{c}{b}"
    return rf"(?<![A-Za-z0-9]){c}{b}"


def _name(name: str) -> list[str]:
    """名稱的寫法:整個名稱與最後一個連接詞後那段(「輝達與台積電」→「台積電」);英文名前後不接英數字。
    不任意截頭(「Broadcom」→「com」撞別家新聞,外審 PR #87 試審);「和」常在名稱裡(東和鋼鐵),不切(外審 PR #88)。"""
    parts = dict.fromkeys(n for n in (name, re.split(r"[與及跟、/]", name)[-1]) if len(n) >= 2)
    return [rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])" if n.isascii() else re.escape(n) for n in parts]


def mentions(text: str, subjects: list[tuple[str, str]]) -> bool:
    """新聞是否提到這一條的主體(名稱或代號)。認不出就不補,寧可少補。"""
    return any(any(re.search(p, text) for p in _name(name)) or re.search(_code(code), text)
               for name, code in subjects)


def _backs(claim: tuple, quantities: list[tuple], supported) -> bool:
    """寫了量詞的數量要同一個量詞:「18.1 萬人」不能由「18.1 萬台」補來源(外審 PR #86)。"""
    return bool(supported(claim, [q for q in quantities if claim[2] != "count" or q[2] != "count" or q[4] == claim[4]]))


def _hits(claims: list[tuple], quantities: list[tuple], supported) -> int:
    """對得上幾個**不同**的數字:標題與內文重複的「34.7 億」「34.70 億元」只算一個(外審 PR #116)。"""
    return len({f"{c[1]:.2e}" for c in claims if _backs(c, quantities, supported)})


def _anchor(claim: tuple) -> bool:
    """要有量級:沒有量級的股價(「2,155.39 元」)在 0.5% 容許誤差內太容易撞到別則新聞的數字(12-19 重播)。"""
    return claim[2] in _ANCHOR and claim[1] > 0 and bool(claim[3])   # (原文, 數值, 種類, 量級, …)


def add(block: str, claims: list[tuple], sources: dict, text_of, supported, id_rx, title_of=lambda i: "") -> tuple[str, list[str]]:
    """回傳(補上編號的條目, 補上的編號)。呼叫端重新核對時,補上的新聞的數字要先過 `strict`。

    `claims` 是只在別則新聞找得到的數字,`sources` 是 編號 → 那則新聞的數字,`text_of(編號)` 是新聞原文、`title_of` 是標題,
    `supported(數字, 數字表)` 判斷對不對得上。沒有引用又看不出主體的條目不補;出錯就不補
    (只影響這一條;不可讓整封信的來源連結一起退回原文)。"""
    try:
        return _add(block, claims, sources, text_of, supported, id_rx, title_of)
    except Exception as exc:   # noqa: BLE001
        print(f"::warning::evidence_autocite_failed:{type(exc).__name__}", flush=True)
        return block, []


def _add(block, claims, sources, text_of, supported, id_rx, title_of):
    cited = id_rx.findall(block)
    # 接在登錄過的編號後面:接在不明的「[CNBC][N99]」後面會被標成 CNBC(外審 PR #87 試審)
    ends, subjects = [m.end() for m in id_rx.finditer(block) if m.group(1) in sources], entities(block)
    if not ends and (cited or not subjects):   # 只有不明編號,或沒編號又認不出主體
        return block, []
    need = 1 if ends else 2   # 整條沒附來源:同一則要對得上兩個以上的數字
    related = (lambda i: mentions(text_of(i), subjects)) if subjects else (lambda i: same_event(block, title_of(i)))
    added: list[str] = []
    left = list(claims)
    while len(added) < MAX_ADDED and any(_anchor(c) for c in left):
        anchors = [c for c in left if _anchor(c)]
        best = max(((_hits(left, qs, supported), -int(i[1:]), i) for i, qs in sources.items()
                    if i not in cited and i not in added and any(_backs(a, qs, supported) for a in anchors)
                    and _hits(left, qs, supported) >= (1 if added else need) and related(i)), default=None)
        if best is None:
            break
        added.append(best[2])
        left = [c for c in left if not _backs(c, sources[best[2]], supported)]
    if not added:
        return block, []
    # 沒有引用可接時放在條目最後,但要在分級以外的方括號之前:接在「[經濟日報]」「[本報行情統計]」後面會變成那個字的連結
    ends = ends or [re.search(r"(?:\s*\[(?![A-D] ?級)[^\[\]\n]*\])*\s*$", block).start()]
    return block[:ends[-1]] + "".join(f"[{i}]" for i in added) + block[ends[-1]:], added


def strict(quantities: list[tuple]) -> list[tuple]:
    """補上的新聞的數量帶著量詞比對(種類寫成「count:台」):核對器比數量不看量詞,新聞因營收對上而補上時,
    不能順便讓「18.1 萬台」替「18.1 萬人」背書,也不能拿來算「是去年的 2 倍」(外審 PR #86 第 2、3 輪)。"""
    return [(*q[:2], f"count:{q[4]}", *q[3:]) if q[2] == "count" else q for q in quantities]
