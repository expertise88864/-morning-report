# -*- coding: utf-8 -*-
"""資料量仍超標時的第二層壓縮。**第二層壓縮:不可裁區塊本身就超標時怎麼辦**(第二十四輪 P1-2)。

## 為什麼需要第二層

2026-08-06 生產:2,263,832 字元,背景裁完仍 910,312 > 600,000 上限。

`payload_budget.trim()` 把九個背景區塊(HISTORY 776K、STRUCTURED_NEWS_EVENTS
504K…)整整 135 萬字元全裁掉,仍然超出 51.7%。原因是**剩下的都在它的
不可裁清單裡**:`news`、`tw_universe`、`signal_tensions`、行情核心。

於是硬閘門每天都正確地擋下請求,而特化路徑**沒有任何一天可能成功** ——
gate 安全地失敗,卻沒有路徑能通過。

## 量出來的組成(不是猜的)

`payload_budget.block_sizes()` 在此之前**從來沒有被呼叫過** —— 模組
docstring 寫著「先量再裁」,而量測函式是死程式碼,所以沒有人知道那 910K
是什麼。以 `state/model_history.json` 的同構快照實測:

    tw_universe   100 檔 × 4,179 字元  ≈ 418K   ← 最大
      其中 price_forecast 每檔 2,486  ≈ 250K   ← 佔單檔 59%
    news          220 則 + 全文        ≈ 280K
    其餘(行情核心/張力)               ≈ 210K

`price_forecast` 裝的是**我們自己模型的內部管線**:`model_version`、
`training_rows`、`model_method`、`quality{}`…重複一百次送進分析模型。
那不是證據,是機器的自言自語。

## 三個分層(只在仍超標時逐級啟動,每一級都量、都記)

1. **`price_forecast` 去管線**:留下標頭數字(預期價、預期報酬、區間),
   丟掉版本/訓練列數/方法字串。零證據損失。
2. **非分析標的降為骨架**:只有真正被分析的標的留完整欄位,其餘留
   代號/名稱/產業/收盤/漲跌。**列一定留著** —— `analysis_validate` 用
   `tw_universe` 的代號當「這個代號今天真的存在」的白名單,刪列會讓
   合法的個股分析被判成捏造代號。
3. **低重要性新聞的摘要縮短**:只縮**內容**,不刪則數 ——
   刪則會讓 `news_clusters` / `top_events` / event graph 的成員 ID 指空。

## 沒有靜默的截斷

每一級做了什麼、省下多少,全部進報告與 manifest。這個 repo 反覆栽的形狀是
「每一塊都有人負責,總和沒有人負責」;而它的近親是**壓縮完沒有人說壓了什麼**。
"""
from __future__ import annotations

import json
import re
from typing import Optional


#: 非分析標的保留的骨架欄位。**代號一定在裡面**(白名單完整性)。
_SKELETON = ("code", "name", "industry", "close", "day_pct", "pct_5d",
             "market_cap", "ranking_score")

#: 保留完整欄位的標的數。二十檔涵蓋觀察名單與核心持股,
#: 其餘標的在信裡本來就只是背景分佈。
FULL_DETAIL_ROWS = 20

#: 低重要性新聞的摘要上限(完整版是 600)。
COMPACT_SUMMARY_CHARS = 200


def _size(node) -> int:
    try:
        return len(json.dumps(node, ensure_ascii=False, default=str))
    except (TypeError, ValueError):    # pragma: no cover - default=str 已保護
        return len(str(node))


def _thin_forecast(fc):
    """`price_forecast` 去掉模型內部管線,留標頭數字。"""
    if not isinstance(fc, dict):
        return fc
    metadata = {"model_version", "training_rows", "model_method", "quality"}
    out = {k: v for k, v in fc.items()
           if k not in metadata and not isinstance(v, (dict, list))}
    for k, v in fc.items():
        if k not in metadata and isinstance(v, dict):
            out[k] = {kk: vv for kk, vv in v.items() if kk not in metadata}
    return out


def _analyzed_codes(packet: dict) -> set:
    """**真的會被分析的標的**:觀察名單前段 + 持股 + 新聞提到的代號。"""
    rows = [r for r in (packet.get("tw_universe") or []) if isinstance(r, dict)]
    ranked = sorted(rows, key=lambda r: -(_num(r.get("ranking_score"))),
                    )[:FULL_DETAIL_ROWS]
    keep = {str(r.get("code") or "") for r in ranked}
    # 新聞實體/標題提到的代號要留完整欄位 —— 那正是模型會逐檔談的
    for n in (packet.get("news") or []):
        if not isinstance(n, dict):
            continue
        blob = " ".join(str(n.get(k) or "") for k in ("title", "summary", "fulltext")) + " " + " ".join(
            str(e) for e in (n.get("entities") or [])) + " " + " ".join(
            str(h.get("title") or "") for h in (n.get("finance_headlines") or [])
            if isinstance(h, dict))
        for r in rows:
            c = str(r.get("code") or "")
            name = str(r.get("name") or "").strip()
            # News commonly names companies without tickers. Numeric substring
            # matching would also mistake an order amount for a stock code.
            code_mentioned = bool(c and re.search(
                rf"(?<![A-Za-z0-9]){re.escape(c)}(?![A-Za-z0-9])", blob))
            if code_mentioned or (len(name) >= 2 and name in blob):
                keep.add(c)
    return keep - {""}


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("-inf")


