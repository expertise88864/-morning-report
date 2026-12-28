"""新聞配圖的試行(2026-12-28 使用者同意先記錄一週):撰稿時附上圖說,程式逐條核對,**只記錄,不放進信裡**。

圖說寫在稿子最後面,一收到就整段拿掉,正文的格式、查核與潤稿都碰不到它。每一列都要附新聞編號與逐字原句;
任何一條對不上整張作廢,原因留在執行紀錄。純函式:不連網、不呼叫模型。
"""
from __future__ import annotations

import datetime as dt
import re

ASK = """

═══ 圖說(可省略,不算正文) ═══
正文全部寫完之後,看看有沒有一則畫成圖會比文字清楚。有,就在最後另起一行寫「圖說」,下面接一張圖;沒有合適的就什麼都不要寫。
只有兩種圖,格式固定,每一列最後兩欄是新聞編號與素材原句(逐字照抄 10～80 字,不可改寫、不可省略中間):
一、進度:一件事走到哪一步,3～5 列,由早到晚,要同時有已經發生和還沒發生的。
圖｜進度｜標題,26 字內,寫出還差什麼
完成｜12/21｜做了什麼,15 字內｜N12｜素材原句
現在｜日期未定｜卡在哪裡｜N31｜素材原句
還沒｜2028/3前｜下一件事｜N31｜素材原句
二、比大小:同一則素材、同一段話裡、同一個單位的 2～6 個數字,最大的至少是最小的 1.3 倍。
圖｜比｜標題,26 字內,寫出結論｜小註:數字的定義,是假設或估計要寫明
名稱,照原句用字｜39｜%｜N8｜素材原句
原句是「提議、可能、是否」的,不可以寫成下一步一定會發生。素材只有標題的不要畫。
"""
#: 會寫圖說的段落
SECTIONS = ("七", "七之二", "八", "九")
#: 使用者同意的試行期間:12/29 到 1/4 共七天,之後不再請模型寫
LAST_DAY = dt.date(2027, 1, 4)
_ROW = re.compile(r"[｜|]\s*\[?(N\d+)\]?\s*[｜|]")
_START = re.compile(r"^\W*圖(?:說\W*$|\s*[｜|])")
_STATES = ("完成", "現在", "還沒")
_AHEAD = r"預計|將|若|力拚|生效|期限|明年|擬|預期|尚待|最快|(?<!目)前"
_LIMIT = 26


class Bad(ValueError):
    """這張圖不能用;訊息就是原因。"""


def ask(section: str, day: dt.date) -> str:
    return ASK if section in SECTIONS and day <= LAST_DAY else ""


def take(reply: str) -> tuple[str, list]:
    """成稿 → (拿掉圖說的正文, [每張圖的各行])。沒照位置寫的也一起拿掉,不讓它進正文。"""
    body, drafts, inside, removed = [], [], False, False
    for line in str(reply or "").splitlines():
        if re.match(r"\s*#", line):
            inside = False
        starts = bool(_START.match(line))
        inside = inside or starts
        removed = removed or inside or bool(_ROW.search(line))        # 漏寫「圖說」標頭的單獨一列也算
        if re.match(r"^\W*圖\s*[｜|]", line):
            drafts.append([line])
        elif _ROW.search(line):
            if drafts:
                drafts[-1].append(line)
        elif not inside:
            body.append(line)
    return "\n".join(body).rstrip() + "\n" if removed else str(reply or ""), drafts


# ---------- 核對 ----------

def _flat(text) -> str:
    return re.sub(r"\s+", "", str(text or "")).translate(str.maketrans("：（）％，", ":()%,"))


def _numbers(text) -> list:
    return re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", _flat(text)))


def _pairs(text) -> set:
    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", _flat(text))
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _cells(line: str) -> list:
    return [c.strip().strip("*") for c in re.split(r"[｜|]", line.strip().lstrip("-* "))]


def _absent(shown, where: str, label: str) -> None:
    if missing := [n for n in _numbers(shown) if n not in _numbers(where)]:
        raise Bad(f"{label}沒有這個數字：{'、'.join(missing)}")


def _split(row: str, width: int) -> tuple[list, str, str]:
    """一列 → (前面各欄, 編號, 原句)。原句自己可能含「｜」。"""
    found = _ROW.search(row)
    cells = _cells(row[:found.start()]) if found else []
    if len(cells) != width:
        raise Bad("欄數不對")
    return cells, found[1], row[found.end():].strip().strip("「」*")


def _quoted(number: str, quote: str, look) -> tuple[str, dict]:
    source = look(number)
    if not source:
        raise Bad(f"沒有這則來源 {number}")
    flat = _flat(quote)
    if len(flat) < 8 or flat not in _flat(source["text"]):
        raise Bad("原句不在來源裡")
    return flat, source


