"""週日的「市場已經押多少」:取代預測市場表裡的三場聯準會(2026-12-28 使用者同意)。

  * 利率:聯邦基金期貨各月合約 → 每次會議隱含的變動(所有月份一起解,不逐月硬推)。
  * 事件:Kalshi 與 Polymarket 的價格;成交太少、買賣價差太大就不列。
  * 財報:選擇權價格隱含「財報那天上下幾 %」,對照過去實際幾 %。

只描述市場怎麼押,不是本報的預測;不進計分與預測。網路存取由呼叫端注入,任何失敗就少一列。
"""
from __future__ import annotations

import calendar
import datetime as dt
import html as htmllib
import json
import math
import re

from brief_theme import SUB

CODES = "FGHJKMNQUVXZ"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2/events"
GAMMA = "https://gamma-api.polymarket.com/events"
THIN = 1_000                      # 單一選項成交低於一千美元:不拿它的價格換算
FEW, WIDE = 10_000, 0.10          # 成交低於一萬美元(口)、買賣價差超過 10 個百分點:價格不可靠,不列
CLASH = 10                        # 期貨與預測市場差 10 個百分點以上才兩個都寫
TSMC_USUAL = 3.8                  # 台積電 ADR 過去 12 次法說當天漲跌的平均絕對值(2026-12-28 離線計算,每年一月重算)
TSMC_CAPEX = "tsmc-2027-capex-guidance-above"      # 2027 年 1 月法說的題目;結束後自然不再出現


# ---------- 利率 ----------
def contract(year: int, month: int) -> str:
    return f"ZQ{CODES[month - 1]}{year % 100:02d}.CBT"


def fetch_futures(yf, day: dt.date, months: int = 13) -> dict:
    """{(年, 月): {日期: 收盤}};免金鑰(Yahoo)。"""
    out = {}
    for i in range(months):
        year, month = day.year + (day.month - 1 + i) // 12, (day.month - 1 + i) % 12 + 1
        try:
            rows = yf.Ticker(contract(year, month)).history(period="3mo", auto_adjust=False)["Close"].dropna()
            if len(rows):
                out[(year, month)] = {str(d)[:10]: float(v) for d, v in rows.items() if 80 < v < 101}
        except Exception as exc:  # noqa: BLE001 - 少一個月份,其他月份照算
            print(f"[priced-in] 期貨 {year}-{month:02d} 略過: {type(exc).__name__}")
    return out


def path(futures: dict, day: str, meetings) -> list[dict]:
    """某一天收盤時,每次會議隱含的變動(基點)。會議當天才生效前的舊利率,決議隔天起算新利率。"""
    import numpy as np
    today = dt.date.fromisoformat(day)
    ahead = sorted(m for m in meetings if m > today)
    held = any((m.year, m.month) == (today.year, today.month) for m in meetings if m <= today)
    rows, target = [], []
    for (year, month), closes in sorted(futures.items()):
        if day not in closes or (year, month) < (today.year, today.month) or (held and (year, month) == (today.year, today.month)):
            continue                       # 這個月已經開過會:月均混了新舊利率,會算出超過 100% 的假機率
        size, weights = calendar.monthrange(year, month)[1], [0.0] * (len(ahead) + 1)
        for d in range(1, size + 1):
            weights[sum(m < dt.date(year, month, d) for m in ahead)] += 1 / size
        rows.append(weights)
        target.append(100 - closes[day])
    known = [k for k in range(len(ahead) + 1) if any(r[k] > 0.05 for r in rows)]
    if not rows or known != list(range(len(known))) or len(rows) < len(known):
        return []
    rates, _, rank, _ = np.linalg.lstsq(np.array([r[:len(known)] for r in rows]), np.array(target), rcond=None)
    if rank < len(known):                  # 缺了月份,有的會議算不出唯一答案;最小平方仍會給一組數字,不可用
        return []
    return [{"meeting": ahead[i], "bp": float(rates[i + 1] - rates[i]) * 100, "total": float(rates[i + 1] - rates[0]) * 100}
            for i in range(len(known) - 1)]


def odds(bp: float) -> str:
    """基點 → 讀得懂的話。超出一碼的部分不換算成機率。"""
    if abs(bp) < 1.25:
        return "幾乎沒有押"
    word = "升" if bp > 0 else "降"
    if abs(bp) > 27.5:
        return f"{word}超過一碼（{abs(bp):.0f} 個基點）"
    return f"{word}一碼約 {abs(bp) / 25 * 100:.0f}%" if abs(bp) < 23.75 else f"幾乎確定{word}一碼"


