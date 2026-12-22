# -*- coding: utf-8 -*-
"""規範哪些段落可以引用哪些訊號矛盾。**張力算出來之後,誰能引用它的什麼**(第十八輪拆出)。

`signal_tensions` 負責**偵測**(讀行情、算門檻、產出觀測);這個模組
負責**查詢**(可引用的 ID、兩側各對應哪些證據、哪幾筆非處理不可)。

拆開的理由是第十八輪 P1-4 那個缺陷的形狀:偵測端隨手掛了一個
`market:MACRO.10Y.change_bps`,而查詢端把它原封不動交給
`evidence_ids()` 當成合法引用 —— packet 裡根本沒有那個欄位。
**產出者與查詢者是兩種責任**,而中間需要一個可以被單獨盯住的介面
(`market_refs_claimed()` 就是為了讓 packet 端核對得了而存在的)。
"""
from __future__ import annotations

from typing import Optional


def evidence_refs(detected: Optional[dict]) -> set:
    """張力自己提供的可引用 ID(`tension:*`、`market:*`、`derived:*`)。

    衍生值的**來源欄位**也一併回傳 —— 模型要能引用
    `market:MACRO.10Y.close` 來說明那 12 bps 是怎麼來的。
    """
    out: set = set()
    for it in ((detected or {}).get("items") or []):
        if not isinstance(it, dict):
            continue
        out.add(f"tension:{it.get('tension_id')}")
        out.update(str(r) for r in (it.get("evidence_refs") or []))
        for side in (it.get("left"), it.get("right")):
            if isinstance(side, dict):
                out.update(str(r) for r in (side.get("derived_from") or []))
    return out


def market_refs_claimed(detected: Optional[dict]) -> set:
    """張力宣稱的 **`market:` 路徑**(供 packet 端核對是否真的存在)。

    這是第十八輪 P1-4 的**通用防線**:張力模組給什麼 ref、
    `evidence_ids()` 就收什麼,於是一個打錯或臆造的 market 路徑
    會靜靜變成合法引用。核對的責任在 packet 端(它才知道樹長什麼樣)。
    """
    out: set = set()
    for it in ((detected or {}).get("items") or []):
        if not isinstance(it, dict):
            continue
        cand = list(it.get("evidence_refs") or [])
        for side in (it.get("left"), it.get("right")):
            if isinstance(side, dict):
                cand += list(side.get("derived_from") or [])
        out.update(str(r) for r in cand if str(r).startswith("market:"))
    return out


def sides_evidence(detected: Optional[dict]) -> dict:
    """`{"tension:<id>": (左側可引用的 refs, 右側可引用的 refs)}`。

    第十八輪 P1-5:調和一筆張力卻只引用一則不相干的新聞,形式合法而
    語意空白 —— 驗證器要能問「你引用的東西**跟這筆張力有關嗎**」,
    就需要知道兩側各自對應哪些 ref。
    """
    out = {}
    for it in ((detected or {}).get("items") or []):
        if not isinstance(it, dict):
            continue

        def _refs(side):
            side = side if isinstance(side, dict) else {}
            got = {str(side.get("evidence_ref") or "")}
            got |= {str(r) for r in (side.get("derived_from") or [])}
            return {r for r in got if r}
        out[f"tension:{it.get('tension_id')}"] = (_refs(it.get("left")),
                                                  _refs(it.get("right")))
    return out


def known_tension_ids(detected: Optional[dict]) -> set:
    """今天**偵測到的所有**張力 ref(含 stale / 不可用的那些)。

    `required_*` 問的是「非處理不可的有哪幾筆」,這一個問的是
    「這個 ID 到底存不存在」—— 正規化只在**指的是真的有的東西**時才敢改寫。
    """
    return {f"tension:{it['tension_id']}"
            for it in ((detected or {}).get("items") or [])
            if isinstance(it, dict) and it.get("tension_id")}