_DAY = re.compile(r"(?:(?<!\d)(20\d\d)年)?(?:(?<!\d)(\d{1,2})月)?(?:(?<![\d.])(\d{1,2})(?:日|(?=[至到、~-]\d{1,2}日)))?")
#: 沒寫月份時,「為期20日」「約20日」「20日內」「20日線」「20日的審查」是天數,不是日期
_SPAN_BEFORE = re.compile(r"(?:為期|歷時|長達|連續|至少|超過|[共滿約近逾達起後])$")
_SPAN_AFTER = re.compile(r"內|後|以內|以上|以後|之內|之後|之久|均|線|移動|的")


def _said_days(quote: str, pub: dt.date) -> set:
    """原句寫到的每一天 (年, 月, 日)。沒寫月、年的,沿用同一句前面寫過的;前面也沒有才由發布日推。"""
    out, year, month, before = set(), 0, 0, (-9, False)      # before:(上一個日子的結尾, 它是不是日期)
    for m in _DAY.finditer(quote):
        year, month = int(m[1] or year), int(m[2] or month)
        if not m[3]:
            continue
        linked = before[0] == m.start() - 1 and quote[before[0]] in "至到、~-"
        if m[2] or not linked:                        # 「10至20日」的後半跟著前半判斷
            before = (0, bool(m[2]) or not (_SPAN_BEFORE.search(quote[:m.start()]) or _SPAN_AFTER.match(quote, m.end())))
        before = (m.end(), before[1])
        if before[1]:
            at = month or pub.month
            out.add((year or pub.year + (at < pub.month - 6) - (at > pub.month + 6), at, int(m[3])))
    return out


def _date(text: str, quote: str, source: dict) -> dt.date | None:
    """圖上的日期要能從原句讀出;月份可由發布日推得。「日期未定」與「簽署後 150 天」沒有日期。"""
    if text == "日期未定":
        return None
    pub = dt.date.fromisoformat(source["day"])
    for word, said in (("今年", f"{pub.year}年"), ("明年", f"{pub.year + 1}年"), ("去年", f"{pub.year - 1}年"),
                       ("上個?月", f"{(pub.month - 2) % 12 + 1}月"), ("下個?月", f"{pub.month % 12 + 1}月")):
        quote = re.sub(word, said, quote)
    if re.fullmatch(r"(?:簽署|生效)後\s*\d+\s*天", text):
        if text[:2] not in quote:
            raise Bad(f"原句沒有這個期限：{text}")
        _absent(text, quote, "原句")
        return None
    if m := re.fullmatch(r"(?:(20\d\d)/)?(\d{1,2})/(\d{1,2})前?", text):
        month, day = int(m[2]), int(m[3])
        year = int(m[1] or pub.year + (month < pub.month - 6) - (month > pub.month + 6))
        if (year, month, day) not in _said_days(quote, pub):
            raise Bad(f"原句沒有這個日期：{text}")
    elif m := re.fullmatch(r"(20\d\d)(?:/(\d{1,2}))?\s*(?:前|年度|年)?", text):
        if not re.search(rf"{m[1]}年" + (rf"0?{int(m[2])}月" if m[2] else ""), quote):
            raise Bad(f"原句沒有這個日期：{text}")
        year, month, day = int(m[1]), int(m[2] or 12), 28
    else:
        raise Bad(f"看不懂日期：{text}")
    try:
        return dt.date(year, month, day)
    except ValueError:
        raise Bad(f"沒有這一天：{text}") from None


def _progress(rows: list, look, today: dt.date) -> list:
    if not 3 <= len(rows) <= 5:
        raise Bad(f"進度圖要 3～5 列，寫了 {len(rows)} 列")
    out, days = [], []
    for row in rows:
        (state, when, what), number, quote = _split(row, 3)
        quote, source = _quoted(number, quote, look)
        _absent(what, quote, "原句")
        day = _date(when, quote, source)
        if state not in _STATES:
            raise Bad(f"不認得的狀態：{state}")
        if re.search("是否|能否", quote) and not re.search("決定|是否|等", what):
            raise Bad(f"原句只說「是否」：{what}")
        if state == "完成" and (not day or day > today or re.search(r"預計|若|擬|料於", quote)):
            raise Bad(f"還沒發生卻寫完成：{what}")
        if state == "現在" and day and day > today:
            raise Bad(f"日子還沒到卻寫現在：{what}")
        if state == "還沒" and (day and day <= today or not re.search(_AHEAD, quote)):
            raise Bad(f"原句看不出是未來的事：{what}")
        if len(_pairs(what) & _pairs(quote)) < .5 * len(_pairs(what)):
            raise Bad(f"和原句對不上：{what}")
        out.append((state, when, what))
        days += [day] if day else []
    states = [x[0] for x in out]
    if "完成" not in states or "還沒" not in states or states != sorted(states, key=_STATES.index) or states.count("現在") > 1 or days != sorted(days):
        raise Bad("要由早到晚，而且同時有完成和還沒")
    return out


def _words(name: str) -> set:
    """名稱裡認得出對象的字:英文、兩字以上的中文、數字;只有單字(美、日)時就用單字。"""
    name = _flat(name).replace("年", "")
    long = set(re.findall(r"[A-Za-z]+|[\u4e00-\u9fff]{2,}", name))
    return (long or set(re.findall(r"[\u4e00-\u9fff]", name))) | set(_numbers(name))


