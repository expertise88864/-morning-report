"""備援路徑的逐句證據核對(使用者 2026-10-30:「備援如何增加證據正確性」)。

備援提示詞裡每則新聞前面掛一個編號 `[N12]`,模型引用時寫 `[媒體][N12]`。
寫完之後 Python 逐條核對:

  * 有沒有附編號、編號是不是真的存在;
  * 句子裡的金額／漲跌幅是否出現在**它引用的那則新聞**或行情資料裡;

核對完把 `[媒體][N12]` 換成可點的原文連結(編號不得漏進信)。
**前一週只記錄、不刪**(使用者選定):不通過的條目列進品質告警,
確認誤判率低之後把 `OBSERVE_ONLY` 改成 False 才會整條拿掉。
純函式加一份本班的編號表,不做網路呼叫;任何錯誤都退回原文 —— 晨報不可斷。
"""
from __future__ import annotations

import re

import evidence_autocite
import evidence_context
import evidence_units

#: 2026-10-30 使用者:「先觀察一週再刪」。改成 False 之後,不通過的條目整條不寄。
OBSERVE_ONLY = True
#: 2026-11-10 使用者:任何素材(新聞、行情、官方營收財報)都對不到的數字,在數字後面標出來。
MARK = "（未核實）"
#: 要核對的段落(標題開頭)。十、台灣本地動態的素材沒有編號,不核。
AUDITED = ("七、", "七之二", "八、", "九、")
EXAMPLES = 5

_REGISTRY: dict[str, dict] = {}
_BY_KEY: dict[str, str] = {}
_ID = re.compile(r"\[(N\d{1,4})\]")
_CITE = re.compile(r"(?:\[(?!N\d{1,4}\])([^\[\]\n]{1,24})\])?((?:\s*\[N\d{1,4}\])+)")
#: 幣別 → 種類(中英文、寫在數字前或後都認;外幣各自一類,日圓不能替美元背書)。PR #34 外審第四輪。
_CURRENCY = {"美元": "usd", "美金": "usd", "us$": "usd", "$": "usd", "usd": "usd", "dollar": "usd", "dollars": "usd",
             "us dollar": "usd", "us dollars": "usd", "新台幣": "twd", "台幣": "twd", "nt$": "twd", "twd": "twd",
             "ntd": "twd", "元": "twd", "人民幣": "cny", "yuan": "cny", "日圓": "jpy", "日元": "jpy", "日幣": "jpy",
             "yen": "jpy", "歐元": "eur", "euro": "eur", "euros": "eur", "港元": "hkd", "港幣": "hkd", "韓元": "krw"}
_ZH_CUR = "美元|美金|新台幣|台幣|人民幣|日圓|日元|日幣|歐元|港元|港幣|韓元"
#: 幣別 + 數字 + 量級 + 單位 + 量詞。數字前只排除數字本身(「大增50%」緊貼中文也要抓到;PR #34 外審)。
#: 量級含「5千億」「3百萬」(12-15 實信:「營收破5千億」曾被讀成 5 千);幣別也可緊貼在「元」後(「1 億元人民幣」)。
#: 數字後面接「年／月／日」是日期,不是前面那個幣別的金額(12-17 實信:「數位人民幣 2025 年」)。
_QUANT = re.compile(rf"({_ZH_CUR})?\s*(?<![\d.,])(\d[\d,]*(?:\.\d+)?){evidence_units.NOT_DATE}\s*(千億|百億|十億|千萬|百萬|十萬|兆|億|萬|千)?\s*"
                    rf"(%|{_ZH_CUR}|元|倍|bp|個基點)?((?<=元)(?:{_ZH_CUR}))?\s*(人次|人|用戶|戶|名|張|股|件|台|輛|支|次|位|個|顆|片|噸|桶|架|艘)?")
#: 英文來源:「$200」「US$38 billion」「200 million dollars」「3 percent」(中文轉述成「200美元」「380億美元」)。
_EN = re.compile(r"(US\$|NT\$|\$|USD|TWD|NTD)?\s?(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\s*"
                 r"(trillion|billion|million|thousand|percent|bn|tn)?\s*(US dollars?|dollars?|USD|TWD|NTD|yuan|yen|euros?)?\b",
                 re.I)
