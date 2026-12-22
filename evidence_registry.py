# -*- coding: utf-8 -*-
"""登記每個可引用的證據編號:內容、時間、能否用於推論。**證據圖:每個可引用的 ID 對應什麼、什麼時候的、能不能拿來推論。**

## 為什麼「一串合法字串」不夠(第十八輪 P1-1/P1-2)

先前的 registry 只回答一件事:**這個 ID 存不存在?** 於是引用檢查只擋得住
「編造的名字」,擋不住這幾種:

  * 引用了**昨天的**美股數字去解釋今天的台股開盤(美股休市那天);
  * 引用了一個存在但**與結論無關**的欄位;
  * 模型想談 00662 的估值、2330 的開盤預測、模型校準最近變差、
    持倉曝險集中 —— 而這些**在 registry 裡根本沒有對應的 ID**,
    它只能不引用(被擋)或拿一則新聞去頂(形式合法、語意錯誤)。

第三點是最實質的:**registry 只覆蓋了 packet 的一部分**,而沒被覆蓋的
那部分正好是最需要根據的判斷。

## 這裡刻意**不**做的事

`unit` 只從欄位名的後綴推,而且**推不出來就留空**。猜一個單位比留空更糟:
下游會拿它去格式化,而「4.32 %」與「4.32」是兩個不同的錯誤。
`quality` 同理 —— 只在 packet 真的有 `DATA_QUALITY` / `US_HOLIDAY` 這類
判準時才填,不從數值本身臆測。

**`usable_for_inference=False` 不代表丟掉。** 它仍然是合法引用 ——
談「今天美股沒開,所以外部定價的參考性下降」本身就需要引用那個欄位。
不可用的意思是:**拿它當今天的方向證據要被擋**(見 `analysis_validate`)。
"""
from __future__ import annotations

from typing import Optional
import us_market_session as _us_session

#: 欄位名後綴 → 單位。**只放看得出來的**,推不出來留空。
_UNIT_SUFFIX = (
    ("_pct", "%"), ("pct", "%"), ("_bps", "bps"), ("_lots", "lots"),
    ("_ratio", "ratio"), ("_yoy", "%"), ("_amount", "TWD"),
    ("oi_net", "lots"), ("advance_ratio", "%"), ("yield", "%"),
)

#: **美股/美元側的區塊。** 美股休市那天這些是上一個交易日的延續值,
#: 拿來解釋今天的台股開盤不同步 —— 沿用 11 維立場分的同一個判準。
#: `ALERTS` 也算美股側(外審 r1,P1):過熱/恐慌訊號主要由 VIX/SOX 等
#: 美股數值算出,休市日它是延續值 —— 不標 stale 的話,高重要性 claim
#: 只引用 `market:ALERTS` 就繞過「證據全部不同步」檢查。保守整塊標:
#: 台股側的少數警訊被連帶標成 stale 是可接受的代價(「引用它」仍然
#: 合法,被禁的只有「**只**靠它」)。
_US_BLOCKS = ("QQQ", "TSM", "SPY", "MACRO", "MACRO_VINTAGE",
              "SEC_FILINGS", "ALERTS")

#: **只有這些區塊屬於台股交易時段**(第二十輪 P1-7)。先前的規則是
#: 「非美即台」—— 於是公報、政策事件、模型監控、匯率全被掛上
#: `LAST_TRADING_SESSION.date`,而上週的公報被標成最新台股交易日,
#: 正是這套 metadata 要消滅的那種假精確。不在清單裡的區塊
#: `observed_session` 留空:**說不出來就要說「說不出來」**。
_TW_SESSION_BLOCKS = (
    "TAIFEX_OI", "TAIFEX_LARGE", "TAIFEX_PCR", "NIGHT_TXF", "TAIEX_PRED",
    "BREADTH", "MARGIN", "FOREIGN_TOP10_TOTAL", "SECTOR_HEAT",
    "MARKET_REGIME", "MA200_STATUS", "ABSORPTION", "MIDTERM",
    "EX_DIV_TODAY", "LAST_TRADING_SESSION",
)

