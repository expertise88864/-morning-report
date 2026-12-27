"""月營收總表:每月官方資料到齊後的第一封平日信出現一次(2026-12-27 使用者同意)。

資料是證交所的上市公司每月營收(`official_numbers` 每天本來就抓),數字由程式直接填,不經過模型 ——
12 月的信把南亞科、研華的年增率寫錯過。公司名單是固定的大型與產業代表股,不讀任何持股設定。
資料月份不是上個月、或家數不到 1,000 時,當天不出,隔天再看;每月 25 日以後不補。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re

import official_numbers
from brief_theme import SUB
from market_table import table

COMPANIES = (("2330", "台積電"), ("2317", "鴻海"), ("2382", "廣達"), ("6669", "緯穎"),
             ("2454", "聯發科"), ("2308", "台達電"), ("2345", "智邦"), ("2408", "南亞科"))
MIN_LISTED, LAST_DAY, MIN_GROUP = 1000, 25, 5
_SKIP = ("金融保險業", "存託憑證", "其他")      # 金融業營收隨資產評價大幅波動,不和其他產業比
_SHORT = {"電腦及週邊設備業": "電腦週邊", "電子零組件業": "電子零組件", "生技醫療業": "生技醫療"}


def _wanted(today: dt.date) -> str:
    last = today.replace(day=1) - dt.timedelta(days=1)
    return f"{last.year - 1911}{last.month:02d}"


def _pct(now: float, before: float) -> float | None:
    return (now / before - 1) * 100 if before else None


def _shown(history: list | None) -> list[str]:
    return [str(r["revenue_table"]) for r in history or [] if isinstance(r, dict) and r.get("revenue_table")]


def marker(card: dict | None, history: list | None, today: str) -> str | None:
    """存進歷史的「月份@第一次出現的日期」。沒有新表的日子照抄最近一次:同一個目標交易日的紀錄會被後一天覆蓋,
    只記在當天的話,週六出過的表到週二會再出一次(外審 PR #131)。"""
    return f"{card['ym']}@{today}" if card else max(_shown(history), default=None)


def build(data: dict, history: list | None, today: dt.date) -> dict:
    """{ym, month, listed, total, yoy, mom, rows, groups};還不能出或這個月出過了就回空。"""
    wanted = _wanted(today)
    if today.day > LAST_DAY or any(m.startswith(f"{wanted}@") and not m.endswith(today.isoformat()) for m in _shown(history)):
        return {}
    listed = {c: d for c, d in data.items() if d.get("listed") and d.get("ym") == wanted and d.get("rev") is not None}
    whole = [d for d in listed.values() if d.get("last") is not None and d.get("ago") is not None]
    if len(whole) < MIN_LISTED or any(code not in listed for code, _ in COMPANIES):
        return {}
    groups: dict[str, list] = {}
    for d in whole:
        groups.setdefault(d.get("sector") or "", []).append(d)
    ranked = sorted(((_SHORT.get(name, name.removesuffix("工業").removesuffix("業")), _pct(sum(d["rev"] for d in g), sum(d["ago"] for d in g)))
                     for name, g in groups.items() if name and name not in _SKIP and len(g) >= MIN_GROUP and sum(d["ago"] for d in g) > 0),
                    key=lambda x: -x[1])
    total = sum(d["rev"] for d in whole)
    return {"ym": wanted, "month": int(wanted[-2:]), "listed": len(whole), "total": total,
            "yoy": _pct(total, sum(d["ago"] for d in whole)), "mom": _pct(total, sum(d["last"] for d in whole)),
            "rows": [(name, listed[code]["rev"], listed[code].get("mom"), listed[code].get("yoy")) for code, name in COMPANIES],
            "best": ranked[:3], "worst": ranked[-2:] if len(ranked) >= 6 else []}


def load(get, history: list | None, today: dt.date) -> dict:
    """抓官方數字(供全信核對),順便算這個月的總表。算不出來只少這張表。"""
    official_numbers.load(get)
    try:
        return build(official_numbers._DATA, history, today)
    except Exception as exc:   # noqa: BLE001 - 少一張表不可讓晨報斷
        print(f"[revenue] 月營收總表略過: {type(exc).__name__}", flush=True)
        return {}


def rule(card: dict | None) -> str:
    """提示詞用:有總表的那天,請模型不要再逐家報營收。沒有就回空字串。"""
    if not card:
        return ""
    return (f"- 今天信裡有程式排的 {card['month']} 月營收總表({'、'.join(name for _, name in COMPANIES)}與各產業)。"
            "單純報月營收數字的新聞不必寫;有原因、訂單或展望等新資訊的才寫,重點放在那個新資訊。\n")


def _sign(value: float | None) -> str:
    return "—" if value is None else f"{value:+.1f}%"


def _reading(card: dict) -> str:
    month, yoy, mom = card["month"], card["yoy"], card["mom"]
    before = 12 if month == 1 else month - 1
    if month in (1, 2):
        return "春節落在 1 月或 2 月每年不同，單月增減會失真，" + ("要等 2 月數字出來合併看。" if month == 1 else "1、2 月合併起來看才準。")
    if yoy > 0 and mom < 1:
        pace = f"和 {before} 月幾乎持平" if mom > -1 else f"比 {before} 月少了 {abs(mom):.1f}%"
        return f"和去年比仍在成長，但{pace}，{month} 月沒有再加速。"
    if yoy > 0:
        return f"和去年比成長，也比 {before} 月多 {mom:.1f}%，動能還在往上。"
    return f"比去年同月少 {abs(yoy):.1f}%，整體營收已經在衰退。"


def render(card: dict | None) -> str:
    if not card:
        return ""
    def names(items) -> str:
        return "、".join(f"{htmllib.escape(name)} {value:+.0f}%" for name, value in items)
    strong = (f"年增最多的產業：{names(card['best'])}" + (f"；最弱：{names(card['worst'])}" if card["worst"] else "")
              + "。金融業營收受資產評價影響大，沒有列入。") if card["best"] else ""
    return (f"<h3>{card['month']} 月營收總表</h3>"
            f'<div style="font-size:17px;line-height:1.7;margin:0 0 10px;">{card["listed"]:,} 家上市公司合計 {card["total"] / 1e4:.2f} 兆元，'
            f'年增 {card["yoy"]:.1f}%、月增 {card["mom"]:.1f}%。{_reading(card)}</div>'.replace("增 -", "減 ")
            + table(("公司", "億元", "月增", "年增"), [(name, f"{rev:,.0f}", _sign(mom), _sign(yoy)) for name, rev, mom, yoy in card["rows"]], "28%")
            + f'<div style="font-size:15px;line-height:1.7;margin:10px 0 0;">{strong}</div>'
            + f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin:4px 0 18px;">資料：證交所上市公司每月營收，不含上櫃。</div>')


def place(page: str, card: dict | None) -> str:
    """放在「台灣」段的標題下面;找不到那個標題就接在分析最後。"""
    block = render(card)
    if not block:
        return page
    head = re.search(r"<h2\b[^>]*>\s*(?:十、\s*)?台灣(?:本地動態)?\s*(?:[（(][^<]*)?</h2>", page)
    return page[:head.end()] + block + page[head.end():] if head else page + block
