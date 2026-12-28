"""總經五面向(每月第一個週日;2026-12-28 使用者同意)。

成長、通膨、政策、資金、風險偏好各兩三個指標:最新值、上一次、在過去一年排第幾。只描述,不進計分與預測。
"""
from __future__ import annotations

import csv
import datetime as dt
import html as htmllib
import io

from brief_theme import SUB
from econ_dates import FRED
from market_table import table

#: 鍵 → (FRED 代號, 讀者看的名稱)
FRED_KEYS = {"HY": "BAMLH0A0HYM2", "REAL10": "DFII10", "BE10": "T10YIE", "2Y": "DGS2", "NFCI": "NFCI", "ICSA": "ICSA",
             "COREPCE": "PCEPILFE", "PAYEMS": "PAYEMS"}
YAHOO = {"MOVE": "^MOVE", "JPY": "JPY=X"}


def fetch(get, yf, today: dt.date, only: tuple = ()) -> dict:
    """跨市場表沒有的序列:{鍵: [(日期, 值)]}。每一條各自失敗。`only`:只要其中幾條。"""
    out, since = {}, (today - dt.timedelta(days=430)).isoformat()
    for key, code in FRED_KEYS.items():
        if only and key not in only:
            continue
        try:
            reply = get(FRED, timeout=10, params={"id": code, "cosd": since})
            reply.raise_for_status()
            rows = [(d, float(v)) for d, v in list(csv.reader(io.StringIO(reply.text)))[1:] if v not in ("", ".")]
            if rows:
                out[key] = rows
        except Exception as exc:  # noqa: BLE001
            print(f"[macro-board] {key} 略過: {type(exc).__name__}")
    for _ in range(2):                # 整批下載偶爾漏一兩檔,漏的再抓一次(與 market_table 相同)
        missing = {k: c for k, c in YAHOO.items() if k not in out and not only}
        try:
            frame = yf.download(list(missing.values()), period="13mo", group_by="ticker", auto_adjust=False, progress=False) if missing else None
            for key, code in missing.items():
                closes = frame[code]["Close"].dropna()
                if len(closes) > 30:
                    out[key] = [(d.strftime("%Y-%m-%d"), float(v)) for d, v in closes.items()]
        except Exception as exc:  # noqa: BLE001
            print(f"[macro-board] 匯率與波動率略過: {type(exc).__name__}")
    return out


def rank(rows: list) -> float:
    """最新值在過去一年排第幾(0 最低、100 最高)。"""
    since = (dt.date.fromisoformat(str(rows[-1][0])[:10]) - dt.timedelta(days=365)).isoformat()
    values = [v for d, v in rows if str(d) >= since]      # 用日期切:週資料一年只有 52 筆
    return sum(v <= values[-1] for v in values) / len(values) * 100


# ---------- 週日:五面向 ----------
def _cell(data: dict, key: str, digits: int, unit: str, old: int = 5, scale: float = 1) -> tuple | None:
    rows = data.get(key) or []
    if len(rows) <= old:
        return None
    return f"{rows[-1][1] * scale:,.{digits}f}{unit}", f"{rows[-1 - old][1] * scale:,.{digits}f}", (f"{rank(rows):.0f}" if len(rows) >= 50 else "—")


def facets(data: dict) -> list:
    """五面向各 2 列:(指標, 最新值, 一週前, 一年位置)。月資料的「一週前」欄放上一期。"""
    def row(name, key, digits, unit, old=5, scale=1.0):
        cell = _cell(data, key, digits, unit, old, scale)
        return (name, *cell) if cell else None
    pce = data.get("COREPCE") or []
    jobs = data.get("PAYEMS") or []

    def three(back):
        return ((pce[-1 - back][1] / pce[-4 - back][1]) ** 4 - 1) * 100

    def avg(back):
        return (jobs[-1 - back][1] - jobs[-4 - back][1]) / 30
    groups = (
        ("成長", (row("初領失業金", "ICSA", 1, " 萬人", 1, 1e-4), ("非農三個月平均", f"{avg(0):+.1f} 萬人", f"{avg(1):+.1f}", "—") if len(jobs) > 5 else None)),
        ("通膨", (("核心 PCE 三個月年化", f"{three(0):.1f}%", f"{three(1):.1f}", "—") if len(pce) > 5 else None, row("10 年期通膨補償", "BE10", 2, "%"))),
        ("政策", (row("美債 2 年期", "2Y", 2, "%"), row("10 年期實質利率", "REAL10", 2, "%"))),
        ("資金", (row("高收益債利差", "HY", 2, "%"), row("金融情勢 NFCI", "NFCI", 2, "", 1))),
        ("風險偏好", (row("VIX", "VIX", 1, ""), row("債市波動 MOVE", "MOVE", 0, ""), row("美元兌日圓", "JPY", 1, ""))))
    return [(name, [r for r in rows if r]) for name, rows in groups if any(rows)]


def render(data: dict, words: dict | None = None) -> str:
    """`words`:{面向: 一句結論}(模型寫、可省略)。不連網。"""
    body = []
    for name, rows in facets(data):
        said = (words or {}).get(name, "")
        body.append((htmllib.escape(name + (f"｜{said}" if said else "")),))
        body.extend(tuple(htmllib.escape(c) for c in r) for r in rows)
    return "" if not body else ("<h2>總經五面向</h2>" + table(("指標", "最新", "上一次", "一年位置"), body, "40%")
        + f'<p style="font-size:13px;color:{SUB};">上一次：日資料是五個交易日前，週與月資料是前一期。一年位置：0 是一年最低，100 是最高。NFCI 高於 0 代表資金比歷史平均緊。</p>')