def canonicalize_tension_ids(obj, detected: Optional[dict]) -> list:
    """把**少了 `tension:` 前綴**的張力 ID 就地補上,回傳改寫紀錄。

    2026-08-11 CI #495 的駁回:模型寫 `t_sector_divergence:半導體業`,
    而驗證器要的是 `tension:t_sector_divergence:半導體業` —— 兩筆張力
    各產生一對鏡像錯誤(「沒有對應的條目」+「宣稱處理了今天沒有的張力」),
    整份特化分析作廢。

    **這個坑是我們自己挖的**:packet 那一格的欄位名就叫 `tension_id`、
    值是不帶前綴的 `t_sector_divergence:半導體業`,而輸出 schema 的欄位
    也叫 `tension_id`、要的卻是帶前綴的形式。同名不同值,照抄就是錯的。
    schema 的說明已經改成明講(那是「不要犯」),這裡是「犯了也認得出來」
    —— 與 `evidence_registry.resolve_near_miss` 同一個模式。

    只在 `tension:<原字串>` 真的是今天偵測到的張力時才改寫:
    不存在的仍然不存在,不會有任何 ID 被憑空認可。
    """
    known = known_tension_ids(detected)
    cms = ((obj or {}).get("cross_market_synthesis")
           if isinstance(obj, dict) else None)
    if not isinstance(cms, dict) or not known:
        return []
    out = []
    for field, key in (("tension_resolutions", "tension_id"),
                       ("alignment_readings", "alignment_id")):
        for row in (cms.get(field) or []):
            if not isinstance(row, dict):
                continue
            raw = str(row.get(key) or "")
            if not raw or raw in known:
                continue
            fixed = f"tension:{raw}"
            if fixed in known:
                row[key] = fixed
                out.append((raw, fixed))
    return out


def canonicalize_gap_ids(obj, packet) -> list:
    """把自發現缺口的 `gap:<標籤>` 就地改寫成 `gap:other:<標籤>`。

    2026-08-12 CI #506:模型揭露了三個**真的**自發現缺口(當天籌碼
    確實缺、新聞抓取確實失敗),命名卻寫 `gap:model_calibration` /
    `gap:news_coverage` / `gap:taifex_top10_net` 而不是規定的
    `gap:other:<標籤>` —— 修補輪連同全量問題清單也沒收斂,整份作廢。
    意圖零歧義(前綴都是 `gap:`、又不是本報宣告的任何缺口),
    與張力前綴(`canonicalize_tension_ids`)同一形狀、同一個解法。

    **必要缺口的 ID 一個都不動**:改寫只作用在「不在 need 集合」的
    那些 —— 動到 need 裡的 ID 會讓「沒有揭露它」誤報,守衛照舊。
    改寫不驗真偽:`gap:other:<標籤>` 本來就是模型自由填的,
    這裡只是把名字搬進契約規定的命名空間。
    """
    rows = [r for r in ((obj or {}).get("data_gaps") or [])
            if isinstance(r, dict)]
    if not rows:
        return []
    rd = (packet or {}).get("required_disclosures")
    need = (set(rd) if isinstance(rd, dict)
            else set(required_gap_ids((packet or {}).get("signal_tensions"))))
    out = []
    for r in rows:
        gid = str(r.get("gap_id") or "")
        if (not gid.startswith("gap:") or gid in need
                or gid == "gap:other" or gid.startswith("gap:other:")):
            continue
        fixed = "gap:other:" + gid[len("gap:"):]
        r["gap_id"] = fixed
        out.append((gid, fixed))
    return out


def required_tension_ids(detected: Optional[dict]) -> set:
    """**必須被橫向綜合正面處理**的張力(stale 的不強制)。"""
    return {f"tension:{it['tension_id']}"
            for it in ((detected or {}).get("items") or [])
            if isinstance(it, dict) and it.get("kind") == "tension"
            and it.get("usable_for_inference")}


def required_alignment_ids(detected: Optional[dict]) -> set:
    """**同向訊號也要逐筆解讀**(第十八輪 P1-7)。

    先前只有 `kind == "tension"` 被要求正面處理,於是橫向分析是不對稱的:
    相反訊號結構化、可逐筆檢查;同向訊號放在自由文字裡,
    「哪些同向訊號共同構成主導因子」與「有沒有把同一個底層驅動重複計權」
    都驗不了 —— 而重複計權正是立場分虛高的來源。
    """
    return {f"tension:{it['tension_id']}"
            for it in ((detected or {}).get("items") or [])
            if isinstance(it, dict) and it.get("kind") == "alignment"
            and it.get("usable_for_inference")}


def required_gap_ids(detected: Optional[dict]) -> dict:
    """`{gap_id: 為什麼今天這一項沒有答案}` —— **逐項,不是一個總數**。

    第十八輪 P1-8:先前驗證器只問「data_gaps 是不是空的」。於是今天
    利率×科技、開盤預測×廣度、產業分歧三項全部跑不成,而模型寫一句
    「缺某公司的資本支出金額」就通過了 —— 收件人會以為那三項查過了。
    """
    d = detected if isinstance(detected, dict) else {}
    out = {name: "今天缺少這項檢查需要的行情欄位,沒有跑成"
           for name in (d.get("unavailable") or [])}
    for it in (d.get("items") or []):
        if isinstance(it, dict) and not it.get("usable_for_inference"):
            out[str(it.get("tension_id") or "")] = (
                str(it.get("caveat") or "") or "資料不同步,不能拿來推論")
    return {f"gap:{k}": v for k, v in out.items() if k}