#: 不當證據用的區塊:診斷談的是**資料本身**、ANALYSIS_RECAP 是**本報
#: 自己昨天的判斷**(拿它當今天的證據是循環引用)—— 都不是市場事實。
#: **這是唯一的一份**;`evidence_packet` 引用這裡 —— 先前兩個檔各維護
#: 一份,加 ANALYSIS_RECAP 時果然只改到一份(清單漂移,當場示範)。
#: 2026-08-12 生產:模型的 claim 引用 `market:ALERTS` 被判不存在,整份
#: 特化分析作廢。`ALERTS` 是**市場觀測**(昨日過熱/恐慌訊號,從行情算
#: 出來的),不是管線診斷 —— 它被誤放在這份清單裡,而 payload 給模型看
#: 它引用不到的東西,是 `pred_open`/`fact:`/`valuation:`/`derived:` 之後
#: 第五次同一形狀。移出後它整塊引用得到(項目沒有識別欄位,葉子自然
#: 不註冊)。**留在清單裡的各有理由**:ANALYSIS_RECAP/HISTORY 是循環引用
#: (拿自己昨天的判斷當今天的證據),DATA_QUALITY 等是管線診斷
#: (引用它只製造「看起來有根據」)—— 兩者都有測試釘著,別整類放行。
_NON_EVIDENCE = ("DATA_QUALITY", "SOURCE_HEALTH", "SOURCE_DATA_CHECKS",
                 "HEALTH_WARNINGS", "HISTORY", "ANALYSIS_RECAP")

#: 遞迴深度上限。`SECTOR_HEAT.sectors.<產業>.leaders.<代號>.pct` 正好第五層。
_MAX_DEPTH = 5

#: 清單裡用來當穩定路徑的識別欄位(索引會隨排序漂移)。
_ID_FIELDS = ("code", "id", "symbol", "name", "ticker")


def _unit(field: str) -> str:
    low = str(field or "").lower()
    for suffix, unit in _UNIT_SUFFIX:
        if low.endswith(suffix):
            return unit
    return ""


#: 字串葉節點的長度上限。**標籤是證據,散文不是。**
#: `MARKET_REGIME.label = "risk-on"`、`MA200_STATUS.status` 這種要引用得到;
#: 而公報全文、事件敘述那種幾百字的區塊,引用它說明不了任何具體事實 ——
#: 讓它合法只會讓引用檢查變成橡皮圖章(區塊本身的 ID 仍然引用得到)。
_MAX_STRING_LEAF = 60


def _scalar(v) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, str):
        return 0 < len(v) <= _MAX_STRING_LEAF
    return isinstance(v, (int, float))


def _walk(node, prefix: str, out: dict, meta: dict, depth: int) -> None:
    """把一棵樹展成 `{路徑: 值}`。**只收純量葉子** —— 引用一整個 dict
    沒有意義,而讓它合法會使引用檢查失去作用。"""
    if depth > _MAX_DEPTH:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            key = str(k)
            if _scalar(v) or isinstance(v, (dict, list)):
                _walk(v, f"{prefix}.{key}" if prefix else key, out, meta, depth + 1)
    elif isinstance(node, list):
        for item in node:
            if not isinstance(item, dict):
                continue
            ident = next((str(item[f]) for f in _ID_FIELDS
                          if item.get(f) not in (None, "")), None)
            if ident:
                _walk(item, f"{prefix}.{ident}" if prefix else ident,
                      out, meta, depth + 1)
    elif _scalar(node):
        out[prefix] = node


def _entries(tree, root: str, meta: dict) -> dict:
    """`root` 是完整的 ID 前綴(`market:QQQ` 或 `valuation:`)。

    命名空間與路徑用不同的分隔符是刻意的:`market:QQQ.change_pct` 一眼
    看得出「哪一種證據」與「樹裡的哪一格」,而全用同一個符號就分不開了。
    """
    flat: dict = {}
    _walk(tree, "", flat, meta, 0)
    join = "" if root.endswith(":") else "."
    out = {}
    for path, val in flat.items():
        # **整個區塊就是一個純量時,它沒有葉節點名字可用。**
        # 先前這裡走 `root.rstrip(":")`,於是 `calibration:` 這個命名空間
        # 生出一個叫 `calibration`(沒有冒號)的 ID —— 落在所有已宣告的
        # 命名空間之外,模型永遠猜不到,而 `calibration:xxx` 的引用
        # 一律被判為「不存在」。2026-08-08 生產:五條引用失敗、
        # 整份特化分析作廢退回舊路徑,連續多日。
        # 不發明葉名、也不剝掉命名空間 —— 這一格就是不可引用,
        # 而 `unrealizable_namespaces` 會把它講出來。
        if not path and root.endswith(":"):
            continue
        # **root scalar 的路徑是空字串。** 先前被 `if path` 濾掉,於是
        # `market:USDTWD_prev`(整個 block 就是一個數字)在 registry 裡
        # 只剩下一個 `value=None` 的殼 —— ID 存在、值不見了。
        # 引用它的模型會通過檢查,而檢查器根本不知道那個數字是多少。
        key = f"{root}{join}{path}" if path else root.rstrip(":")
        out[key] = dict(meta, value=val,
                        unit=("" if isinstance(val, str)
                              else _unit((path or key).rsplit(".", 1)[-1])))
    return out


