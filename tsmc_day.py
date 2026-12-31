"""台積電法說專版:前一天與當天早上寫「先看哪幾格」,隔天早上寫「公司上次說的、這次的實際」(2026-12-27 使用者同意)。

數字全部由程式讀台積電交給美國證交會的正式公告(6-K):季報新聞稿有財測區間、匯率假設與實際值,
每月營收公告有單月與累計。公司官網拒絕程式抓取,不繞過。讀不到、對不上季別或超出合理範圍就不出這張表。
只和公司自己說過的話比,不寫市場共識。不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import os
import re

from brief_theme import SUB
from market_table import table

SUBMISSIONS = "https://data.sec.gov/submissions/CIK0001046179.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/1046179/"
#: 證交會要求程式連線附聯絡方式;沿用主程式同一個環境設定(使用者 2026-12-31 同意),值不寫進程式與 log。
_HEADERS = {"User-Agent": f"Morning Report Bot {os.environ.get('CONTACT_EMAIL') or os.environ.get('GMAIL_USER') or ''}".strip()}
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_ORDER = ("first", "second", "third", "fourth")
#: 公司對全年的說法不在新聞稿裡,只在法說口頭講;每年 1 月的前瞻要拿來對照。來源:2026-10-15 法說逐字稿。
YEAR_SAID = {2026: ("600～640 億美元", "約 44%")}
_BOUNDS = {"rev": (200, 2000), "gm": (30, 80), "om": (20, 75)}


def _page(get, url: str) -> str:
    reply = get(url, timeout=20, retries=1, headers=_HEADERS)
    reply.raise_for_status()
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", reply.text)))


def _json(get, url: str) -> dict:
    reply = get(url, timeout=20, retries=1, headers=_HEADERS)
    reply.raise_for_status()
    return reply.json()


def filings(get) -> list[tuple[dt.date, str, str]]:
    """[(申報日, 目錄, 主文件)],新的在前;只留 6-K。"""
    recent = _json(get, SUBMISSIONS)["filings"]["recent"]
    return [(dt.date.fromisoformat(day), number.replace("-", ""), name) for form, day, number, name in
            zip(recent["form"], recent["filingDate"], recent["accessionNumber"], recent["primaryDocument"]) if form == "6-K"]


def _pair(text: str, label: str) -> tuple[float, float] | None:
    hit = re.search(label + r" is expected to be between (?:US\$)?([\d.]+)(?: billion|%) and (?:US\$)?([\d.]+)(?: billion|%)", text)
    return (float(hit[1]), float(hit[2])) if hit else None


def _float(pattern: str, text: str) -> float | None:
    hit = re.search(pattern, text)
    return float(hit[1].replace(",", "")) if hit else None


def parse_release(text: str) -> dict:
    """季報新聞稿 → {year, q, usd, gm, om, eps, guide:{year, q, rev, gm, om}}。金額是億美元;任何一格缺少或不合理就回空。"""
    quarter = re.search(r"for the (first|second|third|fourth) quarter ended \w+ \d+, (\d{4})", text)
    ahead = re.search(r"performance for (?:the )?(first|second|third|fourth) quarter (?:of )?(\d{4})", text)
    usd, gm, om = (_float(p, text) for p in (r"In US dollars, \w+ quarter revenue was \$([\d.]+) billion",
                                             r"Gross margin for the quarter was ([\d.]+)%", r"operating margin was ([\d.]+)%"))
    rev, guide_gm, guide_om = (_pair(text, x) for x in ("Revenue", "Gross profit margin", "Operating profit margin"))
    if not (quarter and ahead and usd and gm and om and rev and guide_gm and guide_om):
        return {}
    out = {"year": int(quarter[2]), "q": _ORDER.index(quarter[1]) + 1, "usd": usd * 10, "gm": gm, "om": om,
           "eps": _float(r"earnings per share of NT\$([\d.]+)", text),
           "guide": {"year": int(ahead[2]), "q": _ORDER.index(ahead[1]) + 1,
                     "rev": (rev[0] * 10, rev[1] * 10), "gm": guide_gm, "om": guide_om}}
    checks = [("rev", out["usd"]), ("gm", gm), ("om", om)] + [(k, v) for k in _BOUNDS for v in out["guide"][k]]
    after = out["year"] * 4 + out["q"] + 1 == out["guide"]["year"] * 4 + out["guide"]["q"]
    ordered = all(out["guide"][k][0] <= out["guide"][k][1] for k in _BOUNDS)
    return out if after and ordered and all(_BOUNDS[k][0] <= v <= _BOUNDS[k][1] for k, v in checks) else {}


def releases(get, found: list, count: int) -> list[tuple[dt.date, dict]]:
    """最近幾份季報新聞稿,新的在前。季報在 1、4、7、10 月中旬,同一天可能有兩份 6-K。"""
    out: list = []
    for day, folder, name in found:
        if len(out) >= count:
            break
        if day.month not in (1, 4, 7, 10) or not 10 <= day.day <= 22 or "revenue" in name:
            continue
        files = [f["name"] for f in _json(get, f"{ARCHIVE}{folder}/index.json")["directory"]["item"]]
        hit = next((f for f in files if re.fullmatch(r"a\dq\d\de_withguidance\w*\.htm", f)), None)
        parsed = parse_release(_page(get, f"{ARCHIVE}{folder}/{hit}")) if hit else {}
        if parsed:
            out.append((day, parsed))
    return out


def parse_month(text: str) -> dict:
    """每月營收公告 → {year, month, rev, cum},億元。1 月沒有累計,就是單月。"""
    month = re.search(r"revenue for (\w+) (\d{4}) was approximately NT\$([\d.,]+) billion", text)
    if not month or month[1] not in _MONTHS:
        return {}
    number = _MONTHS.index(month[1]) + 1
    # 2026 年 9 月的公告把 NT$ 印成 T$
    total = _float(rf"Revenue for January through {month[1]} {month[2]} totaled N?T\$([\d.,]+) billion", text)
    rev = float(month[3].replace(",", ""))
    cum = rev if number == 1 else total
    return {"year": int(month[2]), "month": number, "rev": rev * 10, "cum": cum * 10} if cum and cum >= rev else {}


def quarter_so_far(get, found: list, year: int, q: int) -> dict:
    """這一季已公布的月營收合計 {total, months, last}。用累計相減:本季最新月份減上一季最後一個月。"""
    first = q * 3 - 2
    docs = [parse_month(_page(get, f"{ARCHIVE}{folder}/{name}")) for _, folder, name in
            [f for f in found if "revenue" in f[2]][:4]]
    now = next((d for d in docs if d and d["year"] == year and first <= d["month"] <= first + 2), None)
    before = next((d for d in docs if d and d["year"] == year and d["month"] == first - 1), None)
    if not now or first > 1 and not before:
        return {}
    return {"total": now["cum"] - (before["cum"] if before else 0), "months": now["month"] - first + 1, "last": now["month"]}


def _rate(quotes: dict, year: int, q: int) -> float | None:
    """這一季美元兌台幣的平均收盤。"""
    rows = [float(v) for d, v in (quotes.get("MARKET_HISTORY") or {}).get("USDTWD") or []
            if str(d)[:4] == str(year) and (int(str(d)[5:7]) + 2) // 3 == q]
    value = sum(rows) / len(rows) if len(rows) >= 20 else None
    return value if value and 25 <= value <= 40 else None


def _against(value: float, low: float, high: float) -> str:
    return "高於上緣" if value > high else "低於下緣" if value < low else "在區間內"


def _span(pair, unit: str) -> str:
    return f"{pair[0]:g}～{pair[1]:g}{unit}"


def _spelled(text: str) -> str:
    """給提示詞與數字核對用:區間兩端都帶單位。"""
    return re.sub(r"([\d.]+)～([\d.]+)( 億美元|%)", r"\1\3到 \2\3", text)


def _para(text: str) -> str:
    return f'<div style="font-size:17px;line-height:1.7;margin:12px 0 0;">{text}</div>'


def _note() -> str:
    return f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin:6px 0 0;">資料：台積電交給美國證交會的正式公告。</div>'


_NAME = "一二三四"


def _progress(quotes: dict, guide: dict, sofar: dict) -> str:
    rate = _rate(quotes, guide["year"], guide["q"])
    if not sofar or not rate:
        return ""
    low, high = guide["rev"]
    first, total = guide["q"] * 3 - 2, sofar["total"]
    if sofar["months"] == 3:
        usd = total / rate
        edge = min(abs(usd - low), abs(usd - high)) < (high - low) * 0.15
        return (f"{first} 到 {first + 2} 月營收合計 {total:,.0f} 億元，用這一季平均匯率 {rate:.1f} 元換算約 {usd:.0f} 億美元，"
                f"{'接近財測邊緣，要等公司的美元數字才能確定' if edge else '財測' + _against(usd, low, high)}。"
                "營收大致已經知道，真正的新資訊是毛利率、下一季展望和資本支出。")
    if sofar["months"] == 2:
        need = [x * rate - total for x in ((low + high) / 2, high)]
        return (f"{first}、{first + 1} 月營收合計 {total:,.0f} 億元。用這一季平均匯率 {rate:.1f} 元換算，{first + 2} 月要做到約 {need[0]:,.0f} 億元"
                f"才落在財測中間，約 {need[1]:,.0f} 億元以上才會超過上緣。")
    return ""


def preview(quotes: dict, release: dict, sofar: dict, when: str) -> dict:
    g = release["guide"]
    name = f"第{_NAME[g['q'] - 1]}季"
    rows = [(f"{name}營收", _span(g["rev"], " 億美元"), f"是否超過 {g['rev'][1]:g} 億"),
            ("毛利率", _span(g["gm"], "%"), f"是否守住 {g['gm'][0]:g}%"),
            ("營業利益率", _span(g["om"], "%"), f"是否守住 {g['om'][0]:g}%")]
    said = YEAR_SAID.get(g["year"])
    if g["q"] == 4 and said:
        rows += [(f"{g['year'] + 1} 年資本支出", f"還沒公布（{g['year']} 年 {said[0]}）", "會不會再提高"),
                 (f"{g['year'] + 1} 年營收成長", f"還沒公布（{g['year']} 年{said[1]}，美元計）", "會不會明顯放慢")]
    elif g["q"] < 4:
        rows.append(("全年展望", "看公司上次法說", "營收成長與資本支出有沒有調整"))
    progress = _progress(quotes, g, sofar)
    better = (f"毛利率或下一季展望高於 {g['gm'][1]:g}%" + ("，或資本支出比今年再高" if g["q"] == 4 else "，或調高全年展望"))
    worse = (f"毛利率低於 {g['gm'][0]:g}%" + ("，或資本支出不增反減" if g["q"] == 4 else "，或調降全年展望"))
    if g["q"] == 4:         # 1 月開的法說,「今年」要講清楚是哪一年
        better, worse = (x.replace("今年", f" {g['year']} 年").replace("資本支出不增反減", f"資本支出低於 {g['year']} 年") for x in (better, worse))
    html = (table(("", "公司上次說", "看什麼"), rows, "27%") + _note() + (_para(progress) if progress else "")
            + _para(f"<b>比公司說的好</b>：{better}。<br><b>比公司說的差</b>：{worse}。<br><b>不算新聞</b>：營收落在財測區間內。"))
    facts = "；".join(f"{a}：公司上次說 {b}，看{c}" for a, b, c in rows) + (f"。{progress}" if progress else "")
    return {"kind": "tsmc_preview", "title": f"台積電{when} 14:00 法說：先看這幾格", "html": html, "facts": _spelled(facts)}


def review(quotes: dict, new: dict, old: dict) -> dict:
    said, g = old["guide"], new["guide"]
    if (new["year"], new["q"]) != (said["year"], said["q"]):
        return {}
    name, following = f"第{_NAME[new['q'] - 1]}季", f"第{_NAME[g['q'] - 1]}季"
    small = f'<div style="font-size:13px;color:{SUB};">'
    done = [(f"{name}營收", _span(said["rev"], " 億美元"), f"{new['usd']:g} 億美元", _against(new["usd"], *said["rev"])),
            ("毛利率", _span(said["gm"], "%"), f"{new['gm']:g}%", _against(new["gm"], *said["gm"])),
            ("營業利益率", _span(said["om"], "%"), f"{new['om']:g}%", _against(new["om"], *said["om"]))]
    middle = sum(g["rev"]) / 2
    pace = (middle / new["usd"] - 1) * 100
    trend = f"中間值 {pace:+.0f}%"
    ahead = [(f"{following}營收", _span(g["rev"], " 億美元"), trend), ("毛利率", _span(g["gm"], "%"), f"原本 {new['gm']:g}%"),
             ("營業利益率", _span(g["om"], "%"), f"原本 {new['om']:g}%")]
    move = (quotes.get("TSM") or {}).get("change_pct")
    reaction = "" if move is None or (quotes.get("TSM") or {}).get("stale") else (
        f"台積電 ADR 當晚{'漲' if move > 0 else '跌'} {abs(move):.1f}%。" if abs(move) >= 0.1 else "台積電 ADR 當晚幾乎沒有變動。")
    eps = f"每股盈餘 {new['eps']:g} 元。" if new.get("eps") else ""
    html = (table(("", "公司上次說", "實際"), [(a, b, f"{c}{small}{d}</div>") for a, b, c, d in done], "27%") + '<div style="height:14px;"></div>'
            + table(("", "下一季展望", f"和{name}比"), ahead, "27%") + _note() + (_para(eps + reaction) if eps + reaction else ""))
    facts = ("；".join(f"{a}：上次說 {b}，實際 {c}（{d}）" for a, b, c, d in done) + "。" + "；".join(f"{a}展望 {b}（和{name}比：{c}）" for a, b, c in ahead) + f"。{eps}{reaction}")
    return {"kind": "tsmc_review", "title": "台積電法說：說到與做到", "html": html, "facts": _spelled(facts)}


def load(get, quotes: dict, today: dt.date, meetings: list, confirmed: set) -> dict:
    """今天該出哪一張;都不是就回空。前瞻只在日期已經正式公告時出;回顧要真的看到當天的新公告。"""
    days = {dt.date.fromisoformat(d) for d in meetings}
    sure = {dt.date.fromisoformat(d) for d in confirmed}
    if today - dt.timedelta(days=1) in days:
        latest = releases(get, filings(get), 2)
        if len(latest) == 2 and latest[0][0] == today - dt.timedelta(days=1):
            return review(quotes, latest[0][1], latest[1][1])
        return {}
    ahead = today if today in days & sure else today + dt.timedelta(days=1) if today + dt.timedelta(days=1) in days & sure else None
    if not ahead:
        return {}
    found = filings(get)
    latest = releases(get, found, 1)
    if not latest or not 60 <= (ahead - latest[0][0]).days <= 120:
        return {}
    guide = latest[0][1]["guide"]
    try:
        sofar = quarter_so_far(get, found, guide["year"], guide["q"])
    except Exception as exc:   # noqa: BLE001 - 少一段換算,表格照出
        print(f"[big-day] 台積電月營收公告讀取失敗: {type(exc).__name__}", flush=True)
        sofar = {}
    return preview(quotes, latest[0][1], sofar, "今天" if ahead == today else "明天")
