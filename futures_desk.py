"""外資台指期淨空的說法:方向由程式寫,投信的反向部位一起列(2026-12-28 第三輪研究)。

12/16 把淨空「增加 1,497 口」寫成減少、12/23 把「減少 2,322 口」寫成擴至:原本只給模型淨額,
前一天的口數沒給,它只能猜。淨空水位也不是看空的證據:2026 年外資與投信的水位相關 -0.98,
12/24 外資淨空 99,484 口、投信淨多 98,617 口,合計只差 867 口。只改寫法,不進計分。
"""
from __future__ import annotations

import re

RULE = ("※ 外資台指期淨空的增減方向照抄上面那句,不可自己比較。提到外資淨空就要同時寫投信的部位與兩者合計;"
        "絕對淨額逾 2 萬口僅標記規模，不能單憑此預測開盤;不可把淨空口數當成看空的證據,也不可用「收斂到幾萬口」當看錯條件或觀察門檻。缺資料就說不確定。")
_FLAT = 300        # 增減不到這麼多口,升降用詞不更正
_OPPOSITE = {"再擴大": "縮小", "擴大": "縮小", "擴至": "減至", "擴增": "減少", "增加": "減少", "增至": "減至", "升至": "減至",
             "收斂": "擴大", "減少": "增加", "縮小": "擴大", "縮至": "增至", "降至": "增至", "減至": "增至", "回補": "增加"}
_FEWER = ("縮小", "減至", "減少")
_MOVE = re.compile(rf"(?P<w>{'|'.join(_OPPOSITE)})(?P<to>到|至|為)?[^\d。；，\n]{{0,3}}[−-]?(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<m>萬)?\s*口")
_IF = re.compile(r"若|如果|除非|一旦|以內|以下|以上|門檻|目標|才")


def _digits(text) -> str:
    return re.sub(r"\D", "", str(text or ""))


def previous(oi: dict, history: list | None):
    """前一個交易日的外資淨部位。資料日和今天相同的紀錄要跳過:連假後的早上,昨天那筆就是同一天的資料。

    資料日沒存到時看產報日:早上六點產的報,日期比資料日晚,就不會是更早的交易日。
    """
    today = _digits(oi.get("date"))

    def same(row: dict) -> bool:
        run = _digits(row.get("date"))
        return bool(today) and (today in (_digits(row.get("taifex_chip_source_date")), _digits(row.get("txo_pcr_source_date")))
                                or len(run) == len(today) == 8 and run > today)
    return next((h["taifex_foreign_oi"] for h in reversed(history or [])
                 if isinstance(h, dict) and h.get("taifex_foreign_oi") is not None and not same(h)), None)


def _side(lots: float) -> str:
    return f"淨{'多' if lots > 0 else '空'} {abs(lots):,.0f} 口"


def line(oi: dict | None) -> str:
    """「外資台指期淨空 99,484 口(12/24),比前一個交易日增加 881 口;投信淨多 98,617 口,兩者合計淨空 867 口。」"""
    oi = oi or {}
    now, before, fund = (oi.get(k) for k in ("foreign_oi_net", "foreign_oi_prev", "invest_oi_net"))
    if now is None:
        return ""
    day = _digits(oi.get("date"))
    text = f"外資台指期{_side(now)}" + (f"（{int(day[4:6])}/{int(day[6:])}）" if len(day) == 8 else "")
    if before is not None:
        grown = abs(now) - abs(before)
        text += (f"，前一個交易日是{_side(before)}" if now * before < 0 else
                 f"，比前一個交易日{'增加' if grown > 0 else '減少'} {abs(grown):,.0f} 口" if grown else "，和前一個交易日相同")
    if fund is not None:
        text += f"；投信{_side(fund)}，兩者合計{_side(now + fund)}"
    return text + "。"


def prompt_block(oi: dict | None) -> str:
    if not line(oi):
        return "（TAIFEX 資料抓取失敗或未更新）"
    dealer = oi.get("dealer_oi_net")
    return "  " + line(oi) + (f"\n  自營商{_side(dealer)}" if dealer is not None else "")


def correct(text: str, oi: dict | None) -> tuple[str, list]:
    """口數是最新水準(或這次的增減)、升降卻寫反時改正;數字不動。

    同一句還有對不上的第三個口數時(12/16 把兩個交易日前的數字當成昨日),只換動詞會自相矛盾,整句換成程式那一句。
    """
    now, before = ((oi or {}).get(k) for k in ("foreign_oi_net", "foreign_oi_prev"))
    if now is None or before is None or now >= 0 or before >= 0 or abs(now - before) < _FLAT:
        return text, []
    import figure_guard
    fund, dealer = oi.get("invest_oi_net"), oi.get("dealer_oi_net")
    known = [abs(now), abs(before), abs(now - before)]
    known += [abs(x) for x in (fund, dealer, now + fund if fund is not None else None) if x is not None]     # 同句依規定要寫的投信與合計
    now, before = abs(now), abs(before)
    edits: dict[tuple[int, int], tuple[str, str]] = {}      # (起, 迄) → (換成什麼, 原文);同一句只會整句換或只換動詞,不會重疊
    links = [m.span() for m in figure_guard._LINK.finditer(text)]
    for m in _MOVE.finditer(text):
        left = max(text.rfind(ch, 0, m.start()) for ch in "。\n｜|") + 1
        right = min([i for i in (text.find(ch, m.end()) for ch in "。\n｜|") if i >= 0], default=len(text))
        sentence = text[left:right]
        if _IF.search(sentence) or not re.search(r"淨空|空單", text[max(left, m.start() - 60):m.start()]) or figure_guard._in_link(text, m.start()):
            continue
        value = float(m["n"].replace(",", "")) * (1e4 if m["m"] else 1)
        level = abs(value - now) <= (500 if m["m"] else 1)
        change = not m["to"] and abs(value - abs(now - before)) <= 1
        if not (level or change) or (_OPPOSITE[m["w"]] in _FEWER) == (now > before):
            continue
        others = [float(x.replace(",", "")) for x in re.findall(r"(\d[\d,]*)\s*口", sentence)]
        if not any(x > 1000 and min(abs(x - k) for k in known) > 1 for x in others):
            edits[m.span("w")] = _OPPOSITE[m["w"]], m[0]
        elif not any(a < edge < b for a, b in links for edge in (left, right)):      # 句界落在連結裡就不動,免得切壞連結
            head = re.match(r"\s*(?:[-*•]\s+)?", sentence)[0]
            edits[left, right] = head + line(oi).rstrip("。"), m[0]
    for (left, right), (said, _) in sorted(edits.items(), reverse=True):
        text = text[:left] + said + text[right:]
    return text, [was for _, (_, was) in sorted(edits.items())]