def registry(packet: Optional[dict]) -> dict:
    """`{evidence_id: {value, unit, as_of, session, source, quality,
    usable_for_inference, why_unusable}}`。

    **命名空間就是「這是哪一種東西」**:引用一個 `market:` 去支持一則
    新聞的因果,與引用 `n3`,在檢查器眼裡本來就該是兩件事。
    """
    pk = packet if isinstance(packet, dict) else {}
    as_of = str(pk.get("as_of") or "")
    session = str(pk.get("target_session_date") or "")
    market = pk.get("market") if isinstance(pk.get("market"), dict) else {}
    us_stale = _us_session.is_stale(market.get("US_HOLIDAY"))
    out: dict = {}

    # 1. 新聞。**每則都有自己的時間與來源** —— 那正是 market 側缺的東西。
    import news_research_context as _research
    out.update(_research.history_registry(pk))
    for n in (pk.get("news") or []):
        if not isinstance(n, dict) or not n.get("source_item_id"):
            continue
        out[str(n["source_item_id"])] = {
            "value": None, "unit": "",
            "as_of": str(n.get("published") or n.get("published_at") or ""),
            "session": session,
            "source": str(n.get("source") or ""),
            "quality": str(n.get("source_grade") or ""),
            # 新聞**有**自己的時間 —— 這是唯一一類說得出來的。
            "as_of_precision": "source", "observed_session": "",
            "usable_for_inference": True, "why_unusable": "",
        }
        # **數字事實**(深度加強第二批):值與單位進 metadata,引用檢查
        # 從「引用了 n3」升級成「引用了 80 億美元那個數字」——
        # 抄錯十倍與抄對,在檢查器眼裡終於是兩件事。
        for k, f in enumerate(n.get("numeric_facts") or []):
            if not isinstance(f, dict):
                continue
            # **派號的地方只有一個**(`news_normalize`)—— 這裡讀它,
            # 讀不到才退回位置推導(舊 packet 與測試 fixture)。
            # 兩邊各算一次的話,去重或排序一動就對不上。
            _fid = str(f.get("evidence_id") or "") or                 f"fact:{n['source_item_id']}.{k}"
            out[_fid] = {
                "value": f.get("value"), "unit": str(f.get("unit") or ""),
                "quote": str(f.get("quote") or ""),
                "as_of": str(n.get("published") or ""),
                "as_of_precision": "source", "observed_session": "",
                "session": session,
                "source": str(n.get("source") or ""),
                "quality": str(n.get("source_grade") or ""),
                "usable_for_inference": True, "why_unusable": "",
            }

    # 1b. **行政院公報**(2026-08-24 生產:連兩天在同一筆公報上失敗 ——
    # 08/22 寫 `167811`、08/24 寫 `gazette:167811`)。根因不是模型:prompt
    # 要 `taiwan_policy` 引用 GAZETTE_RECORDS,schema 要 `source_item_id`,
    # 而公報**沒有可引用的 item id** —— 合法的只有
    # `market:GAZETTE_RECORDS.<id>.title` 這種路徑式葉節點,那不是「來源
    # 項目的 id」。模型猜的 `gazette:<id>` 才是這個欄位該有的形狀,
    # 所以把它變成真的(與新聞的 `source_item_id` 同一種東西)。
    for g in ((pk.get("market") or {}).get("GAZETTE_RECORDS") or []):
        if not isinstance(g, dict):
            continue
        # **`meta_id` 是 producer 的欄位**(`tw_policy_sources.parse_gazette_xml`
        # 從 XML 的 `MetaId` 取,一路到 packet 都沒有被改名)。先前這裡讀
        # `id` —— 生產的每一筆公報都在下一行被跳過,`gazette:*` 從未進過
        # registry,而測試自己捏了 `{"id": ...}` 所以看不出來。
        gid = str(g.get("meta_id") or g.get("id") or "").strip()
        if not gid:
            continue
        out[f"gazette:{gid}"] = {
            "value": None, "unit": "",
            "quote": str(g.get("title") or "")[:200],
            # `date_published` 是 producer 的欄位(`date` 不存在 —— 讀它會
            # 一律退回 packet 當日,把週末補抓到的前一出刊日公報標成今天)。
            "as_of": str(g.get("date_published") or as_of),
            "as_of_precision": "source",
            "observed_session": "", "session": session,
            "source": "行政院公報", "quality": "official",
            "usable_for_inference": True, "why_unusable": "",
        }

    # 2. 行情。逐區塊,因為**新鮮度是逐區塊的**(美股休市只影響美股側)。
    # **`as_of` 是 packet 級的,不是每個欄位自己的。** 先前每一格都掛上
    # packet 的 as_of 與 target session —— 那是**假精確**:QQQ 可能是前一個
    # 美股交易日、台指期是今天、法說會摘要是上週,而它們全部長得像
    # 「06:00 觀測、屬於 2026-08-05 這一盤」。模型因此會把不同交易日的
    # 數字當成同步的橫向訊號。說不出來就要說「說不出來」。
    # 生產的 `LAST_TRADING_SESSION` 是**純字串**("2026-08-06";main 用
    # `max(sessions)` 產生),不是 `{"date": ...}` —— 2026-08-07 flash E2E
    # 在這一行炸掉 AttributeError,整條特化路徑因此天天落回 legacy,
    # 而測試 fixture 沒有這個 key 所以全綠。兩種形狀都要收。
    _lts = market.get("LAST_TRADING_SESSION")
    tw_session = str(((_lts.get("date") if isinstance(_lts, dict) else _lts) or ""))
    for block, tree in market.items():
        if block in _NON_EVIDENCE:
            continue
        stale = (us_stale and block in _US_BLOCKS) or (block in {"QQQ", "TSM", "SPY"} and isinstance(tree, dict) and bool(tree.get("stale")))
        out.update(_entries(tree, f"market:{block}", {
            "as_of": as_of, "as_of_precision": "packet",
            "observed_session": (tw_session if block in _TW_SESSION_BLOCKS else ""),
            "session": session, "source": f"quotes.{block}",
            "quality": "stale" if stale else "ok",
            "usable_for_inference": not stale,
            "why_unusable": (f"{_us_session.status_text(market.get('US_HOLIDAY')) if us_stale else '個別美股行情未更新'},本區塊新鮮度未通過,"
                             "與今天的本地訊號不同步" if stale else ""),
        }))
        # 區塊本身也要引用得到(談「今天沒有這塊資料」時需要)
        out.setdefault(f"market:{block}", {
            "value": None, "unit": "", "as_of": as_of,
            "as_of_precision": "packet",
            "observed_session": (tw_session if block in _TW_SESSION_BLOCKS else ""),
            "session": session,
            "source": f"quotes.{block}", "quality": "stale" if stale else "ok",
            "usable_for_inference": not stale, "why_unusable": ""})

    # 3. packet 的其餘區塊 —— **先前它們一個 ID 都沒有**,而
    #    「00662 估值偏高」「2330 開盤預測為正」「模型校準變差」
    #    「持倉曝險集中」正是最需要根據的四種判斷。
    base = {"as_of": as_of, "as_of_precision": "packet",
            "observed_session": "", "session": session, "quality": "ok",
            "usable_for_inference": True, "why_unusable": ""}
    for ns, key in (("valuation", "valuation_00662"),
                    ("prediction", "predictions_2330"),
                    ("universe", "tw_universe"),
                    ("calibration", "calibration"),
                    # 只有彙總曝險(百分比與檔數),沒有代號也沒有股數 ——
                    # 入口在 `portfolio_summary`,標準寫在那裡。
                    ("portfolio", "portfolio"),
                    ("quality", "coverage")):
        out.update(_entries(pk.get(key), f"{ns}:", dict(base, source=key)))
    # **universe 的條目本身要引用得到**(2026-08-14 生產:模型引用
    # `universe:2317` 被判不存在,整份特化分析作廢)。葉子
    # (`universe:2317.close`)一直都有,而「這檔股票在今天的上市清單裡」
    # 的語意單位就是**條目** —— 尤其 universe 層傳導放行之後,引用整檔
    # 正是模型該做的事。與 `market:<block>` 的 setdefault 同一個先例;
    # 只補 universe(別的清單照舊 —— 全面放行節點會讓引用檢查變橡皮圖章)。
    for row in (pk.get("tw_universe") or []):
        code = str((row or {}).get("code") or "") if isinstance(row, dict) else ""
        if code:
            out.setdefault(f"universe:{code}", dict(
                base, source="tw_universe", value=None, unit=""))

    # 4. 張力與衍生值(由 `tension_refs` 定義,這裡只補上 metadata)。
    import tension_refs as _tr
    ts = pk.get("signal_tensions") or {}
    known = set(out)
    for it in (ts.get("items") or []):
        if not isinstance(it, dict):
            continue
        usable = bool(it.get("usable_for_inference"))
        why = str(it.get("caveat") or "")
        for ref in ({f"tension:{it.get('tension_id')}"}
                    | {str(r) for r in (it.get("evidence_refs") or [])}):
            # **幽靈 `market:` 路徑不得從這裡溜進來**(第十八輪 P1-4):
            # packet 才知道樹長什麼樣,張力宣稱什麼不算數。
            if ref.startswith("market:") and ref not in known:
                continue
            out.setdefault(ref, dict(
                base, value=None, unit="", source="signal_tensions",
                quality="stale" if not usable else "ok",
                usable_for_inference=usable, why_unusable=why))
    for ref in _tr.evidence_refs(ts):
        if ref.startswith("market:") and ref not in known:
            continue
        out.setdefault(ref, dict(base, value=None, unit="",
                                 source="signal_tensions"))
    return out