# ---------- 預測市場 ----------
def fetch_kalshi_fed(get) -> dict:
    """{會議年月: {"hike": %, "hold": %, "cut": %, "volume": 口}};不需金鑰。"""
    out = {}
    try:
        reply = get(KALSHI, timeout=15, params={"series_ticker": "KXFEDDECISION", "status": "open", "with_nested_markets": "true"}).json()
        for event in reply.get("events") or []:
            sums, volume = {"hike": 0.0, "hold": 0.0, "cut": 0.0}, 0.0
            for m in event.get("markets") or []:
                bid, ask = float(m["yes_bid_dollars"]), float(m["yes_ask_dollars"])
                if ask - bid > WIDE:
                    break
                name = str(m["yes_sub_title"])
                sums["hike" if name.startswith("Hike") else "cut" if name.startswith("Cut") else "hold"] += (bid + ask) / 2
                volume += float(m.get("volume_fp") or 0)
            else:
                total = sum(sums.values())
                if volume >= FEW and 0.9 < total < 1.15:      # 各選項加起來該是 100%
                    out[event["event_ticker"].split("-")[1]] = {k: v / total * 100 for k, v in sums.items()} | {"volume": volume}
    except Exception as exc:  # noqa: BLE001
        print(f"[priced-in] Kalshi 略過: {type(exc).__name__}")
    return out


def fetch_poly(get, slug: str) -> list[dict]:
    """一個題目的所有選項:[{"name", "p", "volume", "spread"}];成交太少的整題不列。"""
    try:
        event = get(GAMMA, timeout=15, params={"slug": slug}).json()[0]
        if event.get("closed") or float(event.get("volume") or 0) < FEW:
            return []
        rows = []
        for m in event.get("markets") or []:
            if not m.get("closed"):
                rows.append({"name": m.get("groupItemTitle") or m.get("question") or "", "volume": float(m.get("volume") or 0),
                             "spread": float(m["bestAsk"]) - float(m["bestBid"]) if m.get("bestAsk") and m.get("bestBid") else None,
                             "p": float(json.loads(m["outcomePrices"])[0]) * 100})
        return rows
    except Exception as exc:  # noqa: BLE001
        print(f"[priced-in] Polymarket {slug} 略過: {type(exc).__name__}")
        return []


# ---------- 財報 ----------
def event_move(before: tuple, after: tuple) -> float | None:
    """兩個到期日的 (天數, 隱含波動率) → 夾在中間那個事件的預期絕對變動 %。事件前的平常波動先扣掉。"""
    (d0, v0), (d1, v1) = before, after
    extra = v1 ** 2 * d1 / 365 - v0 ** 2 * d1 / 365
    return math.sqrt(extra) * math.sqrt(2 / math.pi) * 100 if d1 > d0 > 0 and extra > 0 else None


def fetch_iv(yf, symbol: str, spot: float, day: dt.date, event: dt.date) -> tuple | None:
    """事件前、後最近的兩個到期日,平價附近買賣權隱含波動率的平均。"""
    try:
        t, picked = yf.Ticker(symbol), []
        dates = [dt.date.fromisoformat(x) for x in t.options]
        for expiry in (max(d for d in dates if day < d < event), min(d for d in dates if d > event)):
            chain, vols = t.option_chain(expiry.isoformat()), []
            for side in (chain.calls, chain.puts):
                live = side[(side.bid > 0) & (side.ask > 0)]
                vols.append(float(live.loc[(live.strike - spot).abs().idxmin()].impliedVolatility))
            picked.append(((expiry - day).days, sum(vols) / 2))
        return tuple(picked)
    except Exception as exc:  # noqa: BLE001
        print(f"[priced-in] {symbol} 選擇權略過: {type(exc).__name__}")
        return None


# ---------- 組成 ----------
def _day(value: dt.date) -> str:
    return f"{value.month}/{value.day}"


def _surprise(bp: float) -> str:
    chance, word = abs(bp) / 25, "升" if bp > 0 else "降"
    if chance >= 0.8:
        return f"不{word}息才算意外；真的{word}息，本身不算新消息"
    return "真的升息或降息才算意外" if chance <= 0.3 else "還沒有定論，會前公布的物價與就業數據都會改變它"


