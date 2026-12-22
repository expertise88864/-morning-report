# -*- coding: utf-8 -*-
"""資料品質檢查:來源有回應、但內容明顯異常時擋下。資料品質閘:擋「來源沒掛,但資料是壞的」。

**這個模組要補的缺口**

現有韌性做的是「**來源掛掉**」——per-host 熔斷、來源分級、30 天健康史、
四條整封信失敗路徑的兜底,那一塊做得很完整。缺的是另一類:
**HTTP 回 200、熔斷不觸發、來源健康度滿分,但內容是壞的。**

具體例子:某天三大法人只抓到 3 檔而不是往常的 100 檔。所有既有防線都不會響,
但預測、計分、Top5 排名全部已經被污染,而且**你不會知道**——信照樣寄出來,
數字只是悄悄變怪。這正是這個專案反覆出現的「靜默失效」。

**設計取捨**

- **不引 pandera**:需要的檢查(最少筆數、必要欄位、值域)很簡單,
  自寫百餘行比替每日生產路徑再加一個依賴划算(trafilatura 那次已經多帶了
  11 個傳遞依賴)。概念照抄,實作自己來。
- **warn / error 兩級**(借 dbt tests 的 severity):不是所有品質問題都該擋下整封信。
  warn 記錄下來累積成趨勢,error 才走既有的降級路徑。
- **門檻盡量由歷史自動推出**,而不是在程式碼裡寫魔術數字。呼叫端可提供歷史統計,
  沒有歷史時才退回保守的硬門檻。
"""

from __future__ import annotations

import datetime as _dt
import datetime as dt   # 搬來的覆蓋率判準本體逐字沿用 `dt`

WARN = "warn"
ERROR = "error"


class CheckResult:
    """單一檢查的結果。刻意做成物件而非 tuple:呼叫端要能讀懂每個欄位。"""

    __slots__ = ("source", "check", "severity", "passed", "detail", "observed")

    def __init__(self, source: str, check: str, severity: str,
                 passed: bool, detail: str = "", observed=None):
        self.source = source
        self.check = check
        self.severity = severity
        self.passed = passed
        self.detail = detail
        self.observed = observed

    def as_dict(self) -> dict:
        return {"source": self.source, "check": self.check,
                "severity": self.severity, "passed": self.passed,
                "detail": self.detail, "observed": self.observed}

    def __repr__(self) -> str:
        flag = "OK" if self.passed else self.severity.upper()
        return f"<{flag} {self.source}/{self.check}: {self.detail}>"