def unusable_ids(packet: Optional[dict]) -> dict:
    """`{id: 為什麼不能拿來當今天的方向證據}`。"""
    return {k: v.get("why_unusable") or "資料不同步"
            for k, v in registry(packet).items()
            if not v.get("usable_for_inference")}


def resolve_near_miss(cited: str, ids) -> str:
    """把**指稱明確、路徑少一層**的 ID 解成它真正指的那一個。回 `""` 表示解不出來。

    2026-08-10 實信:模型寫 `market:SOX.change_pct`、`market:WTI.close`、
    `market:VIX.close`,而合法的是 `market:MACRO.SOX.change_pct` —— 少了
    中間那一層。整份特化分析因此作廢(10 條驗證失敗)、退回既有路徑,
    讀者那天沒有事件卡、淨效果與橫向綜合。

    **這不是放寬驗證。** 不存在的 ID 仍然不存在;這裡處理的是
    「同一個東西的另一種寫法」,而且只在**唯一命中**時才解:

      * 同命名空間(`market:` 的近似只在 `market:` 裡找);
      * 宣告過的路徑**以引用的路徑結尾**,而且**只少一層**(逐段比,
        不是子字串 —— `SOX.change_pct` 對 `MACRO.SOX.change_pct` 成立,
        對 `MACRO.VIX.change_pct` 不成立)。少兩層以上不解:
        `market:close` 指的是哪一個 close,少的那兩層才知道 ——
        那不是筆誤,是根本沒說完;
      * 命中兩個以上就**不解**(那不是筆誤是歧義,兩個都可能不是它要的);
      * 引用本身合法時原樣回它(不改已經對的東西)。

    與 `_prune_phantom_audit_ids` 的差別是根本的:那支**移除**引用,
    於是「捏造的相關證據 + 合法但無關的證據」會把沒根據的主張洗成合法;
    這支**不移除任何東西**,只把一個無歧義的指稱寫成正規形式。
    """
    cid = str(cited or "").strip()
    known = set(ids or ())
    if not cid or cid in known:
        return cid if cid in known else ""
    if ":" not in cid:
        return ""
    ns, _, path = cid.partition(":")
    want = [seg for seg in path.split(".") if seg]
    # **一段不算指稱。** `market:change_pct` 是「誰的 change_pct」都沒說,
    # 唯一命中只是當天剛好只有一個 —— 那種正確性是碰運氣來的。
    # 實際的近似都是「區塊+欄位」少了外面那一層(`SOX.change_pct`)。
    if len(want) < 2:
        return ""
    hits = []
    for i in known:
        s = str(i)
        if not s.startswith(ns + ":"):
            continue
        segs = [seg for seg in s.partition(":")[2].split(".") if seg]
        if len(segs) == len(want) + 1 and segs[-len(want):] == want:
            hits.append(s)
    return hits[0] if len(hits) == 1 else ""


def canonicalize_evidence_ids(obj, ids, fields) -> list:
    """就地把 `obj` 裡證據欄位的近似 ID 改寫成正規形式。回改寫紀錄。

    `fields` 由 schema 推導(`analysis_schema.evidence_id_fields()`)——
    抄一份清單的話,schema 新增欄位時那一格會靜靜漏掉。
    回傳 `[(原本, 改成), …]`:呼叫端要記進 manifest,**改寫必須看得見**,
    否則「模型引用得對不對」這件事會被這一層悄悄美化。
    """
    keys = frozenset(str(f) for f in (fields or ()))
    known = set(ids or ())
    changed: list = []

    def _walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k) in keys and isinstance(v, list):
                    for n, one in enumerate(v):
                        if not isinstance(one, str) or one in known:
                            continue
                        fixed = resolve_near_miss(one, known)
                        if fixed and fixed != one:
                            v[n] = fixed
                            changed.append((one, fixed))
                else:
                    _walk(v)
        elif isinstance(node, list):
            for it in node:
                _walk(it)

    _walk(obj)
    return changed
