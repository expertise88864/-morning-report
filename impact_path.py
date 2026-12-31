"""影響路徑:這件大事會先動到誰,再傳到台股哪裡(2026-12-31 使用者選定,先看樣張)。

固定對照表由程式產生,不問模型;對不到就不寫。每一條都是公開的產業與指數關係,和任何人的持股無關。
只說「會先動到誰」,不說漲跌方向,也不進計分。
"""
from __future__ import annotations

import html as htmllib
import re

from brief_theme import NAVY, SUB

#: 由具體到籠統;同一個標題對到兩條時,用先出現的那個詞。
_PATHS = (
    (r"聯準會|Fed|升息|降息|利率|殖利率|CPI|PCE|非農|通膨", ("利率", "美國科技股、費半", "台積電", "加權、0050")),
    (r"稀土", ("稀土供應", "馬達與晶片設備的材料", "電子、車用零件")),
    (r"晶片管制|出口管制|晶片法案|晶片出口|實體清單", ("晶片管制", "輝達、超微的對中出貨", "台積電與封測、設備", "加權、0050")),
    (r"關稅|232|301", ("關稅", "出口與接單成本", "電子、機械、紡織", "加權")),
    (r"台海|軍演|共軍|兩岸", ("台海風險", "外資進出、新台幣", "權值股", "加權、0050")),
    (r"記憶體|DRAM|HBM|NAND|美光|海力士|長鑫", ("記憶體報價", "美光、海力士", "南亞科、華邦電、模組廠")),
    (r"原油|油價|荷姆茲|OPEC", ("油價", "塑化、航空與海運成本", "物價", "利率")),
    (r"新台幣|台幣|匯率", ("新台幣", "出口商毛利、外資進出", "權值股", "加權")),
    (r"輝達|NVIDIA|GPU|AI 晶片|AI 伺服器", ("輝達", "台積電、伺服器組裝與散熱", "加權、0050")),
    (r"台積電|TSMC|2330", ("台積電", "設備與封測協力廠", "加權、0050")),
    (r"資本支出|雲端|資料中心", ("雲端大廠的資本支出", "輝達、博通", "台積電、伺服器與電源", "加權")),
    (r"Alphabet|Google|Gemini|微軟|亞馬遜|Meta|蘋果|特斯拉", ("美國大型科技股", "那斯達克 100", "00662")),
)


def of(title: str) -> tuple[str, ...]:
    """只比標題:內文常順帶提到別家公司(12/29「AI 債務保險」會被標成輝達)。"""
    return min(((m.start(), path) for pattern, path in _PATHS if (m := re.search(pattern, title))),
               default=(0, ()), key=lambda hit: hit[0])[1]


def render(path: tuple[str, ...]) -> str:
    if not path:
        return ""
    steps = f' <span style="color:{SUB};">→</span> '.join(htmllib.escape(step) for step in path)
    return f'<div style="font-size:15px;line-height:1.6;color:{INK_SOFT};margin:0 0 14px;"><b style="color:{NAVY};">影響路徑</b>　{steps}</div>'


INK_SOFT = "#34435a"
