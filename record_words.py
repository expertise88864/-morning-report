"""「一年新高／新低」要和行情表一致(2026-12-27)。

12 月的信有 12 句寫美元指數或 VIX「創一年新高」,7 句不是:12/16 收 106.62 之後,106.44、106.29、
106.33 仍被寫成新高。行情表本來就有近一年的最高與最低收盤,這裡拿來核對;不符就改寫成與高點的距離。
只處理名稱緊鄰、中間沒有別的主詞的句子;條件句、說別天或盤中的句子、新聞連結文字,
以及「一年新高 106.62」這種本來就在列高點數字的,都不動。純文字處理。
"""
from __future__ import annotations

import re

import figure_guard

_NAMES = {"VIX": r"VIX(?!\s*9D|/)", "DXY": r"美元指數", "10Y": r"10\s*年期?(?:美國)?(?:美債|公債)?(?:殖利率|利率)", "SOX": r"費半|費城半導體指數",
          "N225": r"日經\s*(?:225)?(?:指數)?", "KOSPI": r"KOSPI", "GOLD": r"黃金(?:價格)?|金價", "SSE": r"上證(?:綜合)?指數"}
#: 名稱與「一年新高」之間只能是數字、標點與這些字,否則主詞可能已經換了。
_BETWEEN = (r"(?:[\s\d.,%％()（）、，*]|收盤|收在|收|報|升至|降至|跌至|衝到|來到|達|為|並|且|已|進入|警戒|恐慌|上緣|區|昨日|今日|昨夜|上週五|週[一二三四五]"
            r"|美元|點|行情表?|在)")
_CLAIM = re.compile("(?P<head>(?:" + "|".join(f"(?P<k{key}>{pattern})" for key, pattern in _NAMES.items()) + r")" + _BETWEEN + r"{0,24}?)"
                    r"(?P<phrase>(?:創下?|同創|站上|觸及|刷新|處於?|位於|的)?\s*(?:近)?一年(?:來|以來)?(?:的)?(?P<way>新高|最高(?:檔|點|水位)?|新低|最低(?:檔|點|水位)?)(?:區間|區域|區|附近)?)(?![\s:：為是在]*\d)")
#: 前面有這些字,多半不是在說最新的收盤(「昨日」是:行情表最新的收盤就是昨天的)。
_ANOTHER = re.compile(r"曾|一度|盤中|上次|前次|前天|前一|上週|上月|先前|當時|原本|\d+/\d+|月\s*\d+\s*日")
#: 收盤離高點不到這個比例,算是還在高點。
_AT, _NEAR = 0.0002, 0.03


def correct(text: str, macro: dict | None) -> tuple[str, list]:
    """回傳 (改正後文字, 改了哪些原文)。缺一年高低點的指標不動。"""
    log: list = []

    def fix(m: re.Match) -> str:
        before = text[max(text.rfind(ch, 0, m.start()) for ch in "。；;\n") + 1:m.start("phrase")]
        if figure_guard._IF.search(before) or figure_guard._in_link(text, m.start()):
            return m[0]
        row = (macro or {}).get(next(k for k in _NAMES if m[f"k{k}"])) or {}
        high = "高" in m["way"]
        close, edge = row.get("close"), row.get("year_high" if high else "year_low")
        said = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*\.\d+", m["head"])]
        if _ANOTHER.search(before) and not any(close and abs(n / close - 1) < 0.0005 for n in said):
            return m[0]         # 寫的就是最新收盤時,「上週五」也是在說它(週一的信)
        if not close or not edge or abs(close / edge - 1) <= _AT or (close > edge) == high:
            return m[0]
        log.append(m[0])
        side = ("接近" if abs(close / edge - 1) <= _NEAR else "低於" if high else "高於") + ("一年高點" if high else "一年低點")
        head = re.sub(r"[在於的]\s*$", "", m["head"])         # 「5.20% 在一年的最高區」→「5.20% 接近一年高點 5.31%」(2027-01-01 實信改成「在接近…5.31區」)
        return f"{head}{side} {edge:,.2f}{'%' if m['k10Y'] else ''}"
    return _CLAIM.sub(fix, text), log
