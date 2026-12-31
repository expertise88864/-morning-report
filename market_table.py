"""跨市場表現表:同一個市場的 1 日、5 日、1 個月、今年漲跌與一年位置(2026-12-22 新版版面)。

收盤與單日漲跌沿用總經資料(那邊已處理換月、亞股盤中與官方匯率);這裡只補較長期間的比較基準。
資料來源與總經指標相同(Yahoo Finance),抓不到就少那幾欄,不影響晨報。不進計分與模型。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import sys

import bar_gaps
import fed_odds
import mail_charts
import news_clock
import second_source
import tw_holidays
from brief_theme import DOWN, INK, LINE, NAVY, SUB, UP

#: 分組 → (顯示名, 鍵, 代號, 是否為利率)
GROUPS: tuple = (
    ("股市", (("加權指數", "TAIEX", "^TWII", False), ("S&P 500", "GSPC", "^GSPC", False),
              ("那斯達克100", "NDX", "^NDX", False), ("費城半導體", "SOX", "^SOX", False),
              ("台積電 ADR", "TSM", "TSM", False), ("日經 225", "N225", "^N225", False),
              ("韓國 KOSPI", "KOSPI", "^KS11", False), ("上證綜指", "SSE", "000001.SS", False))),
    ("利率與匯率", (("美債10年期", "10Y", "^TNX", True), ("美債30年期", "30Y", "^TYX", True),
                    ("美元指數", "DXY", "DX-Y.NYB", False), ("美元兌台幣", "USDTWD", "TWD=X", False))),
    ("商品與波動", (("西德州原油", "WTI", "CL=F", False), ("黃金", "GOLD", "GC=F", False),
                    ("VIX", "VIX", "^VIX", False))),
)
#: 前收與歷史日線同一口徑的市場(期貨換月、匯率官方值、利率不同口徑,不拿來補)
_EXACT_PREV = {"TAIEX", "SOX", "TSM", "VIX", "N225", "KOSPI", "SSE"}
PERIODS = (("d5", 5), ("m1", 21))
#: 不顯示在表裡:兩檔給判斷帳本(call_ledger)核對,12 檔美股給消息時鐘(news_clock)比較個股。
_LEDGER_ONLY = {"2330": "2330.TW", "0050": "0050.TW"} | {k: k for k in news_clock.COMPANIES if k != "2330"}
_SYMBOLS = {key: symbol for _, rows in GROUPS for _, key, symbol, _ in rows} | _LEDGER_ONLY


def fetch(yf) -> dict:
    """{鍵: [(日期, 收盤), …]};整批一次抓。抓不到的少那幾檔,已經抓到的留著;全失敗時表格只剩收盤與單日漲跌。"""
    out: dict = {}
    symbols = _SYMBOLS | fed_odds.symbols(dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date())
    for _ in range(2):      # 整批下載偶爾會漏一兩檔(2026-12-27 連抓三次各漏不同檔),漏的再抓一次
        missing = {k: s for k, s in symbols.items() if k not in out}
        if not missing:
            break
        try:
            frame = yf.download(list(missing.values()), period="13mo", group_by="ticker",
                                auto_adjust=False, progress=False, threads=True)
            found = set(frame.columns.get_level_values(0))
        except Exception as exc:  # noqa: BLE001 - 少幾欄不可讓晨報斷
            print(f"[market-table] 較長期間的價格抓取失敗: {type(exc).__name__}", file=sys.stderr)
            continue
        for key, symbol in ((k, s) for k, s in missing.items() if s in found):
            try:
                closes = _filled(yf, symbol, frame[symbol]["Close"].dropna())
                rows = [(d.strftime("%Y-%m-%d"), float(v)) for d, v in closes.items() if v > 0]
            except Exception as exc:  # noqa: BLE001 - 一檔壞掉不影響其他檔
                print(f"[market-table] {symbol} 的日線無法使用: {type(exc).__name__}", file=sys.stderr)
                continue
            if len(rows) >= 30:
                out[key] = rows
    return out


def _filled(yf, symbol: str, closes):
    """最後兩筆之間少了平日時,逐檔再抓一次短期日線取得那一天(整批下載不附中繼資料)。連假多抓一次、結果相同。"""
    if len(closes) < 2 or not bar_gaps.missing_weekday(closes.index[-2].date(), closes.index[-1].date()):
        return closes
    try:
        recent = bar_gaps.history(yf, symbol, period="5d", auto_adjust=False)["Close"]
        closes, known = closes.copy(), {d.date() for d in closes.index}
        extra = {d.date(): v for d, v in recent.items() if closes.index[-2].date() < d.date() < closes.index[-1].date()}
        for day in sorted(set(extra) - known):
            closes.loc[closes.index[-1].replace(year=day.year, month=day.month, day=day.day)] = float(extra[day])
        return closes.sort_index()
    except Exception as exc:  # noqa: BLE001 - 補不到就用原本的
        print(f"[market-table] {symbol} 缺口補值失敗: {type(exc).__name__}", file=sys.stderr)
        return closes


def measure(rows: list, close: float | None = None, session: str = "", prev: float | None = None,
            prev_day: str = "") -> dict:
    """由歷史收盤算各期間變化。`close` 是信裡要顯示的值,`session` 是它的交易日。

    比較基準一定要落在 `close` 之前:歷史最後一筆就是同一天時不能拿它當前一日。
    `prev`、`prev_day`:官方前一日收盤與它的日期;歷史漏掉那一天時補回去,各期間才不會多算一天。
    日期對得上就是同一天(數字以官方為準)。日期對不上但收盤相同 = 颱風等臨時休市(休市日表沒有),補了反而多算一天;
    「剛好漏一天而且那天漲跌不到 0.01%」遠比臨時休市少見,無法分辨時不補。
    """
    if not rows:
        return {}
    if not close:
        close, session = rows[-1][1], rows[-1][0]
    if session:
        past = [r for r in rows if r[0] < session]
    else:
        same = abs(rows[-1][1] / close - 1) < 0.004
        # 最後一筆就是要顯示的那一天:用它的日期判斷「今年」,新年第一個交易日才不會算成去年
        past, session = (rows[:-1], rows[-1][0]) if same else (rows, "")
    # 知道日期的是證交所數字,漲跌幅兩位小數的換算誤差在 0.005% 內;其他市場兩次取數可能差一點點
    if prev and past and abs(past[-1][1] / prev - 1) > (0.0001 if prev_day else 0.0005):
        same_day = past[-1][0] == prev_day
        past = (past[:-1] if same_day else past) + [(max(prev_day, past[-1][0]), prev)]
    if len(past) < 30:
        return {}
    values = [v for _, v in past]
    out = {"close": close, "d1": (close, values[-1])}
    for name, back in PERIODS:
        out[name] = (close, values[-back])
    year = (session or dt.date.fromisoformat(past[-1][0]).isoformat())[:4]
    before = [v for d, v in past if d[:4] < year]
    if before:
        out["ytd"] = (close, before[-1])
    window = (values + [close])[-252:]
    out["window"] = (len(window), min(window), max(window))
    out["rank"] = round(sum(v <= close for v in window) / len(window) * 100)
    return out


def _known(quotes: dict, key: str) -> tuple[float | None, float | None, str]:
    """信裡其他地方已採用的收盤、前收與交易日,同一封信不可出現兩個數字。"""
    if key == "TAIEX":
        close, pct = (quotes.get("TAIEX_PRED") or {}).get("last_close"), quotes.get("TAIEX_SESSION_PCT")
        # 前一日收盤由證交所公布的漲跌幅換算(2026-12-24 實信:Yahoo 漏了 12/22,-3.61% 寫成 -5.7%)
        return (close, close / (1 + pct / 100) if close and isinstance(pct, (int, float)) else None,
                str(quotes.get("LAST_TRADING_SESSION") or ""))
    row = (quotes.get("TSM") if key == "TSM" else (quotes.get("MACRO") or {}).get(key)) or {}
    if "error" in row or row.get("stale"):
        return None, None, ""
    return row.get("close"), row.get("prev_close"), str(row.get("observed_on") or row.get("date") or "")[:10]


def _previous_day(session: str) -> str:
    """加權指數 `session` 的前一個交易日;日期不明就回空字串。"""
    try:
        return tw_holidays.previous_session(dt.date.fromisoformat(session)).isoformat()
    except ValueError:
        return ""


def rows(quotes: dict, label=lambda key, name: name) -> list:
    """[(分組, [列])];每列帶顯示名、收盤與各期間變化。整列沒有收盤就略過。"""
    history = quotes.get("MARKET_HISTORY") or {}
    out = []
    for group, members in GROUPS:
        lines = []
        for name, key, _, is_rate in members:
            close, prev, session = _known(quotes, key)
            series = history.get(key) or []
            if key in ("TSM",) and (quotes.get("TSM") or {}).get("stale"):
                continue
            data = measure(series, close, session, prev if key in _EXACT_PREV else None,
                           _previous_day(session) if key == "TAIEX" else "")
            close = close or data.get("close")
            if not close:
                continue
            if prev:
                data["d1"] = (close, prev)
            lines.append({"name": label(key, name), "key": key, "close": close, "rate": is_rate,
                          "rank": data.get("rank"), "window": data.get("window"),
                          **{p: change(data.get(p), is_rate) for p in ("d1", "d5", "m1", "ytd")}})
        if lines:
            out.append((group, lines))
    return out


def change(pair, is_rate: bool) -> float | None:
    if not pair or not pair[1]:
        return None
    return round((pair[0] - pair[1]) * 100) if is_rate else round((pair[0] / pair[1] - 1) * 100, 2)


def _cell(value, is_rate: bool) -> str:
    if value is None:
        return "–"
    text = f"{value:+.0f}bp" if is_rate else f"{value:+.1f}%"
    if float(text.rstrip("bp%")) == 0:
        return "0bp" if is_rate else "0.0%"
    return f'<span style="color:{UP if value > 0 else DOWN};">{text}</span>'


def _close(row: dict) -> str:
    value = row["close"]
    return f"{value:.2f}%" if row["rate"] else f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}"


def table(head: tuple, body: list, first: str, even: bool = False) -> str:
    """數字表共用樣式。`data-mobile-layout=table`:手機上維持表格,不拆成一張張卡片。
    `even`:第一欄以外等寬,整張表不會超出信件寬度。"""
    # 留白用 cellpadding、框線放在列上:每格不帶樣式,整張表省下一半以上的大小
    def cells(kind: str, row) -> str:
        return "".join(f'<{kind}{" align=right" if i else ""}'
                       f'{f" width={first}" if kind == "th" and not i else ""}>{c}</{kind}>' for i, c in enumerate(row))
    lines = [f'<tr align=left valign=top style="font-size:13px;color:{SUB};border-bottom:1px solid {INK};">{cells("th", head)}</tr>']
    for row in body:
        if len(row) == 1:
            lines.append(f'<tr><td colspan={len(head)} style="padding-top:16px;font-weight:700;color:{NAVY};">{row[0]}</td></tr>')
        else:
            lines.append(f'<tr valign=top style="border-bottom:1px solid {LINE};">{cells("td", row)}</tr>')
    return (f'<table data-mobile-layout="table" cellpadding={2 if even else 4} style="width:100%;{"table-layout:fixed;" if even else ""}border-collapse:collapse;font-size:15px;'
            f'line-height:1.6;font-variant-numeric:tabular-nums;">{"".join(lines)}</table>')


def _under(text: str) -> str:
    """格子裡的第二行小字。七欄排不進手機寬度(會把整封信撐寬、被 Gmail 等比縮小),收盤與位置改放第二行。"""
    return f'<div style="font-size:13px;color:{SUB};">{text}</div>'


def _name(text: str) -> str:
    """括號裡的時點說明(今日盤中、官方匯率日期)另起一行小字,手機上才不會擠成四行。"""
    main, sep, note = text.partition("（")
    small = _under(htmllib.escape(note.rstrip("）"))) if sep else ""
    return htmllib.escape(main.strip()) + small


def ytd_name(quotes: dict) -> str:
    """「今年」那一欄的名字:新年第一次收盤之前,表上的漲跌還是去年全年的(1/1~1/4 的信)。"""
    last, today = (str(quotes.get(k) or "")[:4] for k in ("LAST_TRADING_SESSION", "REPORT_DAY"))
    return f"{last} 年" if last and today and last < today else "今年"


def render(quotes: dict, label=lambda key, name: name, reading: str = "", notes: tuple = (), facts: list | None = None) -> str:
    groups = rows(quotes, label)
    if not groups and not any(notes):
        return ""
    body = []
    for group, lines in groups:
        body.append((group,))
        for r in lines:
            body.append((_name(r["name"]), _close(r), *(_cell(r[p], r["rate"]) for p in ("d1", "d5", "ytd"))))
    from brief_blocks import paragraphs   # brief_blocks 用到這裡的 table,放函式內避免循環
    note = "".join(f'<div style="font-size:17px;line-height:1.7;margin:0 0 16px;">{p}</div>'
                   for text in (reading, *(facts or [])) if text for p in paragraphs(htmllib.escape(text, quote=False)))
    return ("<h2>市場數字</h2>" + note
            + table(("", "收盤", "1 日", "5 日", ytd_name(quotes)), body, "30%", even=True)
            + "".join(f'<div style="font-size:13px;line-height:1.6;color:{SUB};margin-top:6px;">{htmllib.escape(n)}</div>'
                      for n in ("利率的變化以 bp 表示，1bp＝0.01 個百分點", *notes, second_source.note(quotes)) if n)
            + mail_charts.position(groups))


def prompt_block(quotes: dict) -> str:
    """給模型寫「怎麼讀」用的同一份數字;模型不可自行計算期間漲跌。"""
    lines = []
    for _, members in rows(quotes):
        for r in members:
            unit = "bp" if r["rate"] else "%"
            parts = [f"{zh} {r[p]:+g}{unit}" for zh, p in (("1日", "d1"), ("5日", "d5"), ("1個月", "m1"), (ytd_name(quotes), "ytd"))
                     if r[p] is not None]
            lines.append(f"- {r['name']} {_close(r)}：" + "、".join(parts))
    return "\n".join(lines)
