"""週日回顧寄出前的核對(2026-12-28 使用者同意):模型寫的漲跌要和程式算的一致,原因要有這週的報導,數據的公布日要寫對。

對不上就拿掉那一句或改正,不重新呼叫模型;拿掉什麼都記在執行紀錄。只處理文字,不連網。
"""
from __future__ import annotations

import datetime as dt
import re

import econ_dates
import week_themes

DRIVERS, VIEWS, AHEAD, SAID = "這週推動市場的事", "改變看法的三件事", "下週五件事", "我們這週說了什麼"
#: 文字裡的市場名 → 行情素材那幾行的開頭
_MARKETS = ((r"台股|加權|大盤", ("加權指數", "加權指數一週合計", "加權每天")), (r"台積電(?!\s*ADR)|2330", ("台積電",)), (r"0050", ("0050",)), (r"標普\s*500|S&P\s*500", ("標普 500",)),
            (r"那斯達克|那指", ("那斯達克 100",)), (r"費半|費城半導體", ("費半", "費半每天")), (r"美債|10\s*年期", ("美債 10 年期",)), (r"西德州|油價", ("西德州原油",)),
            (r"黃金|金價", ("黃金",)), (r"美元兌新?台幣", ("美元兌台幣",)), (r"(?<!兌)(?<!兌新)台幣", ("台幣",)))
_NUMBER = re.compile(r"(?<![\d./])([+\-−]?)(\d[\d,]*(?:\.\d+)?)\s*(%|點|bp)")
#: 這些句子裡的數字不是「這週漲跌多少」:假設、門檻、預估、別的期間、別家的市占與成長
_OTHER = re.compile(r"若|如果|一旦|假如|以上|以下|超過|門檻|預估|預測|預期|誤差|機率|目標|本益比|市占|占比|比重|營收|年增|月增|季增|毛利|殖利率差|去年|高點|低點|偏誤|命中|盤中|開盤")
_UP, _DOWN = re.compile(r"[漲升揚]|走高|反彈"), re.compile(r"[跌挫降貶]|走低|回落")
_ITEM = re.compile(r"^\s*[-*•]\s+")
_SOURCES = re.compile(r"\s*[（(]\s*(?:資料|報導)?來源[:：]\s*([^（）()]*)[)）]\s*[。]?\s*$")
_LINK = re.compile(r"\[([^\]]+)\]\((?:https?://)[^)\s]*\)")
#: 文字裡的說法 → 官方日程的代號。台灣自己的物價、就業不在這張表
_RELEASES = ((r"非農|就業報告", "JOBS"), (r"(?<!核心)\bCPI\b|消費者物價", "CPI"), (r"\bPPI\b|生產者物價", "PPI"), (r"零售銷售", "RETAIL"), (r"職缺|JOLTS", "JOLTS"))
#: 直接說「週幾公布」的才改;「週四台股消化昨晚公布的 CPI」說的是市場反應的日子
_RELEASED = re.compile(r"(?<![上下])(?:週|周|星期)([一二三四五])"
                       r"(?:的|早上|晚間|晚上|晚|盤前|台北時間|美東時間|將|才|剛|已|會|要|美國|官方|政府|勞工部|商務部|勞工統計局|勞動統計局|普查局|\s)*(?:公布|發布|出爐)")


def split(markdown: str) -> dict:
    """{小節名: 內文};小節之前的字放在 ""。"""
    out, name = {"": []}, ""
    for line in str(markdown or "").splitlines():
        head = re.match(r"^\s*#{2,4}\s*(.+?)\s*$", line)
        if head:
            name = next((k for k in (DRIVERS, VIEWS, AHEAD, SAID) if k[:4] in head[1]), head[1])
            out.setdefault(name, [])
        else:
            out[name].append(line)
    return {k: "\n".join(v).strip("\n") for k, v in out.items() if "".join(v).strip()}


def join(parts: dict) -> str:
    return "\n\n".join((f"### {k}\n" if k else "") + v for k, v in parts.items())