def check_row_count(source: str, rows, *, min_rows: int,
                    history: list | None = None,
                    severity: str = ERROR) -> CheckResult:
    """筆數檢查。有歷史時以「歷史中位數的一半」為門檻,否則用 min_rows。

    用中位數而非平均:單日的異常值(例如某天真的只抓到 3 筆)會把平均拉低,
    讓門檻自己跟著壞掉——那正是這個檢查要防的情況。
    """
    n = len(rows or [])
    threshold = min_rows
    basis = f"硬門檻 {min_rows}"
    valid_hist = [int(h) for h in (history or []) if isinstance(h, (int, float)) and h > 0]
    if len(valid_hist) >= 5:
        median = sorted(valid_hist)[len(valid_hist) // 2]
        auto = max(1, median // 2)
        if auto > threshold:
            threshold, basis = auto, f"歷史中位數 {median} 的一半"
    ok = n >= threshold
    return CheckResult(
        source, "row_count", severity, ok, observed=n,
        detail=(f"{n} 筆" if ok else
                f"只有 {n} 筆,低於門檻 {threshold}({basis})——"
                "來源可能回了 200 但內容不完整"))


def check_required_fields(source: str, rows, *, fields,
                          max_missing_ratio: float = 0.1,
                          severity: str = ERROR) -> CheckResult:
    """必要欄位的缺值比率。

    刻意用**比率**而非「任一列缺就失敗」:真實資料本來就會有零星缺值
    (停牌股沒有開盤價),一有缺就擋會讓晨報天天降級。
    但缺值比率飆高就是上游 schema 變了。
    """
    rows = list(rows or [])
    if not rows:
        return CheckResult(source, "required_fields", severity, False,
                           "沒有任何資料列", 0)
    worst_field, worst_ratio = None, 0.0
    for f in fields:
        missing = sum(1 for r in rows
                      if not isinstance(r, dict) or r.get(f) in (None, ""))
        ratio = missing / len(rows)
        if ratio > worst_ratio:
            worst_field, worst_ratio = f, ratio
    ok = worst_ratio <= max_missing_ratio
    return CheckResult(
        source, "required_fields", severity, ok, observed=round(worst_ratio, 3),
        detail=("必要欄位齊全" if ok else
                f"欄位 `{worst_field}` 有 {worst_ratio:.0%} 的列缺值"
                f"(上限 {max_missing_ratio:.0%})——上游 schema 可能變了"))


def check_value_range(source: str, values, *, lo=None, hi=None,
                      max_outlier_ratio: float = 0.05,
                      severity: str = WARN) -> CheckResult:
    """值域檢查。超出範圍的比率過高才失敗(單一離群值不算問題)。"""
    nums = [float(v) for v in (values or [])
            if isinstance(v, (int, float))]
    if not nums:
        return CheckResult(source, "value_range", severity, False,
                           "沒有可檢查的數值", 0)
    bad = sum(1 for v in nums
              if (lo is not None and v < lo) or (hi is not None and v > hi))
    ratio = bad / len(nums)
    ok = ratio <= max_outlier_ratio
    return CheckResult(
        source, "value_range", severity, ok, observed=round(ratio, 3),
        detail=("值域正常" if ok else
                f"{ratio:.0%} 的值落在 [{lo}, {hi}] 之外(上限 "
                f"{max_outlier_ratio:.0%})"))


def summarize(results) -> dict:
    """彙整成可寫進 run manifest 的結構,並分出 warn / error 兩級。

    回傳 dict(errors=[...], warnings=[...], all=[...])。
    呼叫端據此決定:error 走既有降級路徑,warn 只記錄(累積成趨勢)。
    """
    rs = [r for r in (results or []) if isinstance(r, CheckResult)]
    failed = [r for r in rs if not r.passed]
    return {
        "all": [r.as_dict() for r in rs],
        "errors": [r.as_dict() for r in failed if r.severity == ERROR],
        "warnings": [r.as_dict() for r in failed if r.severity == WARN],
        "checked": len(rs),
        "failed": len(failed),
    }


def degraded_labels(summary: dict) -> list[str]:
    """error 級失敗要記進 _DEGRADED_STEPS 的標籤。

    **只有 error 級**——warn 級進 run manifest 累積趨勢,不觸發降級。
    分級的意義就在這裡:不是所有品質問題都該擋下整封信。
    """
    return [f"dq:{e['source']}:{e['check']}" for e in (summary or {}).get("errors", [])]


#: 判定填充率所需的最小樣本數(以「該欄位首次出現之後」的紀錄計)。
#: 取 10 個交易日 ≈ 兩週。偏大是刻意的:誤報的代價(連續數週噪音 → 訓練人忽略
#: 警告)遠高於漏報的代價(真的壞掉的功能晚一天被指出來)。
FILL_RATE_MIN_SAMPLES = 10


def check_fill_rate(source: str, rows, *, field: str, min_ratio: float,
                    severity: str = WARN,
                    min_samples: int = FILL_RATE_MIN_SAMPLES,
                    window: int | None = None) -> CheckResult:
    """某個欄位在最近 N 筆紀錄裡的**填充率**。

    批#69。前面幾批連續量測到同一種失敗:功能寫好、測試全綠、外審通過,
    但在生產環境**從來沒有產出過任何東西**,而且完全無聲——
      - LLM 事件抽取器:1160 則歷史事件裡沒有一則是 C 級
      - 台指期籌碼:`taifex_top10_net` 在 143 筆歷史中 0/143
        (`_chip_fields_for_session` 的 fail-closed 是對的,但沒人發現它一直是關的)

    這一類問題共同的形狀是「**應該被填的欄位長期是 None**」,而既有的
    row_count / required_fields / value_range 都抓不到:紀錄有、筆數夠、
    欄位在 schema 裡,只是永遠沒有值。

    刻意用**比率而非「今天有沒有」**:單日缺值本來就正常(來源延遲、假日),
    要抓的是「長期都沒有」。

    ## 分母必須從「欄位首次出現」起算(批#79)
    2026-07-30 的生產 manifest 說 `taifex_top10_net` 填充率 10%、
    `txo_pc_oi_ratio` 3%,並附上「功能可能在生產環境從未真正產出」。
    去合併視圖(218 筆)實測後,真相是相反的:

    ```
    taifex_top10_net   全期 3/218 | 首見 2026-07-24 起 3/4 | 近30筆 3/30
    txo_pc_oi_ratio    全期 2/218 | 首見 2026-07-24 起 2/4 | 近30筆 2/30
    ```

    四個籌碼欄位**首見都是 2026-07-24**(功能落地那天),落地後 4 個交易日
    命中 3/4 與 2/4 —— 它產出得很正常。10% 這個數字裡有 26 筆早於功能存在。

    固定的尾端視窗因此**無法區分兩種相反的狀態**:「剛上線、正常運作」與
    「上線很久、已經死掉」。而區分這兩者正是這個檢查存在的理由。更糟的是
    它會讓每個新欄位上線後連續數週報警,把人訓練成忽略警告
    (跟批#77「沒有任何 commit 能修好的紅」是同一個道理)。

    呼叫端原本用「只列已上線一段時間的欄位」這條**人工策展規則**來迴避,
    但清單裡放的正是 4 天前才上線的欄位 —— 規則寫在註解裡就不會被執行。
    改由檢查本身處理,順帶也涵蓋了策展規則涵蓋不到的「上線很久後才死掉」。

    三種狀態分開表達:
      - **從未產出**(這才是 LLM 抽取器那一類)
      - 首次產出之後樣本 < `min_samples` → 「觀察中」,**不算失敗**(證據不足)
      - 樣本足夠而比率偏低 → 「產出後衰退」,這是真正該報的降級

    ## 「首次產出」必須由完整歷史認定,不能由視窗認定(r1)
    第一版把「視窗內最早的非空值」當成上線日,那會被**偶發產出重置**:
    一個上線很久、最近 30 筆只在第 22 筆冒出一次值的成熟功能,視窗只剩 9 筆
    → 未達門檻 → 回報「觀察中」而 `passed=True` → 實際 1/30 的死亡功能既不會
    進 warning 也不會進 `inactive_capabilities`。那正是這個檢查要抓的東西。

    所以呼叫端傳**完整歷史**並用 `window` 指定近端視窗大小;視窗之前只要出現過
    值,就認定為成熟欄位:分母保留完整視窗,且「觀察中」不再適用。
    不給 `window` 時代表「傳進來的就是全部」,此時視窗內首見即為真正首見。
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if not rows:
        return CheckResult(source, f"fill_rate:{field}", severity, False,
                           "沒有任何紀錄可檢查", 0)

    def _filled(row) -> bool:
        return row.get(field) not in (None, "", [], {})

    # rows 依 session_date 由舊到新(`load_model_history()`)
    if window and window > 0:
        prior, recent = rows[:-window], rows[-window:]
    else:
        prior, recent = [], rows
    mature = any(_filled(r) for r in prior)      # 視窗之前就產出過 = 成熟欄位
    first = next((i for i, r in enumerate(recent) if _filled(r)), None)

    if first is None and not mature:
        return CheckResult(
            source, f"fill_rate:{field}", severity, False, observed=0.0,
            detail=(f"`{field}` {len(rows)} 筆紀錄裡完全沒有值"
                    "——功能可能在生產環境從未真正產出"))

    measured = recent if mature else recent[first:]
    filled = sum(1 for r in measured if _filled(r))
    ratio = filled / len(measured)

    if not mature and len(measured) < min_samples:
        return CheckResult(
            source, f"fill_rate:{field}", severity, True, observed=round(ratio, 3),
            detail=(f"`{field}` 觀察中:首見於視窗第 {first + 1}/{len(recent)} 筆,"
                    f"之後 {filled}/{len(measured)} 筆有值"
                    f"——樣本未達 {min_samples} 筆,尚不足以判定"))

    ok = ratio >= min_ratio
    return CheckResult(
        source, f"fill_rate:{field}", severity, ok, observed=round(ratio, 3),
        detail=(f"`{field}` 填充率 {ratio:.0%}({filled}/{len(measured)})" if ok else
                f"`{field}` 首次產出之後 {len(measured)} 筆只填了 {filled} 筆"
                f"({ratio:.0%},低於 {min_ratio:.0%})"
                "——功能產出後衰退,或長期空轉"))


def capability_health(summary: dict, extra_inactive=()) -> dict:
    """把品質檢查結果整理成**能力健康狀態**,分成三層。

    批#73(第七輪 P1-8)。2026-07-30 的 manifest 同時出現這兩件事:
    ```
    degraded_steps: []
    taifex_top10_net 填充率 10%、txo_pc_oi_ratio 填充率 3%
    ```
    也就是說品質閘**成功抓到問題**,而頂層健康語意仍顯示「沒有降級」——
    讀者(和我)看到 `degraded_steps: []` 會以為一切正常,實際上有兩個功能
    幾乎沒有產出。`degraded_labels()` 只收 error 級是刻意的(warn 不該擋信),
    但「不擋信」不等於「可以不呈現」。

    三層的語意:
      - `fatal`:error 級失敗。會進 `_DEGRADED_STEPS`,信裡明說。
      - `inactive`:填充率低於門檻的**能力**。它不是「今天壞了」,而是
        「這個功能實質上沒在運作」——最該被獨立列出來的一類,因為既有的
        error/warn 兩級都表達不出「長期空轉」。
      - `warnings`:其餘 warn 級。
    `extra_inactive` 供呼叫端補上非品質檢查來源的失效能力(例如 LLM 抽取器
    的 outcome 是 error)。
    """
    errors = list((summary or {}).get("errors") or [])
    warnings = list((summary or {}).get("warnings") or [])
    inactive, rest = [], []
    for w in warnings:
        check = str(w.get("check") or "")
        if check.startswith("fill_rate:"):
            inactive.append(check.split(":", 1)[1])
        else:
            rest.append(f"{w.get('source')}:{check}")
    for name in extra_inactive or ():
        if name and name not in inactive:
            inactive.append(str(name))
    return {
        "fatal": [f"{e.get('source')}:{e.get('check')}" for e in errors],
        "inactive_capabilities": sorted(set(inactive)),
        "warnings": sorted(set(rest)),
    }


def iso_date_ok(value) -> bool:
    """字串是否為可解析的 ISO 日期。空字串不算(呼叫端自行決定可不可空)。"""
    try:
        _dt.date.fromisoformat(str(value))
        return True
    except (ValueError, TypeError):
        return False


def validate_history_shape(data: dict, records_key: str, date_field: str,
                            optional_dates=()) -> None:
    """跨日累積型 state 的共同形狀檢查;不合格就讓呼叫端拋。

    批#82 r7(Codex,P2):只擋「非 dict 的列」不夠 ——
      - `{"code": "4169"}`(缺日期)會被組成 `("4169", "None")` 這種鍵,
        變成永遠對不上任何窗口的廢列,而**覆蓋範圍看起來仍然完整**,
        於是受影響的橫向照常結算。
      - `days` 若是字串,`[str(d) for d in days]` 會**逐字元**拆開
        (`"2026-07-01"` → `['2','0','2',…`),然後被原子回寫 → 靜默失去狀態。

    回傳 None;有問題時拋 `ValueError`,由各自的 loader 包成自己的例外型別
    (兩個 loader 的錯誤型別不同,呼叫端的處置也不同)。
    """
    if not isinstance(data.get("days"), (list, type(None))):
        raise ValueError(
            f"`days` 應是清單,實為 {type(data.get('days')).__name__} —— "
            "字串會被逐字元拆開再回寫,等於靜默失去收集紀錄")
    bad_days = [d for d in (data.get("days") or []) if not iso_date_ok(d)]
    if bad_days:
        raise ValueError(f"`days` 含非 ISO 日期:{bad_days[:5]}")
    for i, r in enumerate(data.get(records_key) or []):
        if not isinstance(r, dict):
            raise ValueError(f"第 {i} 列不是物件({type(r).__name__})")
        if not str(r.get("code") or "").strip():
            raise ValueError(f"第 {i} 列缺 code")
        if not iso_date_ok(r.get(date_field)):
            raise ValueError(
                f"第 {i} 列的 {date_field} 非 ISO 日期:{r.get(date_field)!r}")
        for f in optional_dates:
            v = r.get(f)
            if v not in (None, "") and not iso_date_ok(v):
                raise ValueError(f"第 {i} 列的 {f} 非 ISO 日期:{v!r}")


# ── 除權息預告的覆蓋量測(第十輪 P1-12 自主模組搬入)──────────────────
# 這裡正是本模組宣稱要補的那個缺口:**來源沒掛、HTTP 200、熔斷不觸發,
# 但資料涵蓋的範圍與守衛的假設對不上**,而症狀完全無聲 ——
# `exdiv_coverage_ok` 會高估覆蓋、放行本該作廢的結算。
#
# 純函式:不寫 manifest、不印東西(警告以清單回傳,由呼叫端決定怎麼呈現)。

def exdiv_preview_span(rows, today_iso: str = "",
                       lookahead_days: int = 7) -> tuple:
    """預告表**實際**涵蓋的日期範圍;回 `(span, warnings)`。

    `exdiv_coverage_ok` 的整套判斷建立在「收集日 C 一次抓取就能知道 C 之後
    至少 `lookahead_days` 天內的除權息」這個假設上,而它原本只寫在註解裡、
    從未量過。2026-07-30 對 `TWT48U_ALL` 的實測:115 筆,往回 2 天、往前 68 天。

    這個 68 天**不足以宣告假設成立** —— 它是整張表最晚的一筆,由單一
    `2614 / 2026-10-06` 撐起來。只要另有一筆只提前 1 天出現,這個數字仍是 68。
    所以這裡只當**必要條件**(整張表都排不到門檻 → 假設一定不成立),
    充分條件由 `exdiv_lead_stats` 逐筆量。
    """
    import datetime as _dt

    dates = sorted({str(r.get("ex_date") or "") for r in rows or []
                    if isinstance(r, dict) and r.get("ex_date")})
    span = {"rows": len(rows or []),
            "min_ex_date": dates[0] if dates else "",
            "max_ex_date": dates[-1] if dates else ""}
    if dates and today_iso:
        try:
            today = _dt.date.fromisoformat(today_iso)
            span["days_back"] = (today - _dt.date.fromisoformat(dates[0])).days
            span["days_forward"] = (_dt.date.fromisoformat(dates[-1]) - today).days
        except (ValueError, TypeError):
            pass
    warnings = []
    forward = span.get("days_forward")
    if forward is not None and forward < lookahead_days:
        # 這正是讓守衛失效的條件:預告期比守衛假設的還短時,
        # 「D 之前 N 天內有收集過」不再蘊含「D 當天的除權息已被記錄」。
        warnings.append(
            f"[exdiv] ⚠ 預告表只往前 {forward} 天,短於覆蓋守衛假設的 "
            f"{lookahead_days} 天——守衛可能高估覆蓋範圍")
    return span, warnings


def exdiv_lead_stats(history: dict, lookahead_days: int = 7) -> tuple:
    """逐筆量「除權息事件提前幾天出現在預告表」;回 `(stats, warnings)`。

    **只計 `first_seen > since` 的紀錄。** 收集起點那一批的 `first_seen`
    只是「我們開始看的日子」,不是事件的公告時間,拿來當提前量會低估;
    舊格式沒有 `first_seen` 的同理計入 `unmeasurable`。所以剛上線時
    `observed` 會是 0 —— 那是誠實的「還不知道」,不是「假設成立」。

    **短提前量是區間設限(interval-censored)的。** `first_seen` 是「第一次
    成功看到」,抓取中斷過的話,提前 7 天公告的事件也可能到第 6 天才被看到 ——
    那是我們的空洞,不是來源的,而誤報會永久留在 manifest 裡。所以短提前量
    只有在「`first_seen` 之前、且落在窗口內確實成功收集過」時才算確認
    (那一次沒看到它 ⇒ 它當時真的還沒上表),否則計入 `lead_censored`。
    提前量 ≥ 門檻的不受影響:`first_seen` 是下界,下界已達標就是達標。
    """
    import datetime as _dt

    since = str(history.get("since") or "")
    days = sorted({str(d) for d in (history.get("days") or []) if d})
    leads, short, censored, unmeasurable = [], [], 0, 0
    for r in history.get("records") or []:
        if not isinstance(r, dict):
            unmeasurable += 1
            continue
        seen, ex = str(r.get("first_seen") or ""), str(r.get("ex_date") or "")
        if not (seen and ex) or (since and seen <= since):
            unmeasurable += 1
            continue
        try:
            ex_date = _dt.date.fromisoformat(ex)
            lead = (ex_date - _dt.date.fromisoformat(seen)).days
        except (ValueError, TypeError):
            unmeasurable += 1
            continue
        if lead >= lookahead_days:
            leads.append(lead)
            continue
        floor = (ex_date - _dt.timedelta(days=lookahead_days)).isoformat()
        if any(floor <= c < seen for c in days):
            leads.append(lead)
            short.append(lead)
        else:
            censored += 1
    stats = {"lead_observed": len(leads), "lead_censored": censored,
             "lead_unmeasurable": unmeasurable}
    warnings = []
    if leads:
        stats["lead_min_days"] = min(leads)
        stats["lead_short_count"] = len(short)
        if short:
            warnings.append(
                f"[exdiv] ⚠ 有 {len(short)} 筆除權息只提前 "
                f"{min(short)}~{max(short)} 天出現(已排除收集空洞造成的低估),"
                f"短於覆蓋守衛假設的 {lookahead_days} 天"
                "——抓取一中斷,那些事件就會被漏記而守衛仍放行")
    return stats, warnings


# ---------------------------------------------------------------------------
# 公司行動 / 除權息的收集覆蓋率(2026-10-14 自 morning_report 逐字搬入;mr 同名 re-export)
# ---------------------------------------------------------------------------
def corpact_coverage_ok(days, start: str, end: str) -> bool:
    """(start, end] 這段期間的公司行動,是否確定都已被收集到。

    r6(Codex,P1):原本只用**今天**的 `fetch_failed` 旗標擋 —— 那是**暫態**的。
    一個 D+3 到期的橫向,窗口涵蓋 D..D+3;若 D+1 那天抓取失敗,那個空洞不會被
    任何東西記住,到了 D+3 抓取成功、`fetch_failed` 是 False,於是照常寫值 ——
    而我們從來沒有觀察過 D+1 那天新出現的停牌。結算結果又是**永不重算**的,
    所以那是永久錯誤。

    判準:窗口內**星期日以外的每一天**,加上結束日之後第一個非星期日,都要有成功收集紀錄。
      * 不要求星期日:那天寄週末信、不收集。原本照日曆日要求,而 5 個交易日必定跨到
        星期日,於是 2026-07-31~12-22 到期的 5/20 日成績**全部**作廢。不要求不會漏事件:
        停牌只發生在交易日,而由 123 天的 run_manifest 還原,這張表會把最近一批停牌留到
        下一批出現為止(最長看到 89 天)—— 星期日看得到的,星期六已經看得到。
      * 多要求結束日的隔天:停牌一律在**隔天**早上才首次出現(31 筆中 30 筆差 1 天,
        另一筆早於開始收集),只收集到結束日當天的話,看不到結束日的停牌。
    平日漏抓一天仍作廢:那天的停牌可能在下次收集前就被新的一批換掉(除權息預告表往前看,才能用 7 天 lookahead)。
    抓取失敗當天不會進 `days`,所以這條判準自動涵蓋 `fetch_failed`,不需要另一個暫態旗標。
    """
    have = {str(x) for x in days or [] if x}
    if not (have and start and end):
        return False
    try:
        d0 = dt.date.fromisoformat(start)
        d1 = dt.date.fromisoformat(end)
    except (ValueError, TypeError):
        return False
    if d1 < d0:
        return False
    last = d1 + dt.timedelta(days=2 if d1.weekday() == 5 else 1)
    day = d0 + dt.timedelta(days=1)
    while day <= last:
        if day.weekday() != 6 and day.isoformat() not in have:
            return False
        day += dt.timedelta(days=1)
    return True


#: 除權息**預告**表往前看的天數。實際約兩週,取 7 天當保守值:
#: 只要 D 之前 7 天內有成功收集過一次,D 當天的除權息就一定被記下來了。
_EXDIV_PREVIEW_LOOKAHEAD_DAYS = 7


def exdiv_coverage_ok(days, start: str, end: str) -> bool:
    """(start, end] 這段期間的除權息事件,是否確定都已被收集到。

    判準:區間內**每一天** D,都要在 [D − lookahead, D] 之內有過一次成功收集
    ——因為預告表只往前看,收集日在 D 之後才開始的話,D 當天的除權息早已從
    表上消失。這也順帶擋掉「排程連續失敗數日」造成的空洞,不只是上線那一刻。
    """
    have = sorted({str(x) for x in days or [] if x})
    if not (have and start and end):
        return False
    try:
        d0 = dt.date.fromisoformat(start)
        d1 = dt.date.fromisoformat(end)
    except (ValueError, TypeError):
        return False
    if d1 < d0:
        return False
    have_set = set(have)
    day = d0 + dt.timedelta(days=1)
    while day <= d1:
        window = {(day - dt.timedelta(days=k)).isoformat()
                  for k in range(_EXDIV_PREVIEW_LOOKAHEAD_DAYS + 1)}
        if not (window & have_set):
            return False
        day += dt.timedelta(days=1)
    return True