def compact(packet: Optional[dict], *, limit: int, plumbing_only: bool = False,
            always_plumbing: bool = False,
            soft_skeleton_limit: Optional[int] = None) -> tuple:
    """`(壓縮後的 packet, 報告)`。**不改變輸入**;只在超標時逐級啟動。

    回報 `{applied: [...], chars_before, chars_after, over_budget}` ——
    `applied` 是空的就表示沒超標、什麼都沒做。
    """
    pk = dict(packet or {})
    before = _size(pk)
    report = {"chars_before": before, "limit": limit, "applied": [],
              "chars_after": before, "over_budget": False}
    if (before <= limit and not always_plumbing
            and (soft_skeleton_limit is None or before <= soft_skeleton_limit)):
        return pk, report

    # ── 第一級:price_forecast 去管線(零證據損失)──
    rows = [r for r in (pk.get("tw_universe") or []) if isinstance(r, dict)]
    if rows and any("price_forecast" in r for r in rows):
        thinned = [dict(r, price_forecast=_thin_forecast(r["price_forecast"]))
                   if "price_forecast" in r else r for r in rows]
        saved = _size(rows) - _size(thinned)
        if saved > 0:
            pk["tw_universe"] = thinned
            rows = thinned
            report["applied"].append(
                {"tier": "universe.price_forecast_plumbing", "chars_saved": saved,
                 "detail": f"{len(thinned)} 檔去除預測管線欄位、保留數字與錯誤"})

    # ── 第二級:非分析標的降為骨架(**列全部保留**,代號白名單不受影響)──
    # Near-limit soft tier removes only non-analysis details, not stocks/news.
    soft_exceeded = (soft_skeleton_limit is not None
                     and _size(pk) > soft_skeleton_limit)
    if not plumbing_only and (_size(pk) > limit or soft_exceeded) and rows:
        keep_full = _analyzed_codes(pk)
        skeletal = [r if str(r.get("code") or "") in keep_full
                    else {k: r[k] for k in _SKELETON if k in r}
                    for r in rows]
        saved = _size(rows) - _size(skeletal)
        if saved > 0:
            pk["tw_universe"] = skeletal
            report["applied"].append(
                {"tier": "universe.non_analyzed_to_skeleton",
                 "chars_saved": saved,
                 "detail": f"{len(rows) - len(keep_full)} 檔降為骨架、"
                           f"{len(keep_full)} 檔保留完整(代號全數保留)"})

    # ── 第三級:低重要性新聞的摘要縮短(**不刪則數**,ID 不會指空)──
    if not plumbing_only and _size(pk) > limit:
        news = [n for n in (pk.get("news") or []) if isinstance(n, dict)]
        info = pk.get("news_clusters") or {}
        need = set(info.get("required_cluster_ids") or ())
        # Every undismissed macro release is required in all scenario branches;
        # its evidence must survive even when it is outside the top-event list.
        graph = pk.get("event_graph") or {}
        need.update(graph.get("macro_release_cluster_ids") or ())
        keep_ids: set = set()
        for c in (info.get("clusters") or []):
            if str(c.get("cluster_id") or "") in need:
                keep_ids.update(str(m) for m in (c.get("member_source_ids") or ()))
        # **`top_events` 是 `event_score.rank()` 的回傳 dict**,不是 list ——
        # 它給的是 `top_cluster_ids`,成員要回 `news_clusters` 查。
        top = pk.get("top_events")
        top_ids = set(str(i) for i in ((top or {}).get("top_cluster_ids") or ())
                      ) if isinstance(top, dict) else set()
        for c in (info.get("clusters") or []):
            if str(c.get("cluster_id") or "") in top_ids:
                keep_ids.update(str(m) for m in (c.get("member_source_ids") or ()))
        shortened = []
        for n in news:
            sid = str(n.get("source_item_id") or "")
            s = str(n.get("summary") or "")
            if sid in keep_ids or len(s) <= COMPACT_SUMMARY_CHARS:
                shortened.append(n)
                continue
            shortened.append(dict(n, summary=s[:COMPACT_SUMMARY_CHARS],
                                  summary_truncated=True))
        saved = _size(news) - _size(shortened)
        if saved > 0:
            pk["news"] = shortened
            report["applied"].append(
                {"tier": "news.low_materiality_summary", "chars_saved": saved,
                 "detail": f"{len(news) - len(keep_ids & {str(n.get('source_item_id')) for n in news})}"
                           f" 則非必分析新聞的摘要縮到 {COMPACT_SUMMARY_CHARS} 字元"})

    if report["applied"] and before > limit:
        # **壓過的東西要說出來** —— 與 trim 的缺口揭露同一個理由。
        pk["required_disclosures"] = dict(
            pk.get("required_disclosures") or {},
            **{"gap:payload_compacted":
               "今日輸入過大,已壓縮:"
               + "、".join(a["tier"] for a in report["applied"])
               + "(標的代號與新聞則數皆完整保留)"})
    report["chars_after"] = _size(pk)
    report["over_budget"] = report["chars_after"] > limit
    return pk, report
