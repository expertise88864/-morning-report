"""週日的「本週最重要的一個風險」:固定五格,取代「主題進度」(2026-12-28 使用者同意)。

寫法取自聯準會《金融穩定報告》的近期風險一節:每個風險都寫成「觸發 → 放大 → 影響」。五格與「為什麼是這週」都由程式填,
不呼叫模型:市場押的機率、看哪個數字與門檻、壓力換算、歷史上發生過幾次、到期日與對答案。
壓力換算是「如果發生,過去同一週台股跌多少」,不是預測;之後會漲會跌沒有證據。不進計分與預測。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re
import statistics

import macro_board
import priced_in
from brief_theme import SUB

#: 費半一週跌幅達門檻時,同一週的實際表現(2009～2026,相鄰事件間隔 30 天以上)。離線回測,每年一月重算。
STRESS = {7: {"n": 55, "2330": (-3.9, -12.5), "0050": (-3.4, -10.6)},
          10: {"n": 27, "2330": (-4.4, -14.9), "0050": (-4.6, -17.6)},
          15: {"n": 5, "2330": (-8.3, -11.5), "0050": (-10.0, -12.5)}}
#: 固定名單:風險 → 不隨週次改變的部分。每加一則都要先補歷史基準率與來源,沒有就不能進名單。
RISKS = {
    "export": {
        "title": "晶片出口管制再升級，中國用稀土反制",
        "trigger": "美方擴大晶片管制，或中國恢復稀土出口管制。",
        "words": r"出口管制|晶片管制|晶片法案|實體清單|稀土|MATCH 法案|晶片禁令",
        "path": ("中國限制稀土出口，或美方把維修服務也納入管制", "設備與材料交期拉長，先傷設備股與晶片股的本益比，再看台積電的擴產進度"),
        "watch": (("SOX", "費半", "五日", -7.0),),
        "stress": 10,
        "base": ("2019 年以來美國七次大幅收緊晶片管制，2330 隔天跌 4 次、漲 3 次，中位數 −0.8%，五個交易日後中位數 −1.3%；"
                 "最差是 2022 年 10 月，隔天 −8.3%、五日 −9.4%。中國五次管制關鍵礦物之後，2330 隔天跌 3 次，中位數 −1.7%。"),
        "markets": (("when-will-trump-sign-the-chip-export-bill", r"^(?:December|January)", "川普在 1/8 以前簽字約 {p:.0f}%"),
                    ("will-china-delay-rare-earth-export-controls-by-january-10", r".", "中國在 1/10 以前延後稀土管制約 {p:.0f}%")),
        "due": 14,
    },
    "ai_credit": {
        "title": "AI 公司借錢變貴，資本支出被迫放慢",
        "trigger": "一家大型 AI 公司被調降信用評等、發債失敗，或下修資本支出。",
        "words": r"資本支出.{0,12}(?:下修|放慢|放緩|縮減|過高|疑慮|泡沫)|AI.{0,8}泡沫|公司債|發債|信用違約|CDS|甲骨文|Oracle|CoreWeave|資料中心.{0,8}(?:融資|貸款)",
        "path": ("投資人要求更高利率，靠借錢蓋資料中心的公司先縮手", "AI 伺服器與先進封裝訂單展望下修，台股權值股的本益比先跌"),
        "watch": (("HY", "高收益債利差", "20 日", 0.4),),
        "stress": 10,
        "base": ("2009 年以來投資級公司債（Baa）利差 20 個交易日擴大 0.3 個百分點以上共 15 次，同一段時間 2330 中位數 −6.8%、0050 −7.6%；"
                 "之後 20 日平均反而上漲，但和平常的差別不顯著。"),
        "markets": (("which-ai-companies-default-before-2028", r"^CoreWeave$", "CoreWeave 在 2028 年以前違約約 {p:.0f}%"),),
        "due": 28,
    },
}
_MEDIA = re.compile(r"\s*[-|｜–]\s*[^-|｜–]{1,24}$")      # 標題結尾的媒體名
FIELDS = ("觸發條件", "傳導路徑", "對台股與科技股", "看哪個數字", "歷史上")
DATED = {"export": ("稀土",)}          # 行事曆上這些字樣的日期算在哪個風險頭上
KEEP = 6                               # 帳本留幾則還沒到期的


def pick(days: dict, z: dict, dated: dict, last: str = "") -> str:
    """選哪一則:新聞出現天數(最多 5)＋相關數字動了平常的幾倍(最多 3)＋14 天內有沒有已知日期(2)。上週剛寫過的扣 2。"""
    def score(key):
        return min(len(days.get(key) or {}), 5) + min(abs(z.get(key, 0)), 3) + (2 if dated.get(key) else 0) - (2 if key == last else 0)
    best = max((k for k in RISKS if days.get(k)), key=score, default="")      # 這週沒有報導的不參加,也不擋住別的
    return best if best and score(best) >= 3 else ""      # 沒有夠份量的風險就不寫,不硬湊


def stressed(level: int, history: dict) -> str:
    """費半跌到哪裡、2330 與 0050 依過去同週中位數會在哪裡。"""
    data = STRESS[level]
    sox, tsmc, etf = (history[k][-1][1] for k in ("SOX", "2330", "0050"))
    mid, worst = data["2330"]
    return (f"費半若一週跌 {level}%（從 {sox:,.0f} 點到約 {sox * (1 - level / 100):,.0f} 點）：過去 {data['n']} 次，"
            f"2330 同一週中位數 {mid:+.1f}%、最差 {worst:+.1f}%；用目前 {tsmc:,.0f} 元換算，中位數約 {round(tsmc * (1 + mid / 100) / 5) * 5:,.0f} 元。"
            f"0050 中位數 {data['0050'][0]:+.1f}%，約 {etf * (1 + data['0050'][0] / 100):.1f} 元。".replace("+-", "−").replace("-", "−"))


def prices(key: str, get, fetch_poly=priced_in.fetch_poly) -> list[str]:
    """預測市場的價格;同一題有好幾個日期選項時相加。成交不到 5 萬美元要講出來。"""
    out = []
    for slug, pattern, text in RISKS[key]["markets"]:
        rows = [r for r in fetch_poly(get, slug) if re.search(pattern, r["name"])]
        volume = sum(r["volume"] for r in rows)
        if rows:
            out.append(text.format(p=min(sum(r["p"] for r in rows), 100)) + (f"（成交只有 {volume / 1e4:.1f} 萬美元，僅供參考）" if volume < 50_000 else ""))
    return out


def watching(key: str, data: dict) -> tuple[str, bool]:
    """要看的數字、現在在哪、碰到門檻沒有。"""
    series, name, window, limit = RISKS[key]["watch"][0]
    rows, days = data[series], 5 if window.startswith("五") else 20
    if series == "HY":
        now = rows[-1][1] - rows[-1 - days][1]
        return f"{name} 20 個交易日擴大 {limit:g} 個百分點以上。現在是 {rows[-1][1]:.2f}，20 日變動 {now:+.2f}".replace("-", "−") + "，還沒碰到。" * (now < limit) + "，已經碰到。" * (now >= limit), now >= limit
    now = (rows[-1][1] / rows[-1 - days][1] - 1) * 100
    hit = now <= limit
    return f"{name}五個交易日跌 {abs(limit):g}% 以上。現在 {now:+.1f}%".replace("-", "−") + ("，已經碰到。" if hit else "，還沒碰到。"), hit


def build(key: str, data: dict, priced: list[str], due: dt.date, trigger: str, extra: str = "") -> dict:
    """五格內容。`priced` 是市場機率句子,沒有就寫沒有可靠的價格。"""
    risk = RISKS[key]
    try:
        (seen, hit), stress = watching(key, data), stressed(risk["stress"], data)
    except (KeyError, IndexError) as exc:      # 要看的數字今天抓不到:整則不寫,不留半張表
        print(f"[week-risk] {key} 缺資料,略過: {type(exc).__name__}")
        return {}
    market = "市場押：" + "；".join(priced) + "。" if priced else "沒有成交夠多的預測市場可以參考。"
    path = f"先放大：{risk['path'][0]}。再影響：{risk['path'][1]}。" + extra
    return {"key": key, "title": risk["title"], "hit": hit, "due": due.isoformat(),
            "rows": (trigger + market, path, stress, f"{seen}{due.month}/{due.day} 對答案。", risk["base"])}


def covered(rows: list, monday: dt.date) -> dict:
    """{風險: {日期: 那天最後一則相關標題}};`rows` 是 `week_themes.Archive.rows`。"""
    out: dict = {}
    for key, risk in RISKS.items():
        for r in rows:
            if monday <= r["day"] < monday + dt.timedelta(days=7) and re.search(risk["words"], r["title"], re.I):
                out.setdefault(key, {})[r["day"]] = (r["title"], str(r["row"].get("source") or ""))
    return out


def why(days: dict, dated: dict | None, today: dt.date) -> str:
    """為什麼是這週:幾天有報導、最近一則標題、快到的日期。"""
    last = max(days)
    title, source = days[last]
    for _ in range(3):
        title = _MEDIA.sub("", title) or title
    source = re.split(r"\s*-\s", source)[0]
    text = f"這週有 {len(days)} 天出現相關報導，最近一則是{last.month}/{last.day}「{title}」" + (f"（{source}）" if source else "") + "。"
    if dated:
        text += f"接下來 {dated['date'].month}/{dated['date'].day}：{dated['title']}" + (f"，{dated['note']}" if dated.get("note") else "") + "。"
    return text


def unusual(key: str, data: dict) -> float:
    """相關數字這一段的變動是過去一年同樣長度的幾倍。"""
    series, _, window, _ = RISKS[key]["watch"][0]
    rows, span = data.get(series) or [], 5 if window.startswith("五") else 20
    moves = [(b[1] - a[1]) if series == "HY" else (b[1] / a[1] - 1) for a, b in zip(rows, rows[span:])]
    usual = statistics.pstdev(moves) if len(moves) > 60 else 0
    return abs(moves[-1]) / usual if usual else 0.0


def render(risk: dict, reason: str = "") -> str:
    if not risk:
        return ""
    esc = htmllib.escape
    return (f"<h2>本週最重要的一個風險</h2><h3>{esc(risk['title'])}</h3>"
            + (f'<p style="font-size:17px;line-height:1.7;margin:0 0 14px;">{esc(reason)}</p>' if reason else "")
            + "".join(f'<p style="font-size:17px;line-height:1.7;margin:0 0 14px;"><b>{name}</b><br>{esc(text)}</p>' for name, text in zip(FIELDS, risk["rows"]))
            + f'<p style="font-size:13px;color:{SUB};">「如果發生」是過去同一週的實際跌幅，不是預測；發生之後會漲還是會跌，歷史上沒有固定方向。</p>')


# ---------- 到期對答案 ----------
def touched(row: dict, data: dict) -> bool | None:
    """寫下之後到期之前,要看的數字有沒有碰過門檻;碰過就是碰過,行情還沒到到期日就不能說「沒有」,回 None。"""
    series, _, window, limit = RISKS[row["key"]]["watch"][0]
    rows, span = data.get(series) or [], 5 if window.startswith("五") else 20
    inside = [(b[1] - a[1]) if series == "HY" else (b[1] / a[1] - 1) * 100
              for a, b in zip(rows, rows[span:]) if row["written"] < str(b[0])[:10] <= row["due"]]
    if any(m >= limit if series == "HY" else m <= limit for m in inside):
        return True
    if not inside:
        return None
    last, due = dt.date.fromisoformat(str(rows[-1][0])[:10]), dt.date.fromisoformat(row["due"])
    return None if any((last + dt.timedelta(days=n)).weekday() < 5 for n in range(1, (due - last).days + 1)) else False


def settle(open_rows: list, data: dict, today: dt.date) -> tuple[list[str], list]:
    """(到期的結果, 還沒到期的)。只核對數字;觸發條件有沒有發生,程式無法判斷,不寫。"""
    said, left = [], []
    for row in open_rows:
        if not isinstance(row, dict) or row.get("key") not in RISKS or not row.get("written"):
            continue
        done = touched(row, data) if str(row.get("due")) <= today.isoformat() else None
        if done is None:
            if str(row.get("due")) >= (today - dt.timedelta(days=14)).isoformat():
                left.append(row)             # 到期當天行情還沒進來:下週再對
            continue
        name = RISKS[row["key"]]["watch"][0][1]
        said.append(f"{int(row['written'][5:7])}/{int(row['written'][8:])} 說的風險「{RISKS[row['key']]['title']}」到期：{name}{'碰到' if done else '沒有碰到'}當時寫的門檻。")
    return said, left


def load_open(path) -> list:
    """還沒對答案的風險。沒有檔案是空的;讀不動就拋出,由呼叫端整段略過而且不存檔 —— 不可用空帳本蓋掉還沒對答案的。"""
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("week_risk ledger is not a list")
    return rows


def section(get, closes: dict, archive, upcoming: list, open_rows: list, today: dt.date) -> tuple[str, list]:
    """週日信用:(整段 HTML, 寄出後要存的帳本)。"""
    data = dict(closes) | macro_board.fetch(get, None, today, only=("HY",))
    said, left = settle(open_rows, data, today)
    days = covered(archive.rows, today - dt.timedelta(days=today.weekday())) if archive else {}
    dated = {key: next((e for e in sorted(upcoming or [], key=lambda e: e["date"]) if today < e["date"] <= today + dt.timedelta(days=14)
                        and any(w in str(e.get("title")) for w in words)), None) for key, words in DATED.items()}
    last = max((r["written"], r["key"]) for r in left)[1] if left else ""
    key = pick(days, {k: unusual(k, data) for k in RISKS}, dated, last)
    risk, reason = {}, ""
    if key:
        due = (dated.get(key) or {}).get("date") or today + dt.timedelta(days=RISKS[key]["due"])
        due = max(due + dt.timedelta(days=1), today + dt.timedelta(days=8))         # 至少看滿一週的行情
        risk, reason = build(key, data, prices(key, get), due, RISKS[key]["trigger"]), why(days[key], dated.get(key), today)
        if risk:
            left = [*left, {"key": key, "written": today.isoformat(), "due": due.isoformat()}][-KEEP:]
    result = "".join(f'<p style="font-size:17px;line-height:1.7;margin:0 0 14px;">{htmllib.escape(x)}</p>' for x in said)
    return (render(risk, reason) + result if risk else f"<h2>上次說的風險</h2>{result}" if result else ""), left
