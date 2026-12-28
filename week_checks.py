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
            (r"黃金|金價", ("黃金",)), (r"台幣", ("美元兌台幣",)))
_NUMBER = re.compile(r"(?<![\d./])([+\-−]?)(\d[\d,]*(?:\.\d+)?)\s*(%|點|bp)")
#: 這些句子裡的數字不是「這週漲跌多少」:假設、門檻、預估、別的期間、別家的市占與成長
_OTHER = re.compile(r"若|如果|一旦|假如|以上|以下|超過|門檻|預估|預測|預期|誤差|機率|目標|本益比|市占|占比|比重|營收|年增|月增|季增|毛利|殖利率差|去年|高點|低點|偏誤|命中|盤中|開盤")
_UP, _DOWN = re.compile(r"[漲升揚]|走高|反彈"), re.compile(r"[跌挫降貶]|走低|回落")
_ITEM = re.compile(r"^\s*[-*•]\s+")
_SOURCES = re.compile(r"\s*[（(]\s*(?:資料|報導)?來源[:：]\s*([^（）()]*)[)）]\s*[。]?\s*$")
_LINK = re.compile(r"\[([^\]]+)\]\((?:https?://)[^)\s]*\)")
#: 文字裡的說法 → 官方日程的代號。台灣自己的物價、就業不在這張表
_RELEASES = ((r"非農|就業報告", "JOBS"), (r"(?<!核心)\bCPI\b|消費者物價", "CPI"), (r"\bPPI\b|生產者物價", "PPI"), (r"零售銷售", "RETAIL"), (r"職缺|JOLTS", "JOLTS"))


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
    return out


def _agrees(clause: str, match: re.Match, facts: list, source: str) -> bool:
    text, unit = match[2], match[3]
    value = float(text.replace(",", ""))
    before = clause[:match.start()]
    up, down = bool(_UP.search(before)), bool(_DOWN.search(before))
    way = 1 if match[1] == "+" else -1 if match[1] else 0 if up == down else 1 if up else -1
    near = 1.5 if unit != "%" else .06 if "." in text else .6
    for sign, fact, kind in facts:
        if abs(fact - value) <= near and (kind or "點") == unit and not (way and sign and way != sign):
            return True
    return bool(re.search(rf"(?<![\d.,]){re.escape(text)}\s*{unit}", source))      # 報導自己寫的數字


def wrong_number(sentence: str, facts: dict, source: str) -> str:
    """這一句裡第一個對不上的「市場＋漲跌數字」;都對得上回空字串。"""
    name = ""
    for clause in re.split(r"[，；、\n]", sentence):
        spots = [(m.end(), names) for pattern, names in _MARKETS for m in re.finditer(pattern, clause)]
        for match in _NUMBER.finditer(clause):
            here = max((s for s in spots if s[0] <= match.start()), default=None)
            name = here[1] if here else name
            if not name or _OTHER.search(clause) or (not here and not (_UP.search(clause) or _DOWN.search(clause) or "收" in clause)):
                continue                          # 沿用前一句的市場時,這一句要真的在講漲跌
            if not _agrees(clause, match, [f for n in name for f in facts.get(n, [])], source):
                return match[0]
        name = max(spots)[1] if spots else name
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
    """這週公布的美國數據,「週幾」以官方日程為準(台北時間);寫成美國當地那一天也算對。"""
    monday = today - dt.timedelta(days=today.weekday())
    dates = {code: when for code, when in econ_dates._table() if monday <= when.date() < today}
    parts = re.split(r"([，；。\n])", str(text or ""))
    for n in range(0, len(parts), 2):
        found = re.search(r"(?<![上下])(?:週|周|星期)([一二三四五])", parts[n])
        code = next((c for pattern, c in _RELEASES if re.search(pattern, parts[n])), "")
        if not found or code not in dates or "台灣" in parts[n]:
            continue
        real, there = dates[code], dates[code].astimezone(econ_dates._ET)
        if "一二三四五".index(found[1]) not in (real.weekday(), there.weekday()):
            new = "週" + "一二三四五六日"[real.weekday()]
            print(f"[weekend] 數據公布日改正:{found[0]}→{new}", flush=True)
            parts[n] = parts[n][:found.start()] + new + parts[n][found.end():]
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
