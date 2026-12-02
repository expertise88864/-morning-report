# -*- coding: utf-8 -*-
"""晨報看門狗:**台北 08:17** 檢查今天的信到底有沒有產出過。

(時間隨補漏跑 cron 移過兩次;寫死在註解裡的舊時間會讓事故當下
 對錯時間軸 —— 2026-08-28 外審 P2 指出這裡與 workflow 都還停在 07:30。)

**為什麼需要它(不是「多一層保險」而已)**:
`.github/workflows/morning-report-b.yml` 的註解已經寫明殘餘風險——
morning 與 podcast 共用 `state-writers` 這個 concurrency group 且不取消,
一旦某個 run 在 **pending 階段**被第三個 run 擠掉,job 根本不會啟動,
於是**連 workflow 內的告警步驟也不會執行**。那種失敗是完全無聲的:
沒有信、沒有告警、Actions 頁面上只是一個被取消的排隊項目。

所以看門狗必須:
  1. 跑在**不同的 concurrency group**——否則它會排在它要監看的那個 run 後面,
     等到輪到它時,要監看的 run 早就結束了(或它自己也被擠掉)。
  2. 只讀不寫——它不能參與 state 競爭,否則自己變成問題來源。

判定依據是 manifest 的 `date`(每次執行都會更新)。用它而不是 history.json:
週日輕量信在沒有新內容時本來就可能不寄,但 manifest 只要跑過就會更新,
不會產生假警報。**讀的是 `origin/main` 當下那一份**(workflow 在 job 內
fetch,路徑用環境變數傳;`authoritative_manifest()`)—— 排程觸發的 checkout
是「排程事件建立當時」的快照,主班之後才寄成功的話它就過時了。
新鮮的讀不到才退回 checkout。

**批#N(2026-08-08):「有跑」與「跑成了」是兩件事。**
2026-08-04 → 08-08 連續五天,特化路徑每天被自己的引用檢查擋下、
退回 legacy;信照樣寄出、manifest 照樣更新 —— 這個看門狗全程安靜,
使用者是把信貼進對話裡才發現的。判準搬到 `run_quality.assess()`
(純函式,吃 manifest);這裡只負責接線與告警文字。

回傳碼(**五階,不是三階** —— 完整定義見 `RC_*` 常數,那裡是唯一的一份):
  0 正常/信到了而且沒話說(也包含「信到了、state 還在寫」)
  1 沒跑起來或沒寄到 → 補寄 + 告警 + 紅
  2 信到了但有**缺陷** → 告警 + 紅
  3 只有降級,而且主班那封品質信確認寄成了 → 不重複告警、不染紅
  4 只有降級,但主班那封查不到成功紀錄 → 補寄一次,仍不算事故
  5 有缺陷,但主班那封**確認寄成了** → 不重複寄信,但**照樣染紅**
  6 手上這版判準比 state 舊 → 判不動;告警 + 紅,但**不自動補寄**
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

#: repo 名從環境變數讀(全案審查 2026-09-03 DL-10):五處 API URL 先前寫死
#: `expertise88864/-morning-report`。改名或 fork 時方向不一致而且靜默 ——
#: `dispatch_runs_today` 404 → -1 → 不補(安全側);`producer_alert_state`
#: 每次例外 → pending → 重試耗盡 → ACK_UNKNOWN → **每天** rc=4 多寄一封品質信;
#: `_run_status` 回空 → 「還在跑」那道擋失效。Actions 一定會給 GITHUB_REPOSITORY,
#: 預設值只給本機執行用。
GITHUB_REPO = os.environ.get("GITHUB_REPOSITORY", "").strip() or "expertise88864/-morning-report"
GITHUB_API_REPO = f"https://api.github.com/repos/{GITHUB_REPO}"

TPE = dt.timezone(dt.timedelta(hours=8))
MANIFEST = Path("state/run_manifest.json")
#: **新鮮度判準與冪等守衛同一個:台北日曆日**(2026-08-27 r2 外審)。
#:
#: 先前是「3 小時內」,而 `morning_report.already_delivered_today` 用的是
#: 「manifest 日期是今天(台北)」—— 同一個問題(今天的晨報跑過了嗎)
#: 兩個尺度。加了補漏跑之後看門狗移到 08:05,於是 04:30 手動跑成功、
#: 兩個排程都正確地跳過的那一天,看門狗會因為「3.5 小時前」發假警報。
#: 假警報會訓練人忽略告警,那比沒有看門狗更糟。
#:
#: 保留環境變數當逃生門:設了就回到舊的小時判準。
MAX_AGE_HOURS = os.environ.get("WATCHDOG_MAX_AGE_HOURS", "").strip()

#: workflow 在 job 內從 `origin/main` fetch 出來的兩份證據(路徑用環境變數
#: 傳;Python 不自己跑 git —— 測試就不會碰網路)。
FRESH_RECEIPT_ENV = "WATCHDOG_FRESH_RECEIPT"
FRESH_MANIFEST_ENV = "WATCHDOG_FRESH_MANIFEST"

#: `authoritative_manifest()` 的來源標籤。
SOURCE_FRESH, SOURCE_CHECKOUT = "origin/main", "checkout"


#: **判斷時窗**(2026-12-02 事故):GitHub 排程延遲 16 小時,08:17 那班看門狗
#: 拖到隔天台北 00:15 才跑。「今天」已經換日,今天的晨報(05:07 起跑)根本
#: 還沒到時間,看門狗卻判成「今天沒跑起來」並自動補寄 —— 半夜用美股盤中
#: 價、未更新的台股資料寄出一封「明天」的晨報,而真正的排程隨後因為
#: 「今天已寄過」全部空轉。今天的班最早 05:07 起跑,07:00 前不下結論。
JUDGE_FROM_HOUR = 7


def in_judgement_window(now: dt.datetime) -> bool:
    """延遲觸發落在今天的晨報還沒輪到的時段時,不判定、不補寄。"""
    return now.astimezone(TPE).hour >= JUDGE_FROM_HOUR


def _too_early_note(now: dt.datetime) -> str:
    return (f"本班在台北 {now.astimezone(TPE):%m-%d %H:%M} 才被觸發(排程延遲),"
            f"今天的晨報還沒到時間 —— 不判定、不補寄")


def _read_fresh_json(env: str):
    """讀一份新鮮證據(讀不到/不是物件回 None)。**只有一個解析器。**"""
    path = (os.environ.get(env) or "").strip()
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _is_today(data, now: dt.datetime) -> bool:
    return str((data or {}).get("date") or "")[:10] == now.strftime("%Y-%m-%d")


def authoritative_manifest(now: dt.datetime, path: Path = MANIFEST):
    """今天這一班的**權威** manifest → `(raw, 來源, 讀不到的原因)`。

    **rc / 告警 / 紅綠 / 補寄要基於同一份事實**(r15 外審):`rescue()` 早就
    會看 `origin/main` 當下說什麼,而看門狗主流程只讀 checkout —— 排程觸發的
    checkout 是**排程事件建立當時**的快照。主班在那之後才寄成功的日子:
    補寄正確地不補,但 rc 仍是 1,於是告警信說「今天的晨報可能沒有跑起來」、
    Actions 把看門狗染紅 —— **信其實已經在收件匣裡**。假事故會訓練人忽略
    告警,那正是這幾輪一直在消除的東西。

    規則:`origin/main` 的 manifest 是**今天**的就用它(它至少與 checkout
    一樣新);否則退回 checkout。而且整個判準只讀**一次** —— 先前
    age / delivery / quality / run_id 各讀各的檔,同一份 state 有四次
    看到不同內容的機會。
    """
    fresh = _read_fresh_json(FRESH_MANIFEST_ENV)
    if fresh is not None and _is_today(fresh, now):
        return fresh, SOURCE_FRESH, ""
    if not path.exists():
        return None, SOURCE_CHECKOUT, "run_manifest.json 不存在"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:                  # noqa: BLE001
        return None, SOURCE_CHECKOUT, f"run_manifest.json 解析失敗: {e}"
    if not isinstance(raw, dict):
        return None, SOURCE_CHECKOUT, (
            f"run_manifest.json 不是物件(是 {type(raw).__name__})")
    return raw, SOURCE_CHECKOUT, ""


def manifest_age_hours(now: dt.datetime, path: Path = MANIFEST, *, raw=None):
    """回 (age_hours, 讀到的日期字串)。檔案不存在或無法解析回 (None, 原因)。

    `raw` 給呼叫端傳**已經讀好**的 manifest(權威來源可能是 origin/main 的
    那一份,不是 checkout 這個檔)—— 判準不可以邊做邊換手上的證據。
    """
    if raw is None:
        if not path.exists():
            return None, "run_manifest.json 不存在"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            return None, f"run_manifest.json 解析失敗: {e}"
    stamp = str((raw or {}).get("date") or "").strip()
    if not stamp:
        return None, "run_manifest.json 沒有 date 欄位"
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            when = dt.datetime.strptime(stamp, fmt).replace(tzinfo=TPE)
        except ValueError:
            continue
        return (now - when).total_seconds() / 3600.0, stamp
    return None, f"run_manifest.json 的 date 無法解析: {stamp!r}"


def _too_old(now: dt.datetime, stamp: str, age_hours: float) -> bool:
    """這份 manifest 是不是**不屬於今天**(台北)。

    判準與 `morning_report.already_delivered_today` 同一個 —— 兩邊問的是
    同一件事,用兩個尺度只會在邊界互相打架。`WATCHDOG_MAX_AGE_HOURS`
    設了才回到舊的小時判準(逃生門)。
    """
    if MAX_AGE_HOURS:
        try:
            return age_hours > float(MAX_AGE_HOURS)
        except ValueError:
            pass
    return str(stamp or "")[:10] != now.strftime("%Y-%m-%d")


#: `delivery_state()` 的四種結果。
EVIDENCE_LEGACY_MISSING = "legacy_missing"    #: 真舊檔:當時還沒有這個欄位
EVIDENCE_CURRENT_MISSING = "current_missing"  #: 現行世代卻沒有 —— writer 壞了
EVIDENCE_INVALID = "invalid"                  #: 有,但型別不對
EVIDENCE_VALID = "valid"


def _receipt_note(now: dt.datetime) -> str:
    """判不動那條路要說的「信到底寄到了沒」——**只看收據**。

    Codex r1 P2:先前寫 `fresh_conclusion(now)`,而它讀不到收據時會**回退到
    manifest** —— 也就是回頭去解讀我上一行才剛宣稱「判不動」的那份檔,
    再把結論標成「收據說」。既解讀了不該解讀的東西,也說了一句假話。
    收據沒有 `manifest_schema`,它的形狀是獨立且穩定的契約,所以只有它
    在這條路上還算數。
    """
    v = _fresh_verdict(now, (FRESH_RECEIPT_ENV,)).get("text", "")
    return f" 收據說:{v}" if v else " 收據也讀不到(它是獨立的一份,不受影響)。"


def _rq_manifest_schema() -> int:
    """**這版程式**認得的 manifest 世代(判準只有一份,在 `run_manifest`)。"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from run_manifest import MANIFEST_SCHEMA
    return int(MANIFEST_SCHEMA)