def _belongs(before: str, mine: set, others: list) -> bool:
    """`before` 是數字前面那一小段:自己的字都要在,而且最靠近數字的是自己、不是別列的名稱。"""
    def last(word: str) -> tuple:
        found = [(m.end(), len(word)) for m in re.finditer(rf"(?<!\d){re.escape(word)}(?!\d)" if word[0].isdigit() else re.escape(word), before)]
        return max(found, default=(-1, 0))
    if not mine or any(last(w)[0] < 0 for w in mine):
        return False
    # 逐列比「只有一方才有的字」:2026 年 Q1、2026 年 Q2、2027 年 Q1 的每個字都和別列重複,合起來才是唯一的
    return all(mine - other and max(map(last, mine - other)) > max(map(last, other - mine), default=(-1, 0)) for other in others)


def _compare(rows: list, look, rivals) -> list:
    if not 2 <= len(rows) <= 6:
        raise Bad(f"比大小要 2～6 列，寫了 {len(rows)} 列")
    out, spots, ids = [], [], set()
    names = [_words(_split(row, 3)[0][0]) for row in rows]
    for mine, row in zip(names, rows):
        (name, value, unit), number, quote = _split(row, 3)
        quote, source = _quoted(number, quote, look)
        value, name = value.replace(",", ""), _flat(name)
        plain = re.sub(r"(?<=\d),(?=\d{3})", "", quote)
        at = re.search(rf"(?<![\d.-]){re.escape(value)}{re.escape(_flat(unit))}", plain) if re.fullmatch(r"\d+(?:\.\d+)?", value) and unit else None
        if not at:
            raise Bad(f"原句沒有「{value}{unit}」")
        # 名稱要緊接在這個數字前面:中間不可隔著另一個同單位的數字、句號,或別列的名稱
        before = re.split(rf"\d+(?:\.\d+)?{re.escape(_flat(unit))}|[。;；]", plain[:at.start()])[-1]
        if not _belongs(before, mine, [n for n in names if n is not mine]):
            raise Bad(f"{value}{unit} 前面說的不是「{name}」")
        core = max(re.findall(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}", name) or [""], key=len)
        for other in rivals(number) if core else ():
            theirs = re.findall(rf"{re.escape(core)}[^\d。;；]{{0,8}}(\d+(?:\.\d+)?){re.escape(_flat(unit))}", _flat(other))
            if theirs and value not in theirs:
                raise Bad(f"別家寫的不一樣：{core} {theirs[0]}{unit}")
        out.append((name, float(value), unit))
        spots.append({i: at for i, part in enumerate(re.split(r"\n+", source["text"])) if (at := _flat(part).find(quote)) >= 0})
        ids.add(number)
    values = [v for _, v, _ in out]
    if len({u for *_, u in out}) > 1 or len({n for n, *_ in out}) < len(out):
        raise Bad("單位不同或名稱重複")
    together = set.intersection(*map(set, spots))                      # 每一列的原句都在的段落
    if len(ids) > 1 or not any(max(s[i] for s in spots) - min(s[i] for s in spots) <= 200 for i in together):
        raise Bad("數字不在同一段話裡，算法可能不同")
    if min(values) <= 0 or not 1.3 <= max(values) / min(values) <= 20:
        raise Bad("差距太小或太大，畫了看不出來")
    return out


def check(lines: list, look, today: dt.date, rivals=lambda number: ()) -> dict:
    """`look(編號)` 回 {"text", "day"} 或 None;`rivals(編號)` 回同一件事其他媒體的內文。不合格丟 `Bad`。"""
    head = _cells(lines[0])
    kind, title, note = (head + ["", "", ""])[1:4]
    if kind not in ("進度", "比") or not title:
        raise Bad("不認得的圖種")
    if len(title) > _LIMIT:
        raise Bad(f"標題 {len(title)} 字，太長")
    rows = _progress(lines[1:], look, today) if kind == "進度" else _compare(lines[1:], look, rivals)
    everything = "".join((look(m[1]) or {"text": ""})["text"] for line in lines[1:] if (m := _ROW.search(line)))
    _absent(title, everything, "來源")
    _absent(note, everything, "來源")
    return {"kind": kind, "title": title, "note": note, "rows": rows}


def record(lines: list, look, today, rivals=lambda number: ()) -> dict:
    """執行紀錄的一筆:標題、各列(不含原句)、過不過與原因。"""
    head = _cells(lines[0])
    out = {"kind": (head + [""])[1][:10], "title": (head + ["", ""])[2][:60], "rows": [_cells(row)[:4] for row in lines[1:7]]}
    try:
        check(lines, look, today, rivals)
        return {**out, "ok": True}
    except Bad as exc:
        return {**out, "ok": False, "why": str(exc)[:80]}
    except Exception as exc:  # noqa: BLE001 - 只是試行紀錄,不可影響寫稿
        return {**out, "ok": False, "why": type(exc).__name__}