_SCALE = {"兆": 1e12, "億": 1e8, "萬": 1e4, "千": 1e3, "千億": 1e11, "百億": 1e10, "十億": 1e9, "千萬": 1e7, "百萬": 1e6, "十萬": 1e5,
          "trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "thousand": 1e3}
_KIND = {"%": "pct", "倍": "x", "bp": "bp", "個基點": "bp"}
#: 單位要對得上才算有根據(「3,300 億元」不能替「3,300 兆元」背書;PR #34 外審)。
#: 「2億用戶」「200 million users」是數量不是金額,不能替「2億美元」背書(PR #34 外審第三輪)。
_MONEY = set(_CURRENCY.values())
_COMPATIBLE = {"pct": {"pct"}, "x": {"x"}, "bp": {"bp"}, "count": {"count"}, "amt": _MONEY | {"amt"},
               **{k: {k, "amt"} for k in _MONEY}}
#: 只認括號裡的來源標記;正文提到表名不算(PR #64 外審)。
_HOUSE = re.compile(r"[（(\[]\s*(?:本報(?:類股|行情)統計|本報總經(?:表|指標)|類股熱度表)\s*[）)\]]")   # 總經:12-04 實信 WTI
_META = re.compile(r"\[[A-C] 級[^\]]*\]|\*\*\[[^\]]*\]\*\*|\]\(https?://[^)\s]+\)")


def reset() -> None:
    _REGISTRY.clear()
    _BY_KEY.clear()


def fresh_ids(news):
    """組備援提示詞的起點:編號表重來(同一則新聞在同一份提示詞裡永遠同一號)。"""
    reset()
    return news or []


def tag(item) -> str:
    """備援提示詞裡這則新聞的編號(`[N12] `);同一則新聞整班同一號。
    觀測站公告全部共用同一個網址,身分要連標題、代號、時間一起看(PR #34 外審)。"""
    if not isinstance(item, dict):
        return ""
    key = "|".join(str(item.get(k) or "").strip() for k in ("link", "url", "title", "code", "published"))
    if not key.strip("|"):
        return ""
    if key not in _BY_KEY:
        _BY_KEY[key] = f"N{len(_BY_KEY) + 1}"
        _REGISTRY[_BY_KEY[key]] = item
    return f"[{_BY_KEY[key]}] "


def known(evidence_id: str) -> bool:
    return evidence_id in _REGISTRY


def _quantities(text, *, bare: bool = False) -> list[tuple[str, float, str, str, str]]:
    """(原文數字, 換算後的值, 種類, 量級, 單位), 例如「3,300 億元」→ ("3,300", 3.3e11, "twd", "億", "元")。
    `bare=False` 只回有量級或單位的(句子裡的「第3季」「10月」不算)。"""
    out, text = [], evidence_units.normalize(text)   # 觀測站寫「仟元」
    chained, text = evidence_units.compounds(text)   # 「18億8000萬美元」是一個數字(12-17 實信)
    for pre, raw, mag, unit, post, noun in chained + _QUANT.findall(text):
        pre = pre or post
        if not (pre or mag or unit or bare):
            continue
        # 「人民幣100億元」的「元」跟著前面的幣別;沒有幣別的量級看後面是不是量詞(「2億用戶」)
        money = _CURRENCY.get(pre) if pre and unit in ("", "元") else _CURRENCY.get(unit)
        kind = _KIND.get(unit) or money or ("count" if noun else "amt" if mag else "")
        out.extend((raw, value, kind, mag, unit or noun or pre) for value in _scaled(raw, mag))
    for pre, raw, mag, post in _EN.findall(text):
        mag, cur = mag.lower(), (pre or post).lower()
        if not (cur or mag):
            continue
        kind = "pct" if mag == "percent" else _CURRENCY.get(cur, "count")   # 沒有幣別的 million 是數量
        mag = "" if mag == "percent" else mag
        out.extend((raw, value, kind, mag, pre or post) for value in _scaled(raw, mag))
    return out


def _scaled(raw: str, mag: str) -> list[float]:
    try:
        return [float(evidence_units.exact(raw, mag, _SCALE))]
    except ArithmeticError:
        return []


def _item_text(item: dict) -> str:
    return " ".join(str(item.get(k) or "") for k in ("title", "summary", "excerpt", "fulltext"))


class _Yi(float):
    """欄位名以 `_yi` 結尾的行情數字(單位是億元,例如類股成交 value_yi)。"""


def _market_values(quotes, budget: int = 20000) -> list[float]:
    """行情資料裡的數字(漲跌幅寫成「跌 3.2%」時資料是 -3.2,取絕對值)。"""
    out, stack, seen = [], [quotes], 0   # 11-16 實信:類股法人買超 71.1 億排在上限之後,被標成未核實
    while stack and seen < 400000:
        node, seen = stack.pop(), seen + 1
        if isinstance(node, dict):
            stack.extend(_Yi(abs(v)) if str(k).endswith("_yi") and isinstance(v, (int, float)) and not isinstance(v, bool)
                         else v for k, v in node.items() if not str(k).startswith("NEWS"))
        elif isinstance(node, (list, tuple)):
            stack.extend(node[:200])
        elif isinstance(node, _Yi):
            out.append(node)   # 以億為單位的欄位不多,全收
        elif isinstance(node, (int, float)) and not isinstance(node, bool) and len(out) < budget:
            out.append(abs(float(node)))
    return out


def _supported(claim: tuple, pool: list[tuple], market: list[float] = (), *, headcount: bool = True) -> bool:
    """「13%」可對 12.6～13.4(四捨五入到整數);「13.2%」只對 13.15～13.25。大金額另容許 0.5%。
    行情資料只有數字沒有單位:只拿來對漲跌幅與沒有量級的價格(「收 1,100 元」)。
    沒寫單位的「18.1 萬」也能由「18.1萬人」背書(12-18 實信);但這樣對上的不能當倍數的運算元(`headcount=False`),
    否則人數會被當成金額去除美元(PR #85 外審)。寫了「人」仍要對到人數。"""
    raw, value, kind, mag, *_ = claim
    decimals = len(raw.split(".", 1)[1]) if "." in raw else 0
    tol = max(0.5 * 10 ** -decimals * _SCALE.get(mag, 1.0) + 1e-9, abs(value) * 0.005)
    kinds = _COMPATIBLE.get(kind, set()) | ({"count"} if headcount and kind == "amt" else set())
    # 補上的新聞的數量寫成「count:量詞」(evidence_autocite.strict):寫了量詞的要同量詞,沒寫單位的照上面的人數規則
    def ok(k: str) -> bool:
        return k in kinds or (k.startswith("count:") and (k == f"count:{claim[4]}" if kind == "count" else "count" in kinds))
    if any(ok(k) and abs(v - value) <= tol for _, v, k, *_ in pool):
        return True
    if kind in ("twd", "amt") and mag == "億":   # 只認以億為單位的欄位;指數點數不能替成交額背書(11-07 實信 424 億元)
        return any(isinstance(v, _Yi) and abs(v - value / 1e8) <= tol / 1e8 for v in market)
    return (kind == "pct" or (kind in ("twd", "usd") and not mag)) and any(abs(v - value) <= tol for v in market)


def _operands(text: str, backed) -> list[tuple]:
    """同一條裡可拿來驗算倍數的數字:每次匹配各自看前面有沒有負號(「-3 美元」與「3 美元」分開算),
    且本身要有來源(PR #62 外審)。"""
    text, out = evidence_units.normalize(text), []   # 與 _quantities 同樣正規化
    rest = evidence_units.mask(text)
    for rx, body in ((evidence_units.COMPOUND, text), (_QUANT, rest), (_EN, rest)):
        for m in rx.finditer(body):
            number = re.search(r"\d", m.group(0))
            if number and not any(re.search(r"[-−負]\s*$", text[:at]) for at in (m.start(), m.start() + number.start())):
                out += [q for q in _quantities(m.group(0)) if q[2] not in ("", "x") and q[1] > 0 and backed(q)]
    return out


#: 約略倍數(12-14 實信:8 美元 ÷ 0.024 美元 = 333 倍,寫成「價差逾 300 倍」被標未核實)。
#: 範圍刻意窄:「逾 300 倍」不能替 3,000 倍背書,「近 300 倍」不能替 200 倍背書。
#: 「N 多倍」不在此列:數字抽取本來就不認「多倍」(PR #81 外審)。
_APPROX = ((re.compile(r"(?:逾|超過|多於)\s*$"), (1.0, 1.2)),
           (re.compile(r"(?:將近|接近|逼近|近)\s*$"), (0.9, 1.0)),
           (re.compile(r"(?:大約|約)\s*$"), (0.95, 1.05)))
_NEGATION = re.compile(r"[不未沒非無][曾會再能可致太是有至於得必應該用見一定大]{0,3}\s*$")   # 「不可能」「沒有再」;「未稅」「非常」不算


def _approx_window(raw: str, text: str) -> tuple | None:
    """這個倍數**每一處**都帶同一類約略用語時,實際比值可接受的範圍 (下限倍率, 上限倍率);否則 None。
    逐處判定:同一條另有一處寫死「300 倍」就不放寬;「不超過」「未逾」是否定,不算(PR #81 外審)。"""
    windows = set()
    for m in re.finditer(r"(?<![\d.,])" + re.escape(raw) + r"(?![\d.,])\s*倍", text):
        start = max(0, m.start() - 10)
        found = None
        for pattern, window in _APPROX:
            q = pattern.search(text, start, m.start())
            if q:
                # 緊貼在約略用語前的否定詞型才算:「沒有/未曾/不會/並非/沒有再 超過」;
                # 「未稅價差逾」「不小，逾」「非常接近」不是否定(外審 PR #81 第 2～5 輪)
                negated = _NEGATION.search(text, max(0, q.start() - 4), q.start())
                found = None if negated else window
                break
        if found is None and text.startswith("以上", m.end()):
            found = _APPROX[0][1]
        if found is None:
            return None
        windows.add(found)
    return windows.pop() if len(windows) == 1 else None


def _ratio(claim: tuple, nums: list[tuple], text: str = "") -> bool:
    """「差到 2.67 倍」是同一條裡兩個同類數字相除(8 美元 ÷ 3 美元),算得對就算有根據(2026-11-20 使用者)。
    運算元見 `_operands`;同類(數量要有同一個單位),以十進位相除、依宣稱的小數位四捨五入(PR #62 外審)。
    寫成「逾/近/約 N 倍」時改看比值是否落在 `_APPROX` 的範圍內(12-14 實信)。"""
    from decimal import ROUND_HALF_UP, Decimal
    raw, value, kind, *_ = claim
    if kind != "x" or value <= 1:
        return False
    exp = Decimal(1).scaleb(-(len(raw.split(".", 1)[1]) if "." in raw else 0))
    nums = [(evidence_units.exact(r, m, _SCALE), k, u) for r, _, k, m, u in nums]
    stated = Decimal(raw.replace(",", ""))
    window = _approx_window(raw, text) if text else None

    def fits(q: Decimal) -> bool:
        if q.quantize(exp, ROUND_HALF_UP) == stated:
            return True
        return bool(window) and stated * Decimal(str(window[0])) <= q <= stated * Decimal(str(window[1]))
    return any(
        a > b and k1 in _COMPATIBLE.get(k2, ()) and (k1 != "count" or (u1 and u1 == u2)) and fits(a / b)
        for a, k1, u1 in nums for b, k2, u2 in nums)


def _publisher(item: dict) -> str:
    name = str(item.get("source_name") or "").strip()
    if not name:
        parts = re.split(r"\s+-\s+", str(item.get("title") or ""))
        name = parts[-1].strip() if len(parts) > 1 else "鉅亨網" if "cnyes.com" in str(item.get("link") or item.get("url")) else "原文"
    return name[:16] or "原文"


def _link(label: str, evidence_id: str) -> str:
    item = _REGISTRY.get(evidence_id) or {}
    url = str(item.get("link") or item.get("url") or "")
    label = label or _publisher(item)
    return f"[{label}]({url})" if url.startswith(("https://", "http://")) else f"[{label}]"


def _convert(block: str) -> str:
    def repl(m):
        ids = _ID.findall(m.group(2))
        good = [i for i in ids if known(i)]
        if not good:
            return f"[{m.group(1)}]" if m.group(1) else ""
        grade = f"[{m.group(1)}]" if re.match(r"[A-D] ?級", m.group(1) or "") else ""   # 緊接在分級後面的編號:分級不是媒體名
        return grade + "".join(_link(m.group(1) if n == 0 and not grade else "", i) for n, i in enumerate(dict.fromkeys(good)))
    return _CITE.sub(repl, block)


def _blocks(body: str) -> list[str]:
    return re.split(r"(\n\s*\n|\n(?=\s*(?:[-*] |\*\*【)))", body)


def _mark(block: str, claims: list[tuple]) -> str:
    """在對不到來源的數字後面加上標記。同一個寫法出現兩次(「新台幣100億元、人民幣100億元」)時,
    只標幣別與種類也對得上的那一處(外審 PR #50);原文裡找不到就不動。"""
    import target_price
    for claim in claims:
        raw, _, kind, mag, unit, *tgt = claim   # 第 6 欄:是不是目標價(target_price.split)
        for tail in (re.escape(mag) + r"\s*" + re.escape(unit) + f"(?:{_ZH_CUR})?", re.escape(mag)):
            # 與抽取看同一份逗號(長度不變):「12/17,188億」的 188 要標得到,「1,200」的 200 不能標(PR #84 外審)。
            # 網址裡的「/123」「=123」不標,看原文判斷:「0.15／0.5 美元」的全形斜線不是網址
            view = evidence_units.commas(block)
            pattern = r"(?<![\d.])(?:(?<!\d,)|(?!\d{3}(?!\d)))" + re.escape(raw) + r"(?![\d.,])\s*" + tail + "(?!" + MARK + ")"
            hit = target_price.pick([m for m in re.finditer(pattern, view)
                                     if block[m.start() - 1:m.start()] not in ("/", "=") and any(q[0] == raw and q[2] == kind and q[3] == mag
                                     for q in _quantities(view[max(0, m.start() - 4):m.end()]))], block, bool(tgt and tgt[0]))
            if hit:
                block = block[:hit.end()] + MARK + block[hit.end():]
                break
    return block


def _sources() -> dict[str, list[tuple]]:
    """編號 → 那則新聞的數字;觀測站表格「單位：億元」下的數字、國字金額(12-21)也算來源(12-15 實信)。"""
    return {i: _quantities(t) + evidence_units.table_quantities(t, _SCALE) for i, t in
            ((i, evidence_units.cjk_amounts(_item_text(item))) for i, item in _REGISTRY.items())}


def _check(block: str, market: list[float], missing: list | None = None, others: list | None = None, src=None,
           strict=(), house: str = "") -> list[str]:
    """這一條的問題(空 = 通過)。`missing` 收下任何素材都對不到的數字,`others` 收下只在別則新聞找得到的。"""
    import official_numbers
    ids = _ID.findall(block)
    problems = []
    if not ids and not _HOUSE.search(block):   # 標「本報行情/類股統計」的條目數字來自行情,不需要新聞編號(11-23 使用者)
        problems.append("沒有附新聞編號")
    unknown = [i for i in ids if not known(i)]
    if unknown:
        problems.append("編號不存在:" + "、".join(unknown[:3]))
    src = src or _sources()
    news = [q for i in ids if known(i) for q in (evidence_autocite.strict(src[i]) if i in strict else src[i])]
    import release_series
    # 官方營收、EPS、稅後淨利,以及提示詞列過的定期數據前幾期也算來源
    cited = news + _quantities(house, bare=True) + _quantities(official_numbers.facts(block)) + _quantities(release_series.facts(block))
    everything = [q for qs in src.values() for q in qs]
    text = _ID.sub(" ", _META.sub(" ", block))
    import target_price
    plain, own = target_price.split(text, _quantities)   # 目標價只認新聞(第 6 欄;11-27、PR #70)
    backed = (_operands(plain, lambda q: _supported(q, cited, market, headcount=False)) + [q[:5] for q in own if q[5] and q[1] > 0 and _supported(q, news)]
              if any(q[2] == "x" for q in own) else [])
    for claim in own:
        if _supported(claim, news) if claim[5] else _supported(claim, cited, market) or _ratio(claim, backed, text):
            continue
        if (not claim[5] and claim[2:5:2] == ("twd", "元")   # 同句前文的外幣沿用到沒標幣別的「N 萬元」(12-15 實信)
                and (alt := evidence_units.inherited(text, claim[0], claim[3], _quantities)
                     or evidence_context.headline_currency(text, evidence_units._FOREIGN, _quantities))
                and _supported((*claim[:2], alt, *claim[3:5]), cited)):
            continue
        where = "其他新聞" if _supported(claim, everything) else "任何素材"
        if where == "任何素材" and missing is not None:
            missing.append(claim)
        elif where == "其他新聞" and others is not None:
            others.append(claim)
        problems.append(f"數字 {claim[0]}{claim[3]}{claim[4]} 不在引用的新聞裡(查{where})")
    return problems


def checker(quotes):
    """回「這一則有哪些問題」的函式(空清單 = 對得上);給寄出前的查核用,只讀不記。"""
    market, src = _market_values(quotes or {}), _sources()
    return lambda block: _check(block, market, src=src, house=evidence_context.house(block, quotes))


def audit(text: str, quotes=None, manifest=None) -> str:
    """核對、記錄、把編號換成連結。失敗就回傳拿掉編號的原文(編號不得漏進信)。"""
    try:
        return _audit(text, quotes, manifest)
    except Exception as exc:   # noqa: BLE001 - 核對壞掉不可讓晨報斷
        print(f"::warning::legacy_evidence_failed:{type(exc).__name__}", flush=True)
        return _ID.sub("", str(text or ""))


def _audit(text: str, quotes, manifest) -> str:
    import legacy_watch
    legacy_watch.capture(text)   # 編號換成連結之前,先把觀察點回顧的證據編號接住
    market = _market_values(quotes or {})
    import official_numbers
    report = {"checked": 0, "failed": 0, "dropped": 0, "marked": 0, "corrected": 0, "autocited": 0, "examples": []}
    src = _sources()
    out = []
    for section in re.split(r"(?m)^(?=#{2,3} )", str(text or "")):
        head, nl, body = section.partition("\n")
        title = head.lstrip("# ").strip()
        if not title.startswith(AUDITED):
            out.append(head + nl + _convert(body) if nl else _convert(section))
            continue
        kept = []
        for block in _blocks(body):
            if len(re.sub(r"\[[^\]\n]*\]|\W", "", block)) < 8:   # 空白、分隔與短引言不算一條
                kept.append(_convert(block))
                continue
            report["checked"] += 1
            missing: list = []
            others: list = []
            house = evidence_context.house(block, quotes)
            problems = _check(block, market, missing, others, src, house=house)
            if others:   # 數字只在別則新聞:那則講同一家公司就補成來源,再核對一次(12-19 實信)
                block, added = evidence_autocite.add(block, others, src, lambda i: _item_text(_REGISTRY[i]), _supported, _ID,
                                                     lambda i: str(_REGISTRY[i].get("title") or ""))
                report["autocited"] += bool(added)
                if added:   # 重新核對,查無來源的數字也重算;補上的新聞數量要同量詞(外審 PR #86)
                    missing = []
                    problems = _check(block, market, missing, None, src, set(added), house)
            fix = official_numbers.correction(block)
            if fix:   # 同月份的營收與官方不符:附上官方數字
                report["corrected"] += "官方公告" in fix   # 毛利率對照不算更正
                block = block.rstrip() + fix + block[len(block.rstrip()):]
            if missing and len(report.setdefault("unsourced", [])) < EXAMPLES:
                # 12-14 實信:目標價 3,300 元的來源標題明明有 3300,卻判成查任何素材,事後無從得知當時
                # 登錄的內容。記下引用編號登錄的標題(公開新聞標題,不含持股),下次才查得出原因。
                report["unsourced"].append({
                    "numbers": [f"{c[0]}{c[3]}{c[4]}" for c in missing][:3],
                    "cited": [evidence_units.describe(i, _REGISTRY.get(i)) for i in dict.fromkeys(_ID.findall(block))][:4]})
            if missing:
                marked = _mark(block, missing)
                report["marked"] += marked.count(MARK) - block.count(MARK)
                block = marked
            if problems:
                report["failed"] += 1
                if len(report["examples"]) < EXAMPLES:
                    excerpt = re.sub(r"\s+", " ", _ID.sub("", block)).strip()[:60]
                    report["examples"].append(f"{title[:6]}「{excerpt}」:{problems[0]}")
                if not OBSERVE_ONLY:
                    report["dropped"] += 1
                    continue
            kept.append(_convert(block))
        out.append(head + nl + "".join(kept))
    if isinstance(manifest, dict):
        manifest.setdefault("llm", {})["legacy_evidence"] = dict(report, observe_only=OBSERVE_ONLY,
                                                                  registered=len(_REGISTRY))
    return "".join(out)


def findings(manifest) -> list[tuple[str, str, str]]:
    """品質告警:不通過的條目(觀察期每天列出,供判斷誤判率)。"""
    llm = manifest.get("llm") if isinstance(manifest, dict) else None
    report = llm.get("legacy_evidence") if isinstance(llm, dict) else None
    if not isinstance(report, dict) or not report.get("failed"):
        return []
    mode = "觀察期,只記錄未刪除" if report.get("observe_only") else f"已拿掉 {report.get('dropped', 0)} 條"
    detail = (f"備援分析 {report.get('failed')}／{report.get('checked')} 條證據核對未通過({mode})"
              + (f";{report['marked']} 個查無來源的數字已標「未核實」" if report.get("marked") else "")
              + (f";{report['corrected']} 條附上官方營收" if report.get("corrected") else ""))
    examples = [str(e) for e in report.get("examples") or []][:EXAMPLES]
    return [("legacy_evidence_unverified", "degraded", detail + ("：" + "；".join(examples) if examples else ""))]