def fed_rows(futures: dict, kalshi: dict, meetings, today: dt.date) -> list[tuple]:
    """最近兩次會議,加上未來一年押到最高(或最低)的那一點。"""
    days = sorted({d for closes in futures.values() for d in closes if d <= today.isoformat()})
    if not days or (today - dt.date.fromisoformat(days[-1])).days > 7:
        return []                          # 價格太舊:寧可不寫
    now = path(futures, days[-1], meetings)
    week = next((d for d in reversed(days) if (dt.date.fromisoformat(days[-1]) - dt.date.fromisoformat(d)).days >= 7), "")
    old = {r["meeting"]: r["bp"] for r in path(futures, week, meetings)} if week else {}
    out = []
    for row in now[:2]:
        text, bp, other = f"期貨押{odds(row['bp'])}", row["bp"], kalshi.get(f"{row['meeting']:%y%b}".upper())
        if row["meeting"] in old:
            text += f"，一週前是{odds(old[row['meeting']])}"
        if other and abs(min(abs(bp) / 25 * 100, 100) - other["hike" if bp > 0 else "cut"]) >= CLASH:
            text += f"；預測市場押升息 {other['hike']:.0f}%、不動 {other['hold']:.0f}%、降息 {other['cut']:.0f}%"
        out.append((f"{_day(row['meeting'])} 聯準會", text, _surprise(bp)))
    if len(now) > 2:
        peak = max(now, key=lambda r: abs(r["total"]))
        steps, word = abs(peak["total"]) / 25, "升" if peak["total"] > 0 else "降"
        if steps >= 1:
            few, many = max(0, round(steps) - 1), round(steps) + 1
            out.append((f"到 {peak['meeting'].year} 年 {peak['meeting'].month} 月", f"期貨押累計{word} {steps:.1f} 碼（一碼是 0.25 個百分點）",
                        f"官員預測或數據讓市場改押只{word} {few} 碼以內，或超過 {many} 碼"))
    return out


def capex_row(rows: list[dict]) -> tuple[str, str]:
    """「資本支出高於多少」各選項 → (押在哪裡, 什麼才算意外)。單位:十億美元 → 億美元。"""
    rows = [r for r in rows if r["volume"] >= THIN and r["spread"] is not None and r["spread"] <= WIDE]
    steps = sorted((float(m[0]), r["p"]) for r in rows if (m := re.search(r"\d+(?:\.\d+)?", r["name"])))
    middle = next((a[0] + (a[1] - 50) / (a[1] - b[1]) * (b[0] - a[0]) for a, b in zip(steps, steps[1:]) if a[1] >= 50 > b[1]), None)
    if middle is None:
        return "", ""
    low, high = next((s for s in reversed(steps) if s[1] >= 75), steps[0]), next((s for s in steps if s[1] <= 25), steps[-1])
    return (f"資本支出押在 {middle * 10:.0f} 億美元附近",
            f"資本支出低於 {low[0] * 10:.0f} 億美元（市場給 {100 - low[1]:.0f}%）或高於 {high[0] * 10:.0f} 億美元（{high[1]:.0f}%）")


def tsmc_row(yf, get, spot: float | None, today: dt.date, meeting: dt.date | None) -> tuple | None:
    """三週內有台積電法說才出現。"""
    if not meeting or not spot or not 3 <= (meeting - today).days <= 21:
        return None
    iv = fetch_iv(yf, "TSM", spot, today - dt.timedelta(days=max(0, today.weekday() - 4)), meeting)      # 週末看到的是週五的價格
    move = event_move(*iv) if iv else None
    said, odd = capex_row(fetch_poly(get, TSMC_CAPEX)) if meeting.year == 2027 and meeting.month == 1 else ("", "")
    parts = ([f"選擇權押 ADR 當天上下約 {move:.1f}%，過去 12 次實際平均 {TSMC_USUAL}%"] if move and 1 < move < 15 else []) + ([said] if said else [])
    return (f"{_day(meeting)} 台積電法說", "；".join(parts), odd or f"當天漲跌超過 {move * 2:.0f}%") if parts else None


def load(yf, get, spot: float | None, today: dt.date, fed, tsmc: dt.date | None) -> list[tuple]:
    """週日信用。每一列各自失敗。"""
    out: list = []
    for name, make in (("聯準會", lambda: fed_rows(fetch_futures(yf, today), fetch_kalshi_fed(get), fed, today)),
                       ("台積電法說", lambda: [r for r in [tsmc_row(yf, get, spot, today, tsmc)] if r])):
        try:
            out += make()
        except Exception as exc:  # noqa: BLE001 - 少一列不影響其他列
            print(f"[priced-in] {name} 略過: {type(exc).__name__}")
    return out


def render(rows: list[tuple]) -> str:
    """`rows`:[(事件, 市場押多少, 什麼才算意外)]。不連網。"""
    rows = [r for r in rows if r and all(r)]
    if not rows:
        return ""
    # 每格都是句子:用標題加段落,不用數字表(手機上長句放進窄欄會很難讀)
    esc = htmllib.escape
    body = "".join(f'<p style="font-size:17px;line-height:1.7;margin:0 0 14px;"><b>{esc(e)}</b><br>{esc(m)}。<br>什麼才算意外：{esc(s)}。</p>' for e, m, s in rows)
    return ("<h2>市場已經押多少</h2>" + body
            + f'<p style="font-size:13px;color:{SUB};">機率由期貨、選擇權與預測市場的價格換算，含風險溢價，不是本報的預測。</p>')