def known_numbers(facts: list) -> dict:
    """{市場: [(正負, 數字, 單位)]};收盤這種沒有方向的正負是 0。"""
    out: dict = {}
    for line in facts:
        name = line.split("：")[0].split("（")[0]
        for sign, value, unit in re.findall(r"([+\-−]?)(\d[\d,]*(?:\.\d+)?)\s*(%|點|bp)?", re.sub(r"\d+/\d+", "", line[len(name):])):
            out.setdefault(name, []).append((1 if sign == "+" else -1 if sign else 0, float(value.replace(",", "")), unit))
    if "美元兌台幣" in out:
        out["台幣"] = [(-sign, value, unit) for sign, value, unit in out["美元兌台幣"]]      # 美元兌台幣上升就是台幣貶值
    return out


def _spots(clause: str) -> list:
    """這一段提到的市場,依位置排:[(名稱結束的位置, (樣式, 行情素材的開頭))]。"""
    return sorted(((m.end(), row) for row in _MARKETS for m in re.finditer(row[0], clause)), key=lambda s: s[0])


def _way(clause: str, match: re.Match, start: int) -> int:
    """這個數字說的是漲(1)、跌(-1)還是看不出來(0):看它的市場(`start`)到數字之間最後一個漲跌的字。"""
    last = max(((m.end(), way) for words, way in ((_UP, 1), (_DOWN, -1)) for m in words.finditer(clause, start, match.start())), default=(0, 0))
    return 1 if match[1] == "+" else -1 if match[1] else last[1]


def _reported(pattern: str, value: float, unit: str, way: int, source: str) -> bool:
    """報導標題自己寫了同一個市場、同一個方向、同一個數字(例如盤中的漲跌)。"""
    for clause in re.split(r"[，；、。\n]", source):
        spots = _spots(clause)
        for hit in _NUMBER.finditer(clause):
            if hit[3] != unit or abs(float(hit[2].replace(",", "")) - value) > 1e-9:
                continue
            here = next((s for s in reversed(spots) if s[0] <= hit.start()), None)       # 一個標題可能寫好幾個市場
            if here and here[1][0] == pattern and way in (0, _way(clause, hit, here[0])):
                return True
    return False


def _agrees(clause: str, match: re.Match, start: int, facts: list, pattern: str, source: str) -> bool:
    text, unit = match[2], match[3]
    value, way = float(text.replace(",", "")), _way(clause, match, start)
    near = 1.5 if unit != "%" else .06 if "." in text else .6
    for sign, fact, kind in facts:
        if abs(fact - value) <= near and (kind or "點") == unit and not (way and sign and way != sign):
            return True
    return _reported(pattern, value, unit, way, source)


def wrong_number(sentence: str, facts: dict, source: str) -> str:
    """這一句裡第一個對不上的「市場＋漲跌數字」;都對得上回空字串。`source` 是報導標題,不含程式自己的行情。"""
    name: tuple = ()
    for clause in re.split(r"[，；、\n]", sentence):
        spots = _spots(clause)
        for match in _NUMBER.finditer(clause):
            here = next((s for s in reversed(spots) if s[0] <= match.start()), None)
            name = here[1] if here else name
            if not name or _OTHER.search(clause) or (not here and not (_UP.search(clause) or _DOWN.search(clause) or "收" in clause)):
                continue                          # 沿用前一句的市場時,這一句要真的在講漲跌
            if not _agrees(clause, match, here[0] if here else 0, [f for n in name[1] for f in facts.get(n, [])], name[0], source):
                return match[0]
        name = spots[-1][1] if spots else name
    return ""


def numbers(text: str, facts: list, source: str) -> str:
    """拿掉漲跌數字對不上的句子;標題就寫錯的那一條整條拿掉。"""
    known, out = known_numbers(facts), []
    for line in str(text or "").splitlines():
        head = re.match(r"^(\s*[-*•]\s+(?:\*\*.+?\*\*\s*[:：]?)?)", line)
        title, body = (head[1], line[head.end():]) if head else ("", line)
        bad = wrong_number(title, known, source)
        if not bad:
            kept = []
            for sentence in re.split(r"(?<=[。！？])", body):
                wrong = wrong_number(sentence, known, source)
                if wrong:
                    print(f"[weekend] 數字對不上,拿掉一句:{wrong}", flush=True)
                else:
                    kept.append(sentence)
            if body.strip() and not _SOURCES.sub("", "".join(kept)).strip():
                continue
            out.append(title + "".join(kept))
        else:
            print(f"[weekend] 標題的數字對不上,拿掉一條:{bad}", flush=True)
    return "\n".join(out)