def _rq_delivery_outcome(dv) -> str:
    """`delivery` 的**終局狀態** —— 判準本體在 `run_quality`,這裡只是轉接。

    r8 外審:先前每個 consumer 各自把 `success` 與 `skipped_reason` 排成
    自己的順序,於是同一份 state 在看門狗主流程與 `fresh_conclusion()`
    說**不同的話**。收斂成一個狀態機之後,順序不再是誰寫的問題。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import run_quality as _rq
    return _rq.delivery_outcome(dv)


def delivery_state(path: Path = MANIFEST, *, raw=None):
    """manifest 裡的寄送結果 → `(狀態, delivery dict)`。

    2026-09-01 r7 外審:先前**三種狀態壓成一個 `{}`** ——
    真舊檔沒有這個欄位、現行世代的 writer 沒寫出來、欄位型別壞掉,
    全部被解讀成「舊格式,正常」。而看門狗存在的理由正是
    「**有跑過 ≠ 有成功寄到**」:證據不見了或壞掉,恰恰是最該吵的時候,
    卻被當成最安靜的那一種。

    `manifest_schema` 已經正式到 v2,現行 writer 的 manifest 再缺
    `delivery`,已經不能叫 legacy。
    """
    if raw is None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) or {}
        except Exception:                   # noqa: BLE001 - 讀不到就當沒證據
            return EVIDENCE_LEGACY_MISSING, {}
    if not isinstance(raw, dict):
        return EVIDENCE_INVALID, {}
    # **先看寄送證據本身**(r7 外審第三輪):`manifest_schema` 壞掉**不會**
    # 讓一個明確的 `success: true` 失效。先前我把 schema 檢查排在前面,
    # 於是「版本壞掉但確實寄出了」被判成「沒寄到」(rc=1)——
    # 而 rc=1 會觸發自動補寄:**把漏報換成了重複寄信**,那是收不回來的
    # 那一邊。版本壞掉是品質缺陷,由 `run_quality` 報(rc=2),
    # 不是由看門狗宣稱沒寄到。
    if "delivery" in raw:
        d = raw["delivery"]
        if not isinstance(d, dict):
            return EVIDENCE_INVALID, {}
        return EVIDENCE_VALID, d
    # 到這裡才需要問「這份檔有沒有義務寫出 delivery」。
    # **key 在不在要問 key**(`run_quality` 已經確立過同一條:欄位缺席才是
    # 舊檔,存在但無效是**壞掉**)。先前用 `.get()` 的回傳值判,於是
    # `manifest_schema: null / "2" / false` 全都被當成「真舊檔」——
    # 版本資訊壞掉的檔反而拿到最寬鬆的待遇。
    if "manifest_schema" not in raw:
        # **豁免要有截止日**(r8 外審):只看 key 在不在,等於一個永遠不會
        # 到期的 legacy 豁免 —— 而上面已經確認這份 manifest 是**今天**的。
        # 截止日由 `run_quality` 擁有(判準只有一份)。
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import run_quality as _rq
        day = _rq._sla_business_day(raw.get("date"))
        if day is not None and day >= _rq.MANIFEST_SCHEMA_REQUIRED_FROM:
            return EVIDENCE_INVALID, {}     # 這麼新的檔不可能是舊格式
        return EVIDENCE_LEGACY_MISSING, {}  # 真舊檔:當時還沒有世代標記
    schema = raw["manifest_schema"]
    if (isinstance(schema, bool) or not isinstance(schema, int)
            or schema < 1):
        return EVIDENCE_INVALID, {}         # 版本壞掉**又**沒有寄送證據
    return EVIDENCE_CURRENT_MISSING, {}


def quality_findings(path: Path = MANIFEST, *, raw=None) -> list:
    """今天這一班的品質判準(判準本體在 `run_quality`)。"""
    if raw is None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) or {}
        except Exception:
            return []
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import run_quality as _rq
    return _rq.assess(raw)


def main() -> int:
    now = dt.datetime.now(TPE)
    if not in_judgement_window(now):
        print(f"[watchdog] {_too_early_note(now)}", file=sys.stderr)
        return RC_OK
    rc = _assess(now)
    if rc != RC_NOT_DELIVERED:
        return rc
    # **四件事要基於同一份事實**(r15 外審):rc、告警文字、紅綠、補寄。
    # `rescue_decision()` 早就會看 origin/main 當下的**收據**,而收據是
    # 獨立 push 的(`publish_receipt_from_remote_base()`,2026-08-27)——
    # 整批 state 沒推上去的日子它仍然在。手上的 manifest 說「今天沒有結論」
    # 而收據說「已經寄出去了」時,正確的話是「跑起來了但 state 沒跟上」,
    # 不是「今天的晨報可能沒有跑起來」。後者會寄一封宣告假事故的信,
    # 而補寄那一步早就(正確地)決定不補 —— 兩邊對同一份 state 說不同的話。
    fresh = _fresh_verdict(now)
    if not fresh:
        return rc
    outcome, verdict = fresh["outcome"], fresh["text"]
    producer = fresh["run_id"]
    gap = _state_gap_kind(outcome, fresh["delivery"])
    # 上面那幾行「異常……可能整個沒有跑起來」已經印出去了,而告警信會把
    # 整段 stderr 帶上 —— 所以這裡要**明講它不成立**,否則收信的人先讀到的
    # 是一句被推翻的話。
    settled = ("信已經寄達" if outcome == "delivered"
               else "**這一班**正常決定不寄")
    # **收據早於整批 state 是設計,不是故障**(r16 外審 + Codex deep 同時指到)。
    # `publish_receipt_from_remote_base()` 在 SMTP 成功的當下就獨立 push,
    # 而整批 state 要等這一班跑完剩下的工作、過 schema 契約、品質自評,
    # 才在最後一步 commit/push(`morning-report-b.yml` 的
    # 「發佈 state(契約通過後才 push)」)。所以
    # 「收據是今天的、manifest 還不是」是**正常的中間狀態**,只有在那一班
    # 已經結束之後才是缺陷。這裡沿用既有的那把尺:有人在跑就不插隊。
    if _receipt_producer_still_running(producer):
        print(f"[watchdog] **更正上面那句**:{verdict},而且**寫下那份收據的"
          f"那一班**(run {producer or '?'})還在跑 —— "
              f"{settled},state 還沒寫完。這不是事故,不必告警。",
              file=sys.stderr)
        return RC_OK
    _gha_output("state_gap", gap)
    print(f"[watchdog] **更正上面那句**:{verdict} —— {settled},"
          "所以這不是「今天沒有信」,而是「這一班已經結束、state 卻沒有落地」。"
          "收據是獨立 push 的(`publish_receipt_from_remote_base()`),"
          "整批 state 沒推上去時它仍然會在。",
          file=sys.stderr)
    return RC_QUALITY_DEFECT


#: `state_gap` 的三種值 —— 告警信靠它決定要說什麼。
#: **`skipped` 是關於「這一班」的,不是關於「今天」的**(Codex deep 第三輪):
#: 手動觸發**豁免**同日冪等(`already_delivered_today`:「只擋排程」),
#: 所以「稍早寄過、後來一班手動跑、沒有新內容於是刻意不寄」是合法的一天。
#: 那天的收據會是 `skipped_reason=…` **而且** `first_delivered_at=稍早`。
GAP_DELIVERED = "delivered"
GAP_SKIPPED = "skipped"
GAP_SKIPPED_AFTER_DELIVERY = "skipped_after_delivery"
#: 第四種:**刻意不寄的日子,控制面有問題**(全案審查 DL-4)。
#: `_control_plane_exit` 直接回 2,而 `main()` 對 `rc != RC_NOT_DELIVERED`
#: 立刻 return —— `state_gap` 從來沒被寫過,於是告警落到預設那條路,
#: 主旨與內文都說「晨報跑起來也寄出去了」,而那天根本沒有信。
#: 它與其他三種的差別:**這裡沒有宣稱 state 掉了**,只宣稱這一班刻意不寄。
GAP_SKIPPED_CONTROL_PLANE = "skipped_control_plane"


def _state_gap_kind(outcome: str, delivery: dict) -> str:
    """這個 state gap 要用哪一種說法。

    注意 `GAP_SKIPPED` 能宣稱的只有「**收據上沒有**今天的
    `first_delivered_at`」—— 那個欄位讀不動又救不回來時本來就會留空
    (`morning_report._day_first_delivery` 的既有契約),所以它不是
    「今天沒有人寄過信」的證明。信裡的措辭要跟著這個界線。
    """
    if outcome != "intentionally_skipped":
        return GAP_DELIVERED
    if str((delivery or {}).get("first_delivered_at") or "").strip():
        return GAP_SKIPPED_AFTER_DELIVERY
    return GAP_SKIPPED


def _receipt_producer_still_running(run_id, get_json=None) -> bool:
    """**寫下這份收據的那一班**還在跑嗎。查不出來一律回 False。

    Codex deep 第二輪:先前問的是「今天**有沒有任何**晨報 run 在跑」——
    而多個排程班本來就是常態(05:07 / 05:52 / 06:42)。收據那一班已經
    結束、state 真的沒落地,只要補漏跑還在排隊,整個告警就被靜音了。
    補漏跑看到「今天已寄過」會空轉結束,它**不會**去補寫那份 manifest,
    所以「有別的 run 在跑」對這個問題根本不是答案。

    方向刻意與補寄相反:補寄「不知道就不寄」(多寄一封收不回來);
    這裡「不知道就照樣說出來」—— 少報一次 state 沒落地,沒有人會知道。
    """
    if not run_id:
        return False                        # 沒有 run id 就沒有「還在跑」的證據
    return _run_status(run_id,
                       get_json or _default_get_json()) not in ("", "completed")


def _assess(now: dt.datetime) -> int:
    """看門狗的本體判準 —— 只讀**一次**權威 manifest。"""
    # `MANIFEST` 明寫出來:預設引數在 `def` 當下就綁死,
    # 測試換掉模組層的路徑時打不到它(而那正是測試唯一的注入點)。
    raw, source, why = authoritative_manifest(now, MANIFEST)
    if raw is None:
        print(f"[watchdog] 異常:{why}", file=sys.stderr)
        return RC_NOT_DELIVERED
    if source == SOURCE_FRESH:
        print("[watchdog] 判準用的是 origin/main 當下的 manifest —— "
              "checkout 是排程事件建立當時的快照")
    # **資料的版本要與判準的版本對得上**(r19 外審 P2-high)。比我新的
    # schema 表示這份 state 是由**還沒 checkout 到的那版程式**寫的:
    # 欄位語意可能已經改了,舊判準讀出來的每一個結論都沒有契約保證。
    _schema = raw.get("manifest_schema")
    if (isinstance(_schema, int) and not isinstance(_schema, bool)
            and _schema > _rq_manifest_schema()):
        print(f"[watchdog] **判不動**:manifest_schema={_schema} 比這版判準"
              f"認得的 {_rq_manifest_schema()} 新 —— checkout 是排程事件建立"
              "當時的 commit,而 state 是 origin/main 當下的。今天的品質判斷"
              "一律不作數,也不自動補寄(不知道的時候不寄)。"
              + _receipt_note(now),
              file=sys.stderr)
        return RC_VALIDATOR_TOO_OLD
    age, info = manifest_age_hours(now, raw=raw)
    if age is None:
        print(f"[watchdog] 異常:{info}", file=sys.stderr)
        return RC_NOT_DELIVERED
    if _too_old(now, info, age):
        print(f"[watchdog] 異常:最後一次執行是 {info}"
              f"({age:.1f} 小時前)——今天的晨報可能整個沒有跑起來",
              file=sys.stderr)
        return RC_NOT_DELIVERED
    # 批#73(第七輪 P2-2):**「有跑過」不等於「有寄到」。**
    # 只看時間戳的話,這些情境會被誤判成正常:
    #   - 05:30 手動跑過、06:00 正式排程在 pending 被擠掉 → 07:30 時 age < 3h
    #   - manifest 更新了,但在寄信那一步失敗
    # 而看門狗存在的理由正是後者。
    evidence, delivery = delivery_state(raw=raw)
    if evidence == EVIDENCE_LEGACY_MISSING:
        # 真舊格式 manifest 沒有這個欄位。**不當成異常**——那會在部署當天
        # 產生一次確定的假警報,而假警報會訓練人忽略告警。
        print(f"[watchdog] 正常(舊格式 manifest,無寄送欄位):{info}"
              f"({age:.1f} 小時前)")
        return _quality_exit(info, raw=raw)
    if evidence == EVIDENCE_CURRENT_MISSING:
        print(f"[watchdog] 異常:{info} 的 manifest 有世代標記卻**沒有寄送"
              "欄位** —— 這不是舊檔,是 writer 沒寫出來,"
              "今天有沒有寄到查不出來", file=sys.stderr)
        return RC_NOT_DELIVERED
    if evidence == EVIDENCE_INVALID:
        print(f"[watchdog] 異常:{info} 的寄送紀錄型別壞掉 —— "
              "今天有沒有寄到查不出來", file=sys.stderr)
        return RC_NOT_DELIVERED
    # **一個狀態機,不是幾個 if**(r8 外審):`success` 與 `skipped_reason`
    # 的排列順序先前各處不同,同一份 state 在這裡與 `fresh_conclusion()`
    # 說不同的話。矛盾的組合(同時宣稱寄出與刻意不寄)現在會被拒絕。
    _outcome = _rq_delivery_outcome(delivery)
    if _outcome == "invalid":
        print(f"[watchdog] 異常:{info} 的寄送紀錄自相矛盾或型別壞掉"
              f"(success={delivery.get('success')!r}、"
              f"skipped_reason={delivery.get('skipped_reason')!r}) —— "
              "今天有沒有寄到查不出來", file=sys.stderr)
        return RC_NOT_DELIVERED
    if _outcome == "intentionally_skipped":
        # 刻意不寄(週日無新內容)。批#69 r2 才剛修掉同型的假警報。
        # **但控制面的缺陷仍然要驗**(r8 外審):先前這裡直接 `return 0`,
        # 於是 schema 壞掉之類的問題在「刻意不寄」的日子完全無聲 ——
        # 而 workflow 的品質自評只在 `run_outcome == delivered` 時跑,
        # 那條路也補不到。信的內容不必驗(今天本來就沒有信)。
        print(f"[watchdog] 正常:{info} 刻意未寄信"
              f"({delivery.get('skipped_reason')})")
        return _control_plane_exit(info, raw=raw,
                                   gap=GAP_SKIPPED_CONTROL_PLANE)
    if _outcome != "delivered":
        print(f"[watchdog] 異常:{info} 有執行但**沒有成功寄出**"
              f"(狀態={_outcome}、attempted={delivery.get('attempted')}、"
              f"run_kind={delivery.get('run_kind')})", file=sys.stderr)
        return RC_NOT_DELIVERED
    print(f"[watchdog] 正常:{info} 已寄出({age:.1f} 小時前、"
          f"run_kind={delivery.get('run_kind')})")
    return _quality_exit(info, raw=raw)


#: 自動補寄的開關(repo variable 可關)。預設開 —— 使用者 2026-08-28 定案。
AUTO_RESCUE = (os.environ.get("WATCHDOG_AUTO_RESCUE", "1").strip()
               not in ("0", "false", "no", ""))


def fresh_conclusion(now: dt.datetime) -> str:
    """`_fresh_verdict()` 的人話那一份(`rescue_decision` 吃這個字串)。"""
    return _fresh_verdict(now).get("text", "")


def _fresh_verdict(now: dt.datetime, sources=None) -> dict:
    """origin/main **當下**說今天有結論了嗎(沒有回空字串)。

    排程觸發的 checkout 檢出的是**排程事件建立當時**的 commit —— 主班在
    那之後才寄成功的話,checkout 裡的 manifest 看不到,於是誤判「今天沒寄」
    而去補寄(r9 外審 P1)。這裡讀 workflow 在 job 內 fetch 出來的那兩份
    (檔案路徑由環境變數傳),Python 不自己跑 git:測試就不會碰網路。

    r15:主流程現在也吃同一份新鮮證據(`authoritative_manifest()` 走
    manifest;這一支多看**收據** —— 收據是獨立 push 的,整批 state 沒推
    上去的日子只有它會是今天的)。rc / 告警 / 紅綠 / 補寄同一份事實。
    """
    for env in (sources or (FRESH_RECEIPT_ENV, FRESH_MANIFEST_ENV)):
        data = _read_fresh_json(env)
        if data is None or not _is_today(data, now):
            continue
        d = data.get("delivery")
        if not isinstance(d, dict):
            continue
        # 同一個狀態機 —— 這裡與看門狗主流程不可以對同一份 state 說不同的話。
        _o = _rq_delivery_outcome(d)
        if _o == "delivered":
            return {"outcome": _o, "delivery": d,
                    "run_id": str(data.get("github_run_id") or ""),
                    "text": ("origin/main 說今天已寄出"
                             f"({d.get('run_kind') or '?'})")}
        if _o == "intentionally_skipped":
            return {"outcome": _o, "delivery": d,
                    "run_id": str(data.get("github_run_id") or ""),
                    "text": ("origin/main 說今天刻意不寄"
                             f"({d['skipped_reason']})")}
    return {}


def morning_runs_active_today(now: dt.datetime, get_json) -> int:
    """今天(台北)還在排隊/執行中的晨報 run 有幾個。讀不到回 **-1**。

    **check-time ≠ execution-time**(r9 外審):主班還在跑的時候 manifest
    當然是舊的,看門狗若只看 manifest 就會判「沒寄」而去補 —— 而補寄班
    排在主班後面,等它執行時主班早就寄成功了。有人在跑就不要插隊。
    """
    try:
        data = get_json(
            GITHUB_API_REPO
            + "/actions/workflows/morning-report-b.yml/runs?per_page=20")
        today = now.strftime("%Y-%m-%d")
        n = 0
        for r in (data or {}).get("workflow_runs") or []:
            if str(r.get("status") or "") not in ("queued", "in_progress",
                                                  "waiting", "requested",
                                                  "pending"):
                continue
            stamp = str(r.get("created_at") or "")
            if not stamp:
                continue
            when = dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=dt.timezone.utc).astimezone(TPE)
            if when.strftime("%Y-%m-%d") == today:
                n += 1
        return n
    except Exception as e:                  # noqa: BLE001
        print(f"[watchdog] 查不出今天在跑的晨報({type(e).__name__})",
              file=sys.stderr)
        return -1


def rescue_decision(rc: int, dispatch_runs_today: int, *,
                    active_runs: int, fresh_verdict: str,
                    enabled: bool = True) -> tuple:
    """要不要自動補寄?回 `(要不要, 理由)`。**純函式,判準在這裡。**

    2026-08-28:GitHub 連四個排程觸發點沒有建立 run(看門狗自己也一起
    沒跑),使用者早上發現沒信、由人工補寄。這一支把那個動作自動化。
    **它會主動寄信給收件人,所以判準一律取保守的那一邊:**

      * 只在 `rc == 1`(今天沒跑起來 / 沒寄成功)才補。`rc == 2` 是
        「寄到了但品質差」—— 信已經在收件匣裡,再寄一封是打擾不是修復。
        `rc == 0` 更不用說。
      * **一天最多補一次**:判準是「今天已經有 workflow_dispatch 的
        run 了嗎」(可觀察的事實,不必另外存狀態)。已經補過卻仍然沒信,
        那就不是排程漏跑,再補一次也不會好 —— 留給人看。
        使用者自己手動補過的那一天同樣不再自動補,理由相同。
      * 開關關掉就不補(逃生門)。

    **補寄不取代告警**:兩件事都要做,而且告警要說有沒有補成功。
    無聲的自動修復會讓「排程壞了」這件事永遠沒有人知道。
    """
    if not enabled:
        return False, "自動補寄已關閉(WATCHDOG_AUTO_RESCUE)"
    # **新鮮證據優先於 checkout**(r9 外審 P1):checkout 是排程事件建立
    # 當時的快照,主班在那之後寄成功的話,rc 會是 1 而信其實已經到了。
    if fresh_verdict:
        return False, fresh_verdict
    # **有人在跑就不要插隊**:主班還在跑時 manifest 當然是舊的,而補寄班
    # 排在它後面 —— 等補寄班執行時主班早就寄成功了。查不出來也不補。
    if active_runs != 0:
        return False, ("查不出今天有沒有晨報在跑 —— 不知道的時候不寄"
                       if active_runs < 0 else
                       f"今天還有 {active_runs} 個晨報 run 在排隊/執行中")
    if rc != 1:
        return False, ("今天的信已經寄出(品質另計)" if rc == 2 else "一切正常")
    # **只有「確定是 0」才補**。第一版寫 `> 0`,於是查不出來的 `-1` 一路
    # 放行 —— 而上面那段 docstring 說的是「查不出來就不補」。宣稱與實作
    # 差的那一層,正好是這個能力最危險的地方(不知道的時候多寄一封)。
    if dispatch_runs_today != 0:
        if dispatch_runs_today < 0:
            return False, "查不出今天補寄過幾次 —— 不知道的時候不寄"
        return False, (f"今天已經有 {dispatch_runs_today} 次手動/補寄觸發 —— "
                       "再補一次也不會好,留給人判斷")
    return True, "今天沒有寄成功、也還沒有補寄過"


def dispatch_runs_today(now: dt.datetime, get_json) -> int:
    """今天(台北)已經有幾次 `workflow_dispatch` 的晨報 run。

    `get_json(url)` 由呼叫端注入 —— 測試不碰網路。讀不到就回 **-1**
    (呼叫端據此**不補**:查不出來就是不知道,而「不知道」時多寄一封
    的代價比少寄一封高)。
    """
    try:
        data = get_json(
            GITHUB_API_REPO
            + "/actions/workflows/morning-report-b.yml/runs"
            "?event=workflow_dispatch&per_page=20")
        today = now.strftime("%Y-%m-%d")
        n = 0
        for r in (data or {}).get("workflow_runs") or []:
            stamp = str(r.get("created_at") or "")
            if not stamp:
                continue
            when = dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=dt.timezone.utc).astimezone(TPE)
            if when.strftime("%Y-%m-%d") == today:
                n += 1
        return n
    except Exception as e:                  # noqa: BLE001
        print(f"[watchdog] 查不出今天的補寄次數({type(e).__name__})",
              file=sys.stderr)
        return -1


#: 看門狗的退出碼 —— **四階,不是三階**(2026-09-02 r10 外審,自然重現)。
#:
#:   0  今天的信寄到了,而且判準沒話說
#:   1  今天沒有信 → 補寄 + 告警 + 紅
#:   2  信寄到了,但有**缺陷**(程式或接線壞了)→ 告警 + 紅
#:   3  信寄到了,只有**降級**(讀者少拿到東西,可能是外部因素)
#:      → **不重複告警、不染紅**。這一階的前提是「主班收尾時已經寄過
#:      同一封了」,而那只在**寄成功**的日子成立(品質自評的條件是
#:      `run_outcome == 'delivered'`)—— 所以 rc=3 只給 `_quality_exit()`,
#:      刻意不寄那條路一律回 2(見 `_control_plane_exit`)。
#:
#: 9/2 的實況:`recap_not_previous_session`(degraded,而且是**前一天**
#: Luna 落 legacy 的合理後果)讓看門狗 09:27 又寄了一封與主班 07:42
#: **完全相同**的品質信,並把 Actions 上的看門狗染成紅色 —— 而今天
#: 07:37 準時寄達、SLA 過、特化路徑過、state 契約過。
#: 紅色的 `Morning Report Watchdog` 很容易被讀成「今天出事了」。
RC_OK, RC_NOT_DELIVERED, RC_QUALITY_DEFECT, RC_QUALITY_DEGRADED = 0, 1, 2, 3
#:   4  只有降級,**而且主班那封品質信沒有送成**(或查不出來)
#:      → 由看門狗補寄一次,但仍不算事故(不染紅)
RC_QUALITY_DEGRADED_UNSENT = 4
#:   5  有**缺陷**,但主班那封品質信**確認寄成了** → **不重複寄,但照樣染紅**
#:
#: 2026-09-03 自然重現:那天有 `luna_rejected`(defect),產出者 07:42 自評後
#: 寄了一封,看門狗 09:30 又寄了一封**內容完全相同**的。r11 立的原則是
#: 「去重要基於『收到了』,不是『應該收到了』」—— 但那套 ACK 機制先前只接在
#: 「只有降級」那條路(3/4),缺陷這條無條件再寄。
#: **紅不能一起拿掉**:缺陷本來就該在 Actions 上看得見,那與「要不要再寄一封
#: 同樣的信」是兩件事(rc=3 是「連紅都不必」,rc=5 是「紅要,信不必」)。
RC_QUALITY_DEFECT_ACKED = 5
#:   6  **手上這版判準比 state 舊** —— 今天的品質判斷一律不作數
#:
#: r19 外審 P2-high:排程觸發的 checkout 是排程事件建立當時的 commit,
#: 而 state 是從 `origin/main` 當下 fetch 的 —— 前面幾輪修好了「stale state」,
#: 卻造出「fresh data + stale interpreter」。schema 從 v1 bump 到 v2 就發生在
#: 這個 session 裡,不是理論情境。
#: `run_quality` 對這種情形只報一個 `degraded`,**然後繼續用舊判準解讀新資料**
#: —— log 誠實地寫著「不認得這個版本」,自動化卻照樣做決策。
#: 「不認得」既不是健康、也不是降級:它是**判不動**,而判不動時
#: 不可以自動補寄(不知道的時候多寄一封是收不回來的那一邊)。
RC_VALIDATOR_TOO_OLD = 6
#:   7  **看門狗自己壞了** —— 今天的狀態不明(不是「今天沒寄到」)
#:
#: 全案審查 2026-09-03 DL-1:`main()` 與 `_assess()` 都沒有 try,而它們讀的是
#: 上游寫的 manifest —— 任何一格型別不對(`llm.luna_problems` 是 dict 時
#: `problems[:3]` TypeError)或 `run_quality` import 失敗,Python 就以
#: **退出碼 1** 結束。而 1 是 `RC_NOT_DELIVERED`:workflow 會寄「今天的晨報
#: 可能沒有跑起來」給**主收件人**、染紅、並啟動補寄判定 —— 信其實可能已經
#: 寄達。假事故訓練人忽略告警,而這正好發生在「state 壞掉」這個看門狗最該
#: 說清楚的情境。產出端 `assert_run_quality.py` 早就用 `assessed` 完成標記把
#: 「判準自己崩了」與「判準指出 defect」分開,這一端沒有等價機制。
#: 7 走**品質信箱**(維運訊號)、染紅、**不補寄**(判不動時多寄一封收不回來,
#: 與 rc=6 同一條原則)。
RC_WATCHDOG_BROKEN = 7


#: 主班那封品質信的三態 —— **「還沒跑完」不是「沒送成」**。
ACK_SENT, ACK_PENDING, ACK_UNSENT = "sent", "pending", "unsent"
#: **「我等不下去了」不是「它確定不會寄」**(r13 外審):耐心用完是
#: 看門狗自己的預算,不是關於 producer 的事實。補寄政策與 `unsent` 相同
#: (漏一封比重複一封糟),但訊息要說得出差別。
ACK_UNKNOWN = "unknown"


def producer_alert_state(run_id, get_json) -> str:
    """主班那一次執行的品質告警 job 現在是什麼狀態。

    r12 外審:先前回布林 —— `queued` / `in_progress` 都被算成「沒送成」。
    而 `alert-on-quality` 依賴 `send-report`,兩者之間天生有幾秒的空窗:
    9/2 的實際時間是 `send-report` 07:42:29 完成、alert job 07:42:30 建立、
    07:42:37 寄完。看門狗若在那幾秒之間查到,就會判「沒送成」而補一封,
    然後主班自己也寄成功 —— **剛修掉的重複告警在 unlucky timing 下回來**。

    查不到(網路/API 出錯)也算 `pending`:那是可以重試的狀態,
    不是「確定沒送成」。
    """
    if not run_id:
        return ACK_UNSENT
    try:
        data = get_json(
            GITHUB_API_REPO
            + f"/actions/runs/{run_id}/jobs?per_page=30")
    except Exception:                       # noqa: BLE001 - 可重試
        return ACK_PENDING
    jobs = (data or {}).get("jobs") or []
    if not jobs:
        return ACK_PENDING                  # 連 job 清單都還沒出來
    for job in jobs:
        if str(job.get("name") or "") != "alert-on-quality":
            continue
        if str(job.get("status") or "") != "completed":
            return ACK_PENDING              # 還在排隊或執行中
        return (ACK_SENT if job.get("conclusion") == "success"
                else ACK_UNSENT)
    # **那個 job 還沒出現 ≠ 它不會出現**(r12 外審第二輪):jobs 清單
    # 證明不了「整個 workflow run 已經結束」—— 9/2 的實際空窗正是
    # `send-report` 07:42:29 完成、alert job 07:42:30 才被建立。
    # 先前在「目前的 job 都 completed」時直接回 UNSENT,等於把那一秒
    # 判成「不會有告警了」而立刻補寄。缺席一律 pending,交給有界重試;
    # 重試耗盡才當成沒送成。
    # r13:要斷定 `unsent`,得問**整個 run 的終局狀態** —— jobs 清單
    # 答不出這件事。run 已 completed → alert job 確定不會再出現。
    return (ACK_UNSENT if _run_is_terminal(run_id, get_json)
            else ACK_PENDING)


def _run_status(run_id, get_json) -> str:
    """那一次 workflow run 現在的狀態;**查不到回空字串**(= 不知道)。

    「還在跑」與「查不出來」是兩件事,而它們的處置相反:ACK 那條路
    不知道就當「還沒完」(不敢說 unsent),state gap 那條路不知道就
    照樣說出來(少報一次沒有人會知道)。壓成一個布林值的話,
    兩邊只能共用一個方向。
    """
    try:
        run = get_json(
            GITHUB_API_REPO
            + f"/actions/runs/{run_id}")
    except Exception:                       # noqa: BLE001 - 查不到 = 不知道
        return ""
    return str((run or {}).get("status") or "")


def _run_is_terminal(run_id, get_json) -> bool:
    """那一次 workflow run 走完了嗎(查不到就當「還沒」)。"""
    return _run_status(run_id, get_json) == "completed"


def producer_alert_state_after_retry(run_id, get_json, *, sleep=None,
                                     tries: int = 3, wait: float = 20.0) -> str:
    """主班那封品質信的**終局**四態 —— pending 時做有界重試。

    回 `ACK_SENT` / `ACK_UNSENT` / `ACK_UNKNOWN`(不會回 `ACK_PENDING`:
    那是還沒問完的中間態,耐心用完就變 `ACK_UNKNOWN`)。

    r16 外審:先前叫 `producer_alert_delivered(...) -> bool`,而它回的是
    **字串**。現有 caller 寫的是 `ack == ACK_SENT` 所以是安全的,但下一個
    照 annotation 寫 `if producer_alert_delivered(...)` 的人會拿到
    `"unsent"` / `"unknown"` / `"pending"` —— **全部都是 truthy**。
    那正是這個 repo 修過好幾次的 `success="false"` 同族缺陷。

    一直 pending 到最後仍回 `False`(補寄)。權衡:重複一封 vs 漏一封 ——
    後者是「判準說的話沒有人收到」,比較糟。而 rc=4 的信本來就說明
    「主班那封查不到成功紀錄」,涵蓋這種情形。
    """
    if sleep is None:
        import time
        sleep = time.sleep
    for i in range(max(1, tries)):
        state = producer_alert_state(run_id, get_json)
        if state != ACK_PENDING:
            return state
        if i < tries - 1:
            sleep(wait)
    # 耐心用完 —— 那是看門狗的預算,不是 producer 的事實。
    return ACK_UNKNOWN


def _gha_output(key: str, value: str) -> None:
    """寫一個 GitHub Actions step output(非 Actions 環境 no-op)。"""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}" + chr(10))
    except OSError as e:                    # 觀測性失敗不得影響告警
        print(f"[watchdog] step output 寫入失敗: {e}", file=sys.stderr)


def _manifest_run_id(raw=None) -> str:
    """本班 manifest 記下的 GitHub run id(讀不到回空字串)。

    **要用權威來源的那一份**:checkout 是舊快照,它的 run_id 是**昨天**那一班
    —— 拿它去查品質告警 job 的狀態,問的是錯的那一次執行。
    """
    if raw is None:
        try:
            raw = json.loads(MANIFEST.read_text(encoding="utf-8")) or {}
        except Exception:                   # noqa: BLE001
            return ""
    if not isinstance(raw, dict):
        return ""
    return str(raw.get("github_run_id") or "")


def _default_get_json():
    """看門狗查 Actions API 用的最小 GET(與 `rescue()` 同一套 header)。"""
    import urllib.request as _u

    def _get(url):
        req = _u.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}",
            "User-Agent": "morning-report-watchdog"})
        with _u.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    return _get


def _quality_exit(info: str, get_json=None, sleep=None, *, raw=None) -> int:
    """跑起來也寄到了 —— 再問一次「跑成了嗎」。

    **缺陷與降級要分開**:呼叫端要能分辨「今天沒有信」、「信寄到了但
    程式壞了」與「信寄到了、只是少了一段」—— 三者的緊急程度與該做的事
    都不同。而降級那一類**主班自己已經在收尾時寄過同一封信了**
    (品質自評的條件是 `run_outcome == 'delivered'`,今天寄成功就會跑),
    看門狗再寄一次只是同一件事說兩遍。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import run_quality as _rq
    findings = quality_findings(raw=raw)
    if not findings:
        return RC_OK
    defect = any(f.get("severity") == "defect" for f in findings)
    print(f"[watchdog] 品質{'異常' if defect else '降級'}({info}):" + chr(10)
          + _rq.summarize(findings), file=sys.stderr)
    # **去重要基於「收到了」,不是「應該收到了」**(r11 外審):
    # 主班的品質告警是獨立 job,寄失敗時它會紅,但看門狗不查就等於
    # 主動放棄第二條通知路 —— 而那正是它存在的理由。
    # r18(9/3 自然重現):這一段先前只服務「只有降級」那條路,缺陷那條在
    # 上面就 `return RC_QUALITY_DEFECT` 了 —— 於是有缺陷的日子必定收到兩封
    # 內容相同的信。查一次,兩條路共用結論。
    run_id = _manifest_run_id(raw)
    # **等待要能被注入**(r12 外審第三輪):這裡的 pending 重試預設是
    # 2×20 秒。目前測試不會慢,是因為 `conftest` 為了別的目的
    # (批#37 的退避)patch 了**全域** `time.sleep` —— 那是巧合的保護,
    # 不是明確的注入。conftest 哪天改了,這條路就會真的等 160 秒。
    ack = producer_alert_state_after_retry(
        run_id, get_json or _default_get_json(), sleep=sleep)
    if ack == ACK_SENT:
        if defect:
            # **紅要留著,信不必再寄一次。** 缺陷該在 Actions 上看得見,
            # 而「同一份判準說的話有沒有人收到」已經確認了。
            print("[watchdog] 有缺陷,但主班那封品質信**確認寄成了** —— "
                  "不重複寄信;這一班仍然染紅(缺陷要看得見)", file=sys.stderr)
            return RC_QUALITY_DEFECT_ACKED
        print("[watchdog] 只有降級,而且主班那封品質信**確認寄成了** —— "
              "不重複寄信、不把這一班染紅", file=sys.stderr)
        return RC_QUALITY_DEGRADED
    why = ("那一班已經結束、而品質告警沒有成功" if ack == ACK_UNSENT
           else "等到逾時仍查不出結果(可能還在跑)")
    # **第四態要傳到最醒目的那一層**(r14 外審):Python 這裡分得出
    # `unsent`(確定沒送成)與 `unknown`(我還不知道),但信件主旨對兩者
    # 說同一句「沒送成」—— 在 operator 最先看到的地方又合流了。
    _gha_output("ack_state", ack)
    if defect:
        print(f"[watchdog] 有缺陷,而且{why}"
              f"(run {run_id or '?'})—— 由看門狗寄一次", file=sys.stderr)
        return RC_QUALITY_DEFECT
    print(f"[watchdog] 只有降級,但{why}"
          f"(run {run_id or '?'})—— 補寄一次,但這不算事故",
          file=sys.stderr)
    return RC_QUALITY_DEGRADED_UNSENT


