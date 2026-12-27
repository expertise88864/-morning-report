"""2330 與 0050 預估公式的並行測試:納入夜盤台指期(2026-12-27 使用者同意,先並行 20 個交易日再切換)。

現行 2330 只看 ADR,0050 由加權與 2330 推算,都沒有用足夜盤。2022-07~2026-06 逐日重播,納入夜盤後
2330 平均誤差 0.84% → 0.65%、0050 0.45% → 0.35%,每一年都比較準。係數用 2026-05-14 以前的資料估出。
這裡只另外算一份存進歷史、收盤後比較誤差;信裡的預估、權重與計分都不受影響。切換要另外改程式。
"""
from __future__ import annotations

DAYS = 20
_SHOW_FROM = 5
#: 標的 → (夜盤係數, 台積電 ADR 係數)
WEIGHTS = {"2330": (1.06, 0.21), "0050": (0.91, 0.07)}
#: 標的 → (現行預測, 實際開盤, 前一日收盤)欄位
_FIELDS = {"2330": ("weighted_final_2330", "actual_open_2330", "prev_close_2330"),
           "0050": ("pred_0050", "actual_open_0050", "last_0050")}
_NAMES = {"2330": "台積電", "0050": "0050"}


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else None


def predict(last_2330, last_0050, night_pct, adr_pct, ex_dividend=None) -> dict:
    """要存進歷史的欄位;夜盤或 ADR 缺一個就不算,除息日的那一檔也不算(昨收和開盤不能直接比)。"""
    night, adr = _number(night_pct), _number(adr_pct)
    out = {}
    for name, last in (("2330", _number(last_2330)), ("0050", _number(last_0050))):
        if last and night is not None and adr is not None and not (ex_dividend or {}).get(name):
            a, b = WEIGHTS[name]
            out[f"shadow_{name}"] = round(last * (1 + (a * night + b * adr) / 100), 2)
    return out


def progress(history: list | None, today: str) -> dict:
    """{標的: {"n", "new", "now"}}:同一批交易日的平均誤差(%),分母都用前一日收盤。"""
    out = {}
    for name, (now_key, open_key, prev_key) in _FIELDS.items():
        days = {}
        for record in history or []:
            day = str((record or {}).get("target_session_date") or "")
            new, now, actual, prev = (_number(record.get(k)) for k in (f"shadow_{name}", now_key, open_key, prev_key))
            if day and day < today and new and now and actual and prev and 0.8 < actual / prev < 1.25:
                days[day] = (abs(new - actual) / prev * 100, abs(now - actual) / prev * 100)
        if days:
            out[name] = {"n": len(days), "new": sum(d[0] for d in days.values()) / len(days),
                         "now": sum(d[1] for d in days.values()) / len(days)}
    return out


def sentence(history: list | None, today: str) -> str:
    """預估表下面的一句進度;不到 5 天先不寫。"""
    stats = {k: s for k, s in progress(history, today).items() if s["n"] >= _SHOW_FROM}
    if not stats:
        return ""
    n = min(s["n"] for s in stats.values())
    text = f"新公式（納入夜盤台指期）並行測試第 {n} 個交易日：" + "；".join(
        f"{_NAMES[k]}平均誤差 {s['new']:.2f}%，現行 {s['now']:.2f}%" for k, s in stats.items()) + "。"
    if n < DAYS:
        return text + f"滿 {DAYS} 天再決定是否切換。"
    return text + ("已滿 20 天且兩檔都比較準，可以切換。" if len(stats) == 2 and all(s["new"] < s["now"] for s in stats.values())
                   else "已滿 20 天但沒有全部變準，維持現行公式。")
