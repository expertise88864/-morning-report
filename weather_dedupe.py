"""天氣卡片的重複訊息(使用者 2026-10-24:「解決今日重複訊息」)。

颱風天同時出現三種說法:氣象署警特報、本報依預報算的「風雨接近停班停課參考標準」、
人事總處的正式公告。正式公告出來之後,本報的預測只是同一件事的猜測版;而人事總處
每個縣市一行、內容一字不差,讀起來像同一句話印四次。純函式,不做網路呼叫。
"""
from __future__ import annotations

import re

OFFICIAL_PREFIX = "人事總處公告:"


def _county(name: str) -> str:
    """`彰化市`/`台中北區` → `彰化`/`台中`(與人事總處的縣市名比對用)。"""
    return str(name or "").replace("臺", "台")[:2]


def announced(suspension: list | None) -> set[str]:
    """人事總處**已作決定**的縣市(只認官方列;新聞備援的說法不算定論)。

    官方表也列「尚未宣布消息」這種待定列(PR #27 外審)—— 那裡仍要看本報的預測。
    """
    out = set()
    for row in suspension or []:
        title = str((row or {}).get("title") or "")
        county, _, status = title[len(OFFICIAL_PREFIX):].partition(" ")
        if (title.startswith(OFFICIAL_PREFIX) and "尚未" not in status
                and re.search(r"(?:停止|照常)(?:上班|上課)", status)):
            out.add(_county(county))
    return out


def without_announced(locs: list[dict] | None, suspension: list | None) -> list[dict]:
    """拿掉已有正式公告的地點 —— 那裡不再需要本報的停班停課預測。"""
    done = announced(suspension)
    return [loc for loc in (locs or []) if _county(loc.get("name")) not in done]


def merged(suspension: list | None) -> list[dict]:
    """同一種狀態的官方公告併成一行:`人事總處公告:臺中市、彰化縣 今天已達停止上班及上課標準。`"""
    order: list = []                      # 原列(非官方)或官方狀態字串,保留出現順序
    groups: dict[str, tuple[dict, list]] = {}
    for row in suspension or []:
        title = str((row or {}).get("title") or "")
        county, _, status = title[len(OFFICIAL_PREFIX):].partition(" ")
        if not title.startswith(OFFICIAL_PREFIX) or not status:
            order.append(row)
            continue
        if status not in groups:
            groups[status] = (row, [])
            order.append(status)
        groups[status][1].append(county)
    return [dict(groups[x][0], title=f"{OFFICIAL_PREFIX}{'、'.join(groups[x][1])} {x}")
            if isinstance(x, str) else x for x in order]


def refetch(quotes: dict, fetch, names: list[str]) -> None:
    """組信前補抓一次天氣(2026-12-23 實信:來源對共用 IP 限流,兩地都 429,信上沒有天氣)。

    第一次抓取在開場,組信約在十幾分鐘後;有地點缺席、或只拿到備援(資料較少)時才抓,逐個地點取較好的那一次。"""
    def main(loc):
        return not loc.get("source")       # 主來源的地點不帶 source
    have = {loc["name"]: loc for loc in quotes.get("WEATHER") or []}
    if all(name in have and main(have[name]) for name in names):
        return
    try:
        again = fetch() or []
    except Exception as exc:  # noqa: BLE001 - 晨報不可斷
        print(f"[weather] 組信前補抓失敗: {type(exc).__name__}", flush=True)
        return
    better = {loc["name"]: loc for loc in again if loc["name"] not in have or (main(loc) and not main(have[loc["name"]]))}
    print(f"[weather] 組信前補抓:換上 {'、'.join(better) or '無'}", flush=True)
    if better:
        have.update(better)
        quotes["WEATHER"] = [have[name] for name in names if name in have]
