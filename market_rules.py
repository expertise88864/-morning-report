"""現在生效的市場規則:平盤以下能不能放空(2026-12-28 使用者同意)。

證交所每天公布「平盤下得融(借)券賣出之證券名單」。2026-11-23 起全部上市股票都標「*」(禁止);平常只有前一天
大跌的那幾檔有標(11/20 大跌隔天也只有 56%)。限空期間融券、借券變少是規則造成的,不能寫成空方回補或軋空。
只讀今天與上一個交易日兩份名單;讀不到就整行不寫,不沿用舊狀態。不進計分與預測。
"""
from __future__ import annotations

import re

URL = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT92U?response=json&date="
ALL, LIFTED = 0.95, 0.60
_SHORT = re.compile(r"融券|借券|放空|空單")
_WRONG = re.compile(r"回補|軋空|認輸|放空意願|看空的?(?:人|力道)[^。]{0,6}(?:減|少)|轉多")
_FUTURES = re.compile(r"期貨|台指|期指|未平倉|口")


def _day(get, day: str) -> dict:
    """`{"share", "n", "etf"}`:四碼股票裡禁止平盤下放空的比例、檔數,以及 0050 有沒有被禁。日期對不上回空字典。"""
    data = get(URL + day.replace("-", ""), timeout=15, headers={"User-Agent": "Mozilla/5.0"}).json()
    if data.get("stat") != "OK" or str(data.get("date")) != day.replace("-", "") or "平盤下" not in str((data.get("fields") or [""])[-1]):
        return {}
    marks = {str(r[0]).strip(): "*" in str(r[-1]) for r in data.get("data") or []}
    stocks = [v for code, v in marks.items() if re.fullmatch(r"[1-9]\d{3}", code)]
    return {"share": sum(stocks) / len(stocks), "n": sum(stocks), "etf": marks.get("0050", False)} if len(stocks) >= 500 else {}


def load(get, quotes: dict, target: str) -> dict:
    """`{"state": "banned" | "lifted", ...}`;平常日與讀不到都是空字典。"""
    try:
        now = _day(get, str(target)[:10])
        if now.get("share", 0) >= ALL:
            return {"state": "banned", **now}
        if now and now["share"] < LIFTED:
            before = _day(get, str(quotes.get("LAST_TRADING_SESSION") or "")[:10])
            if before.get("share", 0) >= ALL:
                return {"state": "lifted", "before": before["n"], **now}
    except Exception as exc:   # noqa: BLE001 - 少一行規則不可讓晨報斷
        print(f"[market-rules] 略過: {type(exc).__name__}", flush=True)
    return {}


def text(rules: dict | None) -> str:
    state = (rules or {}).get("state")
    if state == "banned":
        return "市場規則：上市股票目前不能在平盤以下放空" + ("。" if (rules or {}).get("etf") else "（0050 不受限）。")
    if state == "lifted":
        return f"今天起恢復平盤以下可放空：受限的上市股票由 {rules['before']:,} 檔降到 {rules['n']:,} 檔。" if rules else ""
    return ""


def prompt_note(rules: dict | None) -> str:
    if (rules or {}).get("state") != "banned":
        return f"※ {text(rules)}\n" if text(rules) else ""
    return ("※ 台股目前禁止在平盤以下放空，融券與借券賣出是被規則壓低的：不得把融券、借券減少寫成空方回補、軋空或看法轉多，"
            "也不得用它們支持多空判斷。\n")


def scrub(body: str, rules: dict | None) -> str:
    """限空期間,把「融券減少＝空方回補」這種句子整句拿掉;期貨空單的回補不受影響。"""
    if (rules or {}).get("state") != "banned" or not isinstance(body, str):
        return body
    return re.sub(r"[^。；\n|｜]*[。；]", lambda m: "" if _SHORT.search(m[0]) and _WRONG.search(m[0]) and not _FUTURES.search(m[0]) else m[0], body)