def releases(text: str, today: dt.date) -> str:
    """這週公布的美國數據,「週幾公布」以官方日程為準(台北時間);寫成美國當地那一天也算對。市場哪天反應不改。"""
    monday = today - dt.timedelta(days=today.weekday())
    dates = {code: when for code, when in econ_dates._table() if monday <= when.date() < today}
    parts = re.split(r"([，；。\n])", str(text or ""))
    for n in range(0, len(parts), 2):
        found = _RELEASED.search(parts[n])
        code = next((c for pattern, c in _RELEASES if re.search(pattern, parts[n])), "")
        if not found or code not in dates or "台灣" in parts[n]:
            continue
        real, there = dates[code], dates[code].astimezone(econ_dates._ET)
        if "一二三四五".index(found[1]) not in (real.weekday(), there.weekday()):
            new = "週" + "一二三四五六日"[real.weekday()]
            print(f"[weekend] 數據公布日改正:週{found[1]}→{new}", flush=True)
            parts[n] = parts[n][:found.start()] + new + parts[n][found.end(1):]
    return "".join(parts)


def _same_media(a: str, b: str) -> bool:
    a, b = (re.sub(r"\s|新聞網|財經新聞|網$", "", x).lower() for x in (a, b))
    return bool(a and b) and (a in b or b in a or (len(a) > 2 and len(b) > 2 and a[:2] == b[:2] and bool(re.match(r"[\u4e00-\u9fff]{2}", a))))


def sourced(item: str, archive) -> list:
    """這一條的媒體名。這週沒有任何標題相近的報導回 [];模型寫的媒體要真的在這週的存檔裡(英文報導和中文內文比不出相近,
    所以不要求同一則),都不在就改用最相近的兩家。"""
    hit = _SOURCES.search(item)
    said = [s.strip() for s in re.split(r"[、,，/]", _LINK.sub(r"\1", hit[1])) if s.strip()] if hit else []
    words = week_themes.tokens(re.sub(r"[*\d]", "", _LINK.sub("", _SOURCES.sub("", item))))
    rows = [archive.rows[i] for _, i in archive.same(words) if archive.rows[i]["day"] >= archive.monday]
    media = list(dict.fromkeys(re.split(r"\s+-\s+", str(r["row"].get("source") or ""))[0].strip() for r in rows))
    media = [m for m in media if m]
    week = {re.split(r"\s+-\s+", str(r["row"].get("source") or ""))[0].strip() for r in archive.rows if r["day"] >= archive.monday} if media else set()
    proven = [s for s in dict.fromkeys(said) if any(_same_media(s, m) for m in week)]
    return proven[:3] or media[:2]


def drivers(text: str, archive, days: dict) -> tuple[list, list]:
    """(有報導支持的條目 `[(標題, 內文, 媒體)]`, 沒有被寫到的大漲跌日)。`days`:{日期: (漲跌%, 點數)}。"""
    out = []
    for line in str(text or "").splitlines():
        head = re.match(r"^\s*[-*•]\s+\*\*(.+?)\*\*\s*[:：]?\s*(.*)$", line)
        if not head:
            continue
        media = sourced(line, archive)
        if not media:
            print(f"[weekend] 沒有這週的報導支持,拿掉一條:{head[1][:20]}", flush=True)
            continue
        body = _LINK.sub(r"\1", _SOURCES.sub("", head[2])).replace("**", "").strip()
        if body:
            out.append((head[1].strip("：: "), body, media))
    written = " ".join(t + b for t, b, _ in out)
    missed = [d for d in days if not re.search(rf"(?<![\d/]){int(d[5:7])}/{int(d[8:10])}(?!\d)|{int(d[5:7])}\s*月\s*{int(d[8:10])}\s*日", written)]
    return out[:3], missed
