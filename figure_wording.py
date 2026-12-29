"""新聞裡算錯的百分比、會看錯的期間與沒有根據的方向詞,寄出前由程式改掉(2026-12-29 實信)。

12-29 照抄一則來源:「2027 年約 9,400 億美元,高於今年約 6,500 億美元,增幅約 25%」——兩個數字算出來是 45%。
來源自己算錯時,逐字核對抓不到,只能重算;對不上就刪掉那個百分比,兩個原始數字留著。純文字,不碰網路。
"""
from __future__ import annotations

import datetime as dt
import re

_NUM, _UNIT = r"\d[\d,]*(?:\.\d+)?", r"(?:萬億|兆|億|萬)?\s?(?:美元|歐元|日圓|英鎊|人民幣|元)?"
_SAID = rf"(?P<cut>\s*[，、（(]\s*(?P<way>增幅|漲幅|降幅|跌幅)\s*(?:約|達|為|逾|近|高達)*\s*(?P<pct>{_NUM})\s*[%％](?:(?P<tail>[）)]|[，、]\s*)|(?=[。；\n]|$)))"
#: 「A 高於(今年約) B,增幅 X%」:B 是基準
_OVER = re.compile(rf"(?P<new>{_NUM})\s?(?P<u1>{_UNIT})\s*[，、]?\s*(?:高於|多於|低於|少於)[^，。；、\d]{{0,8}}(?P<old>{_NUM})\s?(?P<u2>{_UNIT}){_SAID}")
#: 「從 A 下修至 B,降幅 X%」:A 是基準。沒有「從、由」的「漲 1,186 點至 39,381 點」不是這個意思
_FROM = re.compile(rf"(?:從|由|自)[^，。；、\d]{{0,6}}(?P<old>{_NUM})\s?(?P<u1>{_UNIT})[^，。；\d]{{0,10}}(?:至|到|為)[^，。；、\d]{{0,4}}(?P<new>{_NUM})\s?(?P<u2>{_UNIT}){_SAID}")
_SCALE = {"萬億": 1e12, "兆": 1e12, "億": 1e8, "萬": 1e4}
_SPAN = re.compile(r"(外資|投信|自營商|法人)\s?(\d{1,2}) 日(?=\s?(?:仍|還|累[計積]|合計|淨|[買賣]超))")
_ADR = re.compile(r"[，、]\s*(?:以|來)?(?:確認|驗證|反映)\s*(?:台積電|TSM)?\s*ADR\s*(?:的)?(偏多|偏空|走強|走弱)(?:的)?(?:傳導|訊號|方向|效應)?(?=[，。；（(\n]|$)")

#: 模型照抄提示詞裡的欄位說法與指標名稱(12-30 實信)
_OPEN = re.compile(r"(?:2330|台積電(?:（2330[^（）]*）)?)\s*今[日天]的?(?:模型)?(?:主要)?參考(?:價位?)?\s*[約為是]?\s*(\d[\d,]*\.\d+)\s*元")
_JOINT = re.compile(r"(?:類股相關結構壓縮(?:訊號)?(?:出現)?[，：]?\s*)?Absorption Ratio\s*(?:近期)?(?:的)?標準化偏移\s*[達為]?\s*\+?(\d+(?:\.\d+)?)\s*(?:σ|個標準差)")
_TAG = re.compile(r"[，、；]\s*這個(?:部位|數字)只是規模標記")


def _value(number: str, unit: str) -> tuple[float, str]:
    scale = next((k for k in _SCALE if unit.startswith(k)), "")
    return float(number.replace(",", "")) * _SCALE.get(scale, 1), unit[len(scale):].strip()


def _check(m: re.Match) -> str:
    u1, u2 = m["u1"].strip() or m["u2"].strip(), m["u2"].strip() or m["u1"].strip()      # 「900 增至 1,200 億元」:單位只寫一次
    (new, kind), (old, base) = _value(m["new"], u1 if m.re is _OVER else u2), _value(m["old"], u2 if m.re is _OVER else u1)
    if not old or (kind and base and kind != base):
        return m[0]
    real, said = abs(new - old) / old * 100, float(m["pct"].replace(",", ""))
    # 原始數字常是約略值,四捨五入會差一點;差到 3 個百分點又超過一成五才算寫錯
    if abs(real - said) <= max(3, real * 0.15):
        return m[0]
    whole, tail = m["cut"], m["tail"] or ""
    opened = whole.lstrip()[0] in "（("
    if opened and not tail:              # 括號沒有收尾,不動
        return m[0]
    print(f"[figures-check] 百分比和前面兩個數字對不上,刪掉:寫 {said:g}%,算出 {real:.0f}%", flush=True)
    keep = tail if not opened else "" if tail in "）)" else "（"      # 「（漲幅 12%，維持買進）」→「（維持買進）」
    return m[0][:len(m[0]) - len(whole)] + keep


def percents(text: str) -> str:
    """增幅、降幅重算一次;和同一句的兩個數字對不上就刪掉百分比。"""
    return _FROM.sub(_check, _OVER.sub(_check, text))


def spans(text: str, today: dt.date) -> str:
    """「外資 30 日仍賣超」像是在講 30 日那天 → 「外資近 30 日」。可能真的是日期時(最近七天)不動。"""
    recent = {(today - dt.timedelta(days=n)).day for n in range(8)}
    return _SPAN.sub(lambda m: m[0] if int(m[2]) in recent else f"{m[1]}近 {m[2]} 日", text)


def adr(text: str, pct) -> str:
    """ADR 幾乎沒動或方向相反時,「確認 ADR 偏多傳導」這半句沒有根據(12-29:ADR 只跌 0.02%)。"""
    if not isinstance(pct, (int, float)) or pct != pct:
        return text
    return _ADR.sub(lambda m: m[0] if (pct >= 0.3 if m[1] in ("偏多", "走強") else pct <= -0.3) else "", text)


def plain(text: str) -> str:
    """欄位說法與英文指標換成讀者看得懂的話;開盤價寫到小數點後兩位沒有意義。"""
    text = _OPEN.sub(lambda m: f"本報估 2330 今天開盤約 {float(m[1].replace(',', '')):,.0f} 元", text)
    return _TAG.sub("", _JOINT.sub(lambda m: f"類股同漲同跌的程度高於平常 {m[1]} 個標準差", text))


def apply(text: str, quotes=None, today: dt.date | None = None) -> str:
    """寄出前的一步;失敗就用原文。"""
    try:
        quotes = quotes or {}
        day = today or dt.date.fromisoformat(str(quotes.get("REPORT_DAY") or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date())[:10])
        row = quotes.get("TSM") or {}
        return adr(spans(percents(plain(str(text or ""))), day), None if row.get("stale") else row.get("change_pct"))
    except Exception as exc:   # noqa: BLE001 - 少改幾個字不可讓晨報斷
        print(f"::warning::figure_wording_failed:{type(exc).__name__}", flush=True)
        return text
