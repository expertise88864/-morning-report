"""專有名詞第一次出現時,由程式補一句固定的白話(2026-12-28 使用者同意)。

14 封信裡有 49 處金融、航運與半導體名詞沒有解釋。交給模型補會漏、也會改壞意思,所以用固定清單:
一封信最多 5 個、合計 60 字以內、一句最多一個,只補內文;標題、已經解釋過的、最近一週補過的都不補。純文字,不碰網路。
"""
from __future__ import annotations

import datetime as dt
import re

from session_calendar import with_replaced

TERMS = {
    "HBM": "疊在 AI 晶片旁的高速記憶體", "DRAM": "電腦與伺服器的主記憶體", "NAND": "存檔用的快閃記憶體",
    "SCFI": "上海出口貨櫃運價指數", "TEU": "20 呎貨櫃", "FEU": "40 呎貨櫃", "ASIC": "替單一客戶設計的晶片",
    "PON": "用光纖與分光器的網路", "EUV": "最先進晶片必備的曝光設備", "KYC": "查核客戶身分", "EDA": "晶片設計軟體",
    "M1B": "活期存款加現金", "CCL": "電路板用的銅箔基板", "MFN": "最惠國待遇", "ADAS": "輔助駕駛",
    "次順位金融債": "銀行倒閉時較晚還的債", "次順位債": "公司倒閉時較晚還的債", "淨息差": "銀行放款與存款的利率差",
    "資本適足率": "銀行自有資本占風險資產的比率", "裂解利差": "石化產品與原料的價差", "稼動率": "產能利用率",
    "投片": "客戶下單生產晶圓",
}
MOST, BUDGET, QUIET_DAYS = 5, 60, 7
_WORD = re.compile("|".join(rf"(?<![A-Za-z0-9]){t}(?![A-Za-z0-9])" if t.isascii() else t for t in sorted(TERMS, key=len, reverse=True)))
#: 前後文已經說了:「客製化 ASIC」「SCFI 運價指數」「878 萬 TEU(20 呎標準櫃)」
_TOLD_BEFORE = re.compile(r"(?:客製化|特殊應用|運價指數|貨櫃|曝光機|高頻寬記憶體|記憶體|設計軟體)\s*$")
_TOLD_AFTER = re.compile(r"\s*(?:[（(]|運價|貨櫃|曝光|高頻寬|記憶體|晶片設計軟體|[，,]?\s*(?:也就是|就是|指的是|是一種))")
_ADDED = re.compile("|".join(rf"(?<={re.escape(t)})（{re.escape(said)}）" for t, said in TERMS.items()))
_TITLE = re.compile(r"^\s*#|^\s*>|^.{0,8}重點\s*[一二三1-3]?\s*\**\s*[｜|]|^\s*\|")
_SAME = {"次順位金融債": "次順位債", "次順位債": "次順位金融債"}
_BOLD = re.compile(r"\*\*[^*\n]+\*\*|[「『][^」』\n]+[」』]|\[[^\]\n]*\](?:\([^)\n]*\))?|[（(][^（）()\n]*[）)]")


def recent(history: list | None, today: str) -> set:
    """最近一週的信補過的名詞。"""
    try:
        since = (dt.date.fromisoformat(today) - dt.timedelta(days=QUIET_DAYS)).isoformat()
    except (TypeError, ValueError):
        return set()
    return {t for r in with_replaced(history) if since <= str(r.get("date") or "") < today
            for t in r.get("terms") or [] if isinstance(t, str)}


def explain(text: str, known: set | None = None) -> tuple[str, list]:
    """回 (補好的文字, 補了哪些)。"""
    done, left, seen, out = [], BUDGET, set(known or ()), []
    whole = str(text or "")
    for line in whole.split("\n"):
        if _TITLE.search(line) or len(done) >= MOST:
            out.append(line)
            continue
        shut = [m.span() for m in _BOLD.finditer(line)]
        cuts: list = []
        for m in _WORD.finditer(line):
            term, said = m[0], TERMS[m[0]]
            if term in seen or len(done) >= MOST:
                continue
            if (any(a <= m.start() < b for a, b in shut) or line[m.end():m.end() + 1] in tuple("量額順")
                    or cuts and "。" not in line[cuts[-1][0]:m.start()]):
                if line[:m.start()].endswith(("（", "(")) and re.search(r"[\u4e00-\u9fff][（(]$", line[:m.start()]):
                    seen.add(term)       # 「上海出口集裝箱運價指數（SCFI，…）」前面就是中文全名,後面不必再解釋
                continue                 # 標題、引號、括號裡,「投片量」中間,或同一句已經補過:等下一次出現
            seen |= {term, _SAME.get(term, term)}
            if _TOLD_BEFORE.search(line[:m.start()]) or re.search(re.escape(term) + _TOLD_AFTER.pattern, whole) or len(said) + 2 > left:
                continue                 # 信裡任何一處已經解釋過,就不重複
            cuts.append((m.end(), said))
            done.append(term)
            left -= len(said) + 2
        for at, said in reversed(cuts):
            line = f"{line[:at]}（{said}）{line[at:].lstrip(' ')}"
        out.append(line)
    return "\n".join(out), done


def strip(text: str) -> str:
    """拿掉程式補的那幾句,回到模型原本寫的字。"""
    return _ADDED.sub("", text)


def apply(text: str, quotes: dict) -> str:
    """寄出前的一步;補了哪些記在 `quotes`,跟著當天的紀錄存下來。失敗就用原文。"""
    try:
        out, done = explain(text, recent(quotes.get("HISTORY"), str(quotes.get("REPORT_DAY") or "")))
        quotes["TERMS_TOLD"] = done
        return out
    except Exception as exc:  # noqa: BLE001 - 少補幾個白話不可讓晨報斷
        print(f"::warning::plain_terms_failed:{type(exc).__name__}", flush=True)
        return text