#: (r9 外審後改用 finding 自己宣告的 `domain`,不再從名字猜 ——
#:  實測 47 個 code 裡只有 7 個符合舊的前綴表,而 `fetch_plan_*` /
#:  `payload_*` / `phantom_refs` 這些內容類全都會被當成控制面。)


def _control_plane_exit(info: str, *, raw=None, gap: str = "") -> int:
    """**刻意不寄的日子也要驗控制面**(r8 外審)。

    先前這條路直接 `return 0`:於是 `manifest_schema` 壞掉之類的問題,
    在「今天不寄信」的日子完全無聲 —— 而 workflow 的品質自評只在
    `run_outcome == 'delivered'` 時跑,那條路也補不到。

    但**不能**直接跑完整判準:那裡面有一大類「信的內容夠不夠好」的
    判準,而今天本來就沒有信 —— 硬跑會製造假警報,
    而假警報會訓練人忽略告警(這個系統修過三次同型問題)。
    所以只留控制面的那些。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import run_quality as _rq
    findings = [f for f in quality_findings(raw=raw)
                if f.get("domain") != _rq.DOMAIN_CONTENT]
    if not findings:
        return RC_OK
    print(f"[watchdog] 控制面異常({info},今天刻意不寄信):" + chr(10)
          + _rq.summarize(findings), file=sys.stderr)
    # **rc=3 的前提在這條路上不成立**(r10 外審第二輪):3 的意思是
    # 「主班收尾時已經寄過同一封了,不必說第二遍」—— 而主班的品質自評
    # 條件是 `run_outcome == 'delivered'`,刻意不寄的日子**根本不跑**。
    # 在這裡回 3 就是把控制面的問題降成一行綠色的 job log,沒有人會知道。
    # 只要還留著控制面 finding(降級也算),就得告警並染紅。
    #
    # **告警要說得出「今天沒有信」**(全案審查 DL-4):這條路先前不寫
    # `state_gap`,而 `main()` 拿到非 1 的 rc 就直接 return —— 告警於是落到
    # 「信寄出了,但有段落沒跑成」那句,那天根本沒有信。
    if gap:
        _gha_output("state_gap", gap)
    return RC_QUALITY_DEFECT


def _rescue_cli() -> int:
    """`--rescue`:workflow 用的入口。**永遠回 0** —— 補寄失敗不得讓
    看門狗這個 job 變紅到蓋掉真正的告警;結果寫進 `GITHUB_OUTPUT`
    讓告警信帶上去。"""
    done, why = rescue(dt.datetime.now(TPE), 1)
    print(f"[watchdog] 自動補寄:{'已觸發' if done else '未觸發'} —— {why}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            label = "已自動觸發補寄" if done else "未補寄"
            fh.write("note=%s:%s\n" % (label, why))
    return 0




def rescue(now: dt.datetime, rc: int, *, get_json=None, post=None) -> tuple:
    """判斷 + 執行補寄。回 `(有沒有補, 一句話說明)`;**永不拋**。

    看門狗的本業是告警,補寄失敗不得把告警一起弄死。
    """
    if get_json is None or post is None:
        import urllib.request as _u

        def _req(url, data=None):
            req = _u.Request(
                url, data=data,
                headers={"Accept": "application/vnd.github+json",
                         "Authorization":
                             f"Bearer {os.environ.get('GITHUB_TOKEN', '')}",
                         "Content-Type": "application/json",
                         "User-Agent": "morning-report-watchdog"},
                method="POST" if data is not None else "GET")
            with _u.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"{}") if data is None else True
        get_json = get_json or (lambda url: _req(url))
        post = post or (lambda url, body: _req(url, json.dumps(body).encode()))
    # **先問一次不需要網路的部分**。用 `0`(唯一可能回 True 的計數)去問:
    # 它都說不補的話,任何計數都不會補 —— 判準單調,所以這個提前退出
    # 不可能與下面那次的結論相反(判準仍然只有 `rescue_decision` 一份)。
    if not in_judgement_window(now):
        return False, _too_early_note(now)
    fresh = fresh_conclusion(now)
    pre = rescue_decision(rc, 0, active_runs=0, fresh_verdict=fresh,
                          enabled=AUTO_RESCUE)
    if not pre[0]:
        return False, pre[1]
    try:
        go, why = rescue_decision(
            rc, dispatch_runs_today(now, get_json),
            active_runs=morning_runs_active_today(now, get_json),
            fresh_verdict=fresh, enabled=AUTO_RESCUE)
        if not go:
            return False, why
        # **標記成補寄**:晨報那端據此套用同日冪等(執行當下再判一次)。
        # 沒有這個標記的 `workflow_dispatch` 是使用者的人工救援,不受擋。
        post(GITHUB_API_REPO
             + "/actions/workflows/morning-report-b.yml/dispatches",
             {"ref": "main", "inputs": {"rescue": "true"}})
        return True, "已自動觸發補寄(workflow_dispatch)"
    except Exception as e:                  # noqa: BLE001
        return False, f"自動補寄失敗({type(e).__name__})—— 需要人工補寄"


# **`__main__` 一定要在最後**(r1 外審 P1):`rescue()` 原本被 append 到
# 檔案尾端、在這個區塊之後 —— `python tools/report_watchdog.py --rescue`
# 執行到這裡時它還沒定義,`NameError` 當場炸掉。而 8 條測試全綠,
# 因為它們是 `import` 模組(定義全跑完)再直接呼叫函式,
# **從來沒有走過生產真正用的那個入口**。
if __name__ == "__main__":
    # **看門狗自己崩潰不可以冒充「今天沒寄到」**(全案審查 DL-1):
    # 未捕捉的例外讓 Python 回 1,而 1 = `RC_NOT_DELIVERED`。
    # `SystemExit` 是 `BaseException` 不是 `Exception`,所以正常的
    # `sys.exit(rc)` 不會被這裡攔下來。
    try:
        sys.exit(_rescue_cli() if "--rescue" in sys.argv[1:] else main())
    except Exception:
        import traceback
        # GitHub 的 `::error` 讓它在 job 摘要就看得到,不用翻 log。
        print("::error title=看門狗自己壞了::"
              "本班沒有下任何投遞/品質結論,rc=7", file=sys.stderr)
        traceback.print_exc()
        sys.exit(RC_WATCHDOG_BROKEN)
