# -*- coding: utf-8 -*-
"""**主模組尺寸凍結**(第七輪 P2-4)。

## 為什麼是「凍結」而不是「抽出」
第七輪建議抽出 `top5_ledger.py` / `forecast_ledger.py` / `corporate_actions.py`
等模組。我用 repo 自己的稽核工具實測過:

```
$ python tools/refactor_audit.py group exdiv_events_in_window exdiv_coverage_ok \
      load_exdiv_history update_exdiv_history _roc_to_iso
  BLOCK  load_exdiv_history:   state=['EXDIV_HISTORY_FILE'] unknown=['ExdivHistoryUnreadable']
  BLOCK  update_exdiv_history: state=['EXDIV_HISTORY_FILE']
```

`update_top5_ledger` / `update_forecast_ledger` 同樣是 BLOCK(碰 `FORECAST_LEDGER_FILE`
與 `_atomic_write_text`,而前者被測試 monkeypatch)。工具建議「可搬」的群組
全部只有 8–9 行。也就是說**依 repo 自己的規約(「判 BLOCK 的絕不搬」),
實質抽取做不到** —— 除非先改動測試隔離的做法,而那個風險遠大於收益。

所以做 P2-4 的另一半:**擋住繼續膨脹**。這比一次性抽取更貼近問題本身
(檔案是一批一批長大的,不是一次長成的)。

## 這條測試怎麼運作
上限是**棘輪**:只能降不能升。要新增超過上限的業務邏輯時,得先把等量的東西
搬出去或刪掉,而不是順手調高數字。調高上限本身是一個需要在 commit 裡說明的動作,
而不是無聲的漂移。

刻意用行數而非函式數:行數是「讀這個檔的人要承受多少」的直接代理,
而函式數會被「把一個大函式拆成三個仍然留在原檔」蒙混過去。
"""
from pathlib import Path

import pytest

#: 主模組行數上限。**只能降不能升。**
#: 2026-07-31 基準:21,797 行(第七輪期間從 20,572 行成長 1,225 行 ——
#: 那些是批#66–#77 的修正與註解,大多是必要的,但趨勢必須被擋住)。
#: 留少量緩衝給進行中的修正,不留給新功能。
#:
#: 2026-07-30 批#82 調高至 22,400(現況 22,212)。**調高前依規定用工具判定過:**
#: ```
#: $ python tools/refactor_audit.py group fetch_trading_halts _record_corpact_span #:       load_corporate_actions update_corporate_actions halts_in_window fetch_delisted_codes
#:   BLOCK  fetch_trading_halts:      net/io=['_http_get']
#:   BLOCK  _record_corpact_span:     state=['_RUN_MANIFEST']
#:   BLOCK  load_corporate_actions:   state=['CORPORATE_ACTION_FILE']
#:   BLOCK  update_corporate_actions: state=['CORPORATE_ACTION_FILE']
#:   BLOCK  fetch_delisted_codes:     net/io=['_http_get']
#: ```
#: 六個函式全部 BLOCK,與除權息那組同因(碰 `_http_get`/`_RUN_MANIFEST`/state 常數,
#: 而後者被測試 monkeypatch)。依工具規約「判 BLOCK 的絕不搬」,這批確實搬不走。
#:
#: 2026-07-31 批#85 調高至 22,600(現況 22,438)。**這次工具幫不上忙:**
#: 新增的 `_prompt_for` / `_call_or_halve` 是 `call_llm_event_extractor` 裡的
#: **巢狀閉包**,捕捉 `prompt` / `compact_items` / `_call` / `_stat` 這些區域狀態,
#: `refactor_audit.py` 只認頂層函式(回報「找不到頂層函式」)。
#: 把它們提到頂層就得把那四個東西全部改成參數,等於為了搬而搬。
#:
#: 2026-07-31 批#89 調高至 22,800(現況 22,686)。**比較邏輯已經搬走了**:
#: 純函式的部分(輸出比較、帳本 upsert、彙整判讀)放在新的葉模組
#: `llm_shadow.py`(它刻意不碰檔案系統與網路,所以可以單獨測)。
#: 留在主模組的兩個判 BLOCK:
#: ```
#: BLOCK _call_openai:   net/io=['requests'] state=[OPENAI_* / LLM_REPORT_MAX_TOKENS]
#: BLOCK _run_llm_shadow: state=[LLM_SHADOW_* / _RUN_MANIFEST / LLM_PROVIDER …]
#: ```
#: 前者是對外請求、後者是接線與 manifest 寫入,兩者本來就該留在主模組。
#:
#: 2026-08-01 批#92 **沒有**調高(22,811 → 22,787):額度計算、400 判別、設定驗證
#: 進 `llm_telemetry.py`,影子編排以依賴注入進 `llm_shadow.run_comparison`。
#:
#: 2026-08-01 批#93 調高至 22,900(現況 22,819)。**能搬的已經先搬了**:
#: 設定快照與問題清單的組裝是純運算,已放進 `llm_telemetry.config_snapshot`。
#: 留下來的兩個判 BLOCK:
#: ```
#: $ python tools/refactor_audit.py group _timeout_env _core_tail_seconds
#:   BLOCK  _timeout_env:       net/io=['os'] state=['_PRIMARY_EFFORT']
#:   BLOCK  _core_tail_seconds: state=['LLM_TOTAL_TIMEOUT_SECONDS']
#: ```
#: 兩者的**全部工作就是讀模組層的設定常數**(推理強度、時間預算),
#: 搬走等於把那些常數改成參數再由主模組傳回去 —— 為了搬而搬。
#: 2026-08-01 批#97 調高至 23,000(現況 22,909)。**這批是生產故障的修復**:
#: workflow 寫死 `LLM_REQUEST_TIMEOUT_SECONDS: "75"`,讓批#93 依 provider/強度
#: 放大時間預算的整套邏輯在生產成為死碼 —— GPT-5.6 在 75 秒內跑不完本專案的
#: 85,814-token prompt,備援 Gemini 也失敗,使用者收到降級版基本報告。
#: 新增的行是 provider-aware 的預算計算與抽取器的網路降級接線,兩者都讀模組層
#: 設定常數(`_timeout_env` 經 refactor_audit 判 BLOCK),搬走等於為了搬而搬。
#:
#: 2026-08-01 批#108 調高至 23,100(現況 23,017)。state 寫入帳與影子 timeout
#: 推導都必須留在主模組:`_atomic_write_bytes` 是所有 state 檔的唯一寫入口
#: (經 refactor_audit 判 BLOCK:net/io=['os'] state=['_STATE_WRITES']),
#: 而把記帳搬走等於在寫入口與帳本之間再開一條可能不同步的路。
#:
#: 2026-08-01 批#109 調高至 23,250(現況 23,152)。這批是**外審 8 條 CONFIRMED
#: finding 的修正**,新增的都是接線與記帳,經 refactor_audit 全判 BLOCK:
#: `_llm_key_available`(讀四個金鑰常數)、`_record_report_writer`(寫 manifest)、
#: `_refresh_state_writes_in_manifest`(寫 manifest 檔)。
#:
#: 2026-08-01 批#114 調高至 23,350(現況 23,261)。Event Identity v4 的遷移
#: 遙測(第十輪 P1-11):`_record_identity_migration` 經 refactor_audit 判 BLOCK
#: (寫 `_RUN_MANIFEST` 與 `_DEGRADED_STEPS`),而**計數本身**已經放在
#: `news_events.apply_event_timeline` 裡(那是純函式,用注入的 dict 收集)。
#: 留在主模組的只有「算出合併/分裂並寫進 manifest」這一段接線。
#:
#: 2026-08-01 批#115 **調降**至 23,300(現況 23,235)—— 這是這份清單上
#: **第一次往下**。第十輪 P1-12 指出「只能降不能升」至今只是文字規約
#: (連續調高七次),而依賴注入才是解。第一步:manifest 改由
#: `run_manifest.ManifestRecorder` 擁有,純組裝搬進葉模組,
#: 並順手移除十行冗餘(明列的診斷鍵與白名單迴圈完全重複)。
#: 2026-08-01 批#116 再調降至 23,220(現況 23,160)。P1-12 第二步:
#: `_record_llm_call` / `_record_report_writer` / `_record_identity_migration`
#: 的**邏輯**搬進 `ManifestRecorder`,主模組只留薄委派。
#: 三者的 BLOCK 理由因此從各自碰 `_RUN_MANIFEST` / `_DEGRADED_STEPS`
#: 收斂成只碰 `_RECORDER` 一項。
#: 2026-08-01 批#117 再調降至 23,120(現況 23,053)。P1-12 第三步:
#: `_refresh_capability_health` 的 manifest 邏輯進 recorder;
#: 兩個除權息量測進 `data_quality.py`(**那才是它的家** —— 該模組的宣稱就是
#: 「來源沒掛但資料是壞的」,而覆蓋量測正是那件事)。
#: `_chip_fields_for_session` **刻意不搬**:它是組籌碼特徵欄位的領域邏輯,
#: 只是順便寫 manifest,搬進可觀測性模組只是換個檔案膨脹。
#: 2026-08-01 批#120 調高至 23,160(現況 23,140)—— **連降三次後的第一次回升**,
#: 而且是為了第十一輪 P2-3 的相位拆解。誠實記下代價:
#: 拆一個相位會多出「簽章 + return + 呼叫端解包」約 20 行的接線,
#: 而拆出來的東西**搬不出主模組** —— 工具判定如下:
#: ```
#: $ python tools/refactor_audit.py group _phase_market_and_macro
#:   OPEN  _phase_market_and_macro:呼叫了群外 mr 函式 ['fetch_quote',
#:         'fetch_usdtwd_pair', 'fetch_macro_indicators', 'fetch_twse_close', …]
#: ```
#: 十一個全是對外抓取,把它們一起搬等於把整個 fetch 層搬走,不是這一步的事。
#: **這筆額度只給第 1/8 個相位。** 其餘七個相位若每個都要 +20 行,那不是
#: 拆解的必要成本,而是拆法不對 —— 屆時要改成共用一個 context 物件
#: (外審建議的 `AppContext`)一次帶過去,而不是每個相位各自解包。
#: 2026-08-01 批#122 調高至 23,250(現況 23,239)—— P2-3 把 `main()` 的
#: 其餘七個相位全部拆完。誠實記下這筆帳:
#: **`main()` 從 1,275 行變成 30 行**,但那 1,182 行只是搬到同一個檔的頂層
#: (相位呼叫 11 個對外抓取函式,`refactor_audit` 判 OPEN,搬不出主模組),
#: 再加上每個相位約 11 行的接線(簽章、docstring、讀進來、寫回去)。
#: 批#121 用「回傳 dict + 呼叫端解包」時是每個相位 20 行,當時就寫下
#: 「其餘七個若都要 +20 就是拆法不對」—— 改成共用 `AppContext` 之後
#: 七個相位總共只多 79 行,而跨相位變數有 35 個(解包法要寫 35 行)。
#:
#: r1(Codex)之後再 +8 → 23,270(現況 23,258):`_PIPELINE` 序列 + main() 的
#: 傳播迴圈。那八行修的是一個真缺陷 —— `_phase_render` 在 `DRY_RUN=1` 時
#: `return 0`,搬進相位之後只結束那個相位,main() 會繼續往下寄信。
#:
#: **下一次要降,不是再升。** 能降的地方已經看得見:相位現在是頂層函式,
#: 各自的相依清楚,`refactor_audit` 可以逐相位重判 —— 純運算的段落
#: (立場分、渲染前的組裝)不再被 `main()` 的區域變數綁住。
#: 2026-08-02 hotfix(已上 main):DeepSeek 的輸出額度改用 `output_cap`
#: (原本寫死 7,000,不隨推理強度放大)+ 截斷改成拒絕並拋出。
#: 那天週日信的政策解析因此被推理擠掉:completion 7,000 裡 6,757 是推理,
#: 答案只剩 243 個 token,而 manifest 完全看不出來。
#:
#: 2026-08-02 Luna 特化:再加上實驗的**設定接線**(11 個變數的模組常數 +
#: `_int_env` + `_prompt_profile_for` + `_llm_config_resolved` 的對應條目)、
#: Responses 呼叫與驗證修補迴圈。它們碰 requests/金鑰/`_RUN_MANIFEST`,
#: 經 refactor_audit 判 BLOCK —— 實質內容都在七個新葉模組裡(各自有上限)。
MAIN_MODULE_LINE_CEILING = 25_631  # 2026-12-24 名單縮成每檔一行、加權預測拿掉兩層修正(前值 25_895);2026-12-22 新版版面搬到 brief_*/market_table/forecast_review(前值 26_119);2026-12-22 個股行情解析搬到 official_quotes(前值 26_220);2026-12-09 bug fix +2:記下證交所加權收盤的交易日(判準在 taiex_close);2026-12-03 bug fix +3:被拖過午夜的排程不寄(判準在 schedule_window);前值 26_215(2026-10-14 ratchet down)
#: 先前它從 22,243 一路被調到 26,290 —— 每一次都寫了理由,但方向一直往上,
#: 而 `AGENTS.md` 早就寫著「新功能請開獨立模組,不要再往 morning_report.py
#: 疊」。外審說得對:**metric 開始反過來控制行為**(我為了進上限而壓註解,
#: 那不是改善架構)。
#:
#: 新政策(使用者 2026-09-03 定案「先不做主檔重構」,所以這道閘門**要有出口**):
#:   * **新功能一律開模組** —— 這條不因為缺行數而放寬。
#:   * bug fix 需要幾行就調幾行,理由寫在這一行後面(既有慣例)。
#:     零餘裕的閘門會在下一次事故當場卡住 hotfix,而「我造了一道沒有出口的
#:     閘門」是這個 repo 自己記錄過的錯。
#:   * 抽出程式碼之後**必須往下調** —— `test_the_ceiling_is_not_far_above_reality`
#:     的餘裕已從 600 收到 100,所以它放不鬆、也藏不住成長。

#: 其餘模組的上限。它們是「抽出去之後應該接住成長」的地方,
#: 上限比較寬鬆但仍然有 —— 否則只是把膨脹換個檔案繼續。
MODULE_CEILINGS = {
    "us_quote_recovery.py": 110,
    "us_market_session.py": 320,
    "polymarket_local_elections.py": 260,
    "polymarket_rates.py": 90,
    "polymarket_binary.py": 55,
    "polymarket_outcomes.py": 55,
    "polymarket_pulse_history.py": 240,
    "nba_scoreboard.py": 115,   # 昨天出刊後打完的比賽(2026-12-27);前值 100
    "source_link_policy.py": 40,
    "delivery_destination.py": 25,
    "macro_observation_time.py": 80,  # Market-date provenance; no networking or state.
    "reader_causality_guard.py": 90,  # Narrow incident guard, not a generic fact checker.
    "reader_hedge_causality_guard.py": 75,  # Correct delivered aggregate-position attribution.
    "reader_hedge_0921.py": 50,  # Exact older incident phrases, not a semantic classifier.
    "reader_price_causality_guard.py": 80,  # Protect attributed quotes around known price claim.
    "sector_rotation.py": 80,  # Pure aggregation extracted from the main module.
    "reader_prose.py": 132,  # Conclusion projection extracted; do not reabsorb it.
    "reader_selection.py": 72,  # Editorial priority moved out; 10-27 主題/產業/標的判準在 card_curation,這裡只接線
    "editorial_priority.py": 100,
    "reader_editorial.py": 111,
    "reader_revision.py": 85,
    "reader_evidence_writing.py": 45,
    "news_heading.py": 43,   # 10-27:標題點名的公司還要被卡片寫到(判準在 card_curation);12-22 使用者要求補函式說明 +1
    "news_actor_roles.py": 70,  # Rival and purchase-target roles, both source-headline-bound.
    "gnews_resolve.py": 152,   # Google 新聞轉址還原成原文網址(2026-12-22)
    "release_series.py": 245,   # 定期公布的數據附上前幾期(使用者 2026-12-22:前後期比較);外審 PR #97 補年份、變動量、預測與 ADP 的判斷
    "source_depth.py": 99,   # 內文摘錄與「僅標題」標示(2026-12-22)
    "legacy_actor_guard.py": 117,   # 財測數字核對(2026-12-31);前值 115; 重算百分比(2026-12-29);前值 112; +行事曆日期核對、同一件事只寫一次(2026-12-25 樣張);前值 104; +接上連結還原、僅標題標示(2026-12-22);前值 68;  # Only evidence-bound correction, not open-ended prose rewriting.
    "price_reaction_guard.py": 52,  # Preserve quoted/source text while qualifying a price-cause claim.
    "news_taxonomy_guard.py": 30,  # Accounting phrase is not a new earnings event.
    "prose_join.py": 25,
    "watch_assessment.py": 60,
    "watch_expiry.py": 30,
    "fallback_watch_gap.py": 96,   # +休市日期限的上一交易日回顧(2026-10-24)
    "weather_cwa.py": 95,     # 2026-12-23 天氣備援(中央氣象署)
    "weather_dedupe.py": 80,   # 逐地點取較好的一次(2026-12-24 補審);前值 75;+組信前補抓(2026-12-23 天氣被限流而整塊消失);前值 55
    "schedule_window.py": 30,
    "taiex_close.py": 45,   # Yahoo 少一天時以證交所昨收為準(2026-12-09)   # 被拖過午夜的前一天排程不寄(2026-12-03)   # 天氣卡片重複訊息(2026-10-24)
    "official_numbers.py": 180,   # +官方累計毛利率對照(2026-12-22);前值 135;官方營收/財報佐證與更正(2026-11-10)
    "legacy_evidence.py": 415,   # 寄出前的查核共用同一套核對(2026-12-27);前值 408; 補來源時帶上新聞標題(2026-12-26 實信);前值 406;本報統計的張數、標題寫明的外幣(2026-12-25 實信);前值 403;   # +提示詞列過的定期數據前幾期也算來源(2026-12-22;規則在 release_series);前值 401;+數字只在別則新聞時補上正確來源的接線(含重算查無來源、補上的新聞數量要同量詞且不繞過倍數運算元規則;外審 PR #86)(2026-12-19 實信;規則在 evidence_autocite),來源表抽成 _sources() 整封共用;前值 382;+沒寫單位的數字可由同值的人數/件數背書(2026-12-18 實信);前值 379;+接上複合金額、排除年月日(2026-12-17 實信;規則在 evidence_units);前值 372;+複合量級、幣別寫在元後、接上 evidence_units(2026-12-15;規則本身放 evidence_units);前值 360;+約略倍數「逾/近/約 N 倍」(逐處判定、排除否定;外審 PR #81)與查無來源的登錄診斷(2026-12-14);前值 315;+同一條兩數相除的倍數(2026-11-20,含外審兩輪防呆);前值 285;+查無來源的數字標「未核實」、官方數字佐證(2026-11-10);前值 250   # 備援逐句證據核對(2026-10-30;含英文來源單位)
    "legacy_watch.py": 125,   # 備援觀察點跨日追蹤(2026-10-30)
    "fulltext_fetch.py": 64,   # +抽正文一次一篇、當機重跑時可停用(2026-12-22 segfault);前值 60;全文並行抓取(2026-10-30)
    "mover_news.py": 75,   # 大漲大跌權值股補查新聞(2026-10-30)
    "announcement_filter.py": 110,   # 觀測站例行公告不上卡(2026-10-29);募資、法說、生技(10-30)
    "brief_theme.py": 175,   # 信件的統一配色、字型與字級(2026-12-22 新版版面;手機閱讀)
    "brief_blocks.py": 401,   # 沒有新判斷的日子段名改「上次的判斷」(2027-01-02);前值 400; 標題只寫公司名時改用內文第一句(2026-12-27);前值 370;標題寫論點、立場縮成小標籤、情境表共用(2026-12-27);前值 350; 兩個判斷五格、一分鐘版、短版新聞(2026-12-25 樣張);前值 315; 整條粗體時標籤成對(2026-12-25);前值 310; 信頭、導言、三個判斷、情境表與新聞的手機排版;+模型自訂主題的判斷、來源獨立一行、分段規則(2026-12-23 實信);前值 280
    "market_table.py": 251,   # 12 檔美股與聯準會期貨收盤給消息時鐘用(2026-12-31);前值 248; 跨年的「今年」寫出年份(2026-12-31);前值 245; 表格後面接一年裡的位置(2026-12-28);前值 240; # 重抓失敗時保留已抓到的(12-28 外審 PR #130);前值 235; 前一交易日用日期判斷(2026-12-24 補審);前值 220;市場數字表;+整批下載缺一天時逐檔補回(2026-12-24 實信);前值 205
    "bar_gaps.py": 118,   # 美股固定休市日(2026-12-24 補審);前值 95;Yahoo 日線漏掉的交易日(2026-12-24 實信:費半方向寫反)
    "day_words.py": 92,   # 日期要配對那一天的收盤、把昨天寫成「前日」的改正(2026-12-31)
    "figure_guard.py": 176,   # 接上日期與收盤的核對(2026-12-31);前值 174; 別家公司、假設句、別人的看法不改(2026-12-24 補審);前值 150;寄出前核對文字與本報數字、立場(2026-12-24 使用者)
    "index_open.py": 76,   # 同一班不重查(2026-12-24 補審);前值 70;加權預測的對照值 09:01(2026-12-24 使用者)
    "second_source.py": 216,   # 也讀被取代的信存過的收盤(2027-01-02);前值 215; 本報存過的收盤當第三個證人(2026-12-27);前值 168; 各商品比對自己的交易日、缺月不採用(2026-12-24 補審);前值 160;重要行情的第二來源核對(2026-12-24 使用者)
    "forecast_review.py": 165,   # 和夜盤台指期比較(2026-12-27);前值 148;開盤預估表;+區間與上一個交易日誤差(2026-12-25 樣張);前值 140
    "impact_path.py": 44,   # 每件大事的影響路徑(2026-12-31 使用者看過樣張)
    "guidance.py": 558,   # 公司財測上次對這次:底稿、核對、比較與版面(2026-12-31 使用者看過樣張)
    "deep_read.py": 126,   # 標題下一行放影響路徑(2026-12-31);前值 125; 「市場反映了多少」的規則搬到 news_clock(2026-12-31);前值 124; 「接下來看」不用價位當條件(2026-12-30);前值 120;深度解讀與一分鐘版(2026-12-25 使用者選定的樣張)
    "one_event.py": 95,   # 同一件事只寫一次、過長縮短(2026-12-25)
    "ahead.py": 189,   # 先看這裡的「今天要等的」(2026-12-31 使用者看過樣張);前值 162; 台積電 12 月營收(12-29);前值 160; 稀土管制到期、指數季度調整(12-28);前值 145;   # 未來三週行事曆(2026-12-25)
    "base_rates.py": 78,   # 大漲大跌隔天的歷史對照(2026-12-25)
    "claim_ledger.py": 173,   # Podcast 對個股的說法與之後的股價,只增不改(2026-12-31 使用者同意)
    "podcast_card.py": 49,   # 來賓與主持人分開寫(2026-12-31);前值 48; 標題的倍數以寫出年份的重點為準(2026-12-30);前值 42;每日信的 Podcast 短卡(2026-12-25)
    "weather_card.py": 74,   # 信首天氣,對齊的小表格(2026-12-25 使用者:天氣排版不好)
    "taifex_night.py": 115,   # 夜盤台指期的備援(2026-12-26 使用者同意找其他來源)
    "taifex_open.py": 95,   # 期交所官網擋程式時改用官方開放資料(2026-12-26 實信)
    "econ_dates.py": 200,   # 下週以後的美國與台灣經濟數據日程、前值(2026-12-25 使用者同意)
    "t86_archive.py": 84,   # 壓縮或格式壞掉都當讀不動(外審 PR #151);前值 78; 三大法人買賣超逐日存檔(2026-12-30)
    "official_quotes.py": 317,   # 核對過日期的收盤給年終檢討用(2027-01-01);前值 310;個股行情的日期核對與歷史修復(2026-12-22)
    "tw_holidays.py": 120,   # OpenAPI 缺當年時改查證交所網站、信頭休市說明(2026-12-25 實信);前值 60;   # 證交所休市日表(2026-10-26);上一個交易日(2026-11-18 連假累計)
    "conclusion_guard.py": 45,
    "local_news_routing.py": 68,   # 媒體名重複只留一次(2027-01-01);前值 64;同一篇掛兩個版面只留一則(2026-12-30);前值 55;+分類尾綴去重(2026-10-26)
    "local_news_event_dates.py": 30,
    "company_ingress.py": 35,
    "scenario_window.py": 85,
    "sports_quality.py": 110,   # 網球新聞要看得出是網球(2026-12-27);前值 95; Next Gen 每盤 4 局不誤標「非完整盤數」(2026-12-11 bug fix);前值 85
    "podcast_reupload.py": 70,   # 含外審兩輪的完整標題鍵與來源日期(2026-12-11)
    "podcast_pick.py": 70,   # 科技報橘 1、盤勢 1~2(有股癌 2)、總經科技國際 2;聯名重複由下一集或下一檔補位(2026-12-11 使用者;外審 PR #78)
    "card_curation.py": 270,   # 新聞卡主角/主題去重/產業輪替/影響標的節制(2026-10-27)
    "typhoon_staleness.py": 89,   # 舊颱風現況被重新收錄(2026-11-24)
    "news_staleness.py": 55,   # 資料月份過舊的新聞(2026-11-10)
    "daily_chart.py": 85,   # 市場數字下的一句「值得留意」;長條圖已拿掉(2026-12-26 使用者),前值 95
    "us_quote_backup.py": 70,   # 美股日線備用來源 Nasdaq(2026-11-12)
    "source_placement.py": 50,   # 來源連結移到段尾(2026-11-12)
    "report_polish.py": 330,   # 自創詞換成白話(2026-12-31);前值 325; 法人資料同一天抓兩次(2026-12-30);前值 318;加權指數只寫一次(2026-12-28);前值 312;寄出前套手機版型(2026-12-28);前值 310; # 廣度說法與數字格式(2026-12-25 實信);前值 285;   # +今日一圖的接線   # +官方成交金額、粗體與句號修補(2026-11-10)
    "report_tidy.py": 115,   # 整段重寫的條目與漏收的粗體(2026-12-25 實信);前值 90
    "corporate_splits.py": 95,   # 分割還原(2026-11-17 00662 1 拆 5)
    "us_earnings.py": 65,   # 美股財報日換算台北時間(2026-11-17)
    "trading_halts.py": 101,   # +接上 bar_gaps 補缺口(2026-12-24);前值 100;停牌日不估 00662、停牌/連假後累計(使用者 2026-11-17、11-18 同意)
    "email_size.py": 50,   # 量寄出的那一份(外審 PR #140);前值 45;信件超過約 100KB 才精簡體育(2026-11-17 使用者選 b)
    "content_risk.py": 105,   # 供應商內容風險拒收時減新聞重送(2026-11-14)
    "apbc.py": 140,   # 亞冠賽中華隊賽程與比分(2026-11-08)
    "session_wording.py": 102,   # +限空期間的融券說法(2026-12-28);前值 100;   # 休市日的標籤給開盤氣氛共用(2026-12-27);前值 95;連休期間的「昨日」(2026-12-25 實信);前值 90;   # +週一「昨日台股」改上週五(2026-11-09)   # 週六、連假的「今日開盤」(2026-11-07)   # 模型沒照規則時的收尾(2026-11-06)
      # 信件內容的確定性整理(2026-11-04)
    "futures_roll.py": 90,   # 美股期貨換月日的漲跌幅核對(2026-12-22 實信:那指期 +3.13%、QQQ +0.01%)
    "market_fresh.py": 126,   # +亞股前收不受日線缺口影響(2026-12-24 實信);前值 123;+接上 futures_roll 的換月核對(2026-12-22);前值 115;+亞股當日盤中標示(2026-11-26);總經列的資料新鮮度(2026-11-05)
    "world_severity.py": 40,   # 世界大事嚴重性分級(2026-11-02)
    "sports_season.py": 476,   # 2026-11-04 休賽季收戰績;季後賽/今日焦點/賽季排序(2026-10-14);+延賽重複場次(10-24、10-26)
    "tennis_market_context.py": 85,  # dated final/market identity; no network or state
    "source_text.py": 65,
    "journal_selection.py": 55,
    "derm_papers.py": 214,   # 第三期不等於隨機、壞的一筆不影響別本(2026-12-31 使用者同意修);前值 200; 列過的不再列、整週排序、綜合期刊與歐洲藥品安全通知(2026-12-31 使用者同意)
    "net_retry.py": 25,   # 期交所逾時同日再試(2026-11-28)
    "target_price.py": 45,   # 證據核對的目標價位置(2026-11-27,外審 PR #70)
    "evidence_autocite.py": 128,   # 國際事件看標題、整條沒附編號的個股(2026-12-26 實信);前值 100;引用錯新聞時補上正確來源(2026-12-19 實信,使用者選定;含主體只認開頭、出錯只影響該條;外審 PR #86:數字代號寫法、量詞要相同、重新核對時補上的數量帶量詞)
    "evidence_context.py": 85,   # 引用寫法統一、標題寫明的外幣、本報統計的張數(2026-12-25 實信)
    "evidence_units.py": 185,   # +來源裡的國字金額「七千萬元」(2026-12-21 實信,只轉來源側;標準寫法、整段、後接元/幣別才轉;外審 PR #92);前值 148;+複合金額「18億8000萬」、年月日排除(2026-12-17 實信);前值 85;證據核對的表頭單位(表頭對齊、自有單位欄排除)與同句幣別沿用(2026-12-15 實信,外審 PR #82)
    "history_quality.py": 55,
    "official_announcements.py": 70,
    "content_overlap.py": 90,
    "podcast_overlap.py": 70,
    "fomc_calendar.py": 30,
    "event_clock.py": 30,
    "email_markup.py": 25,
    "email_style_dictionary.py": 200,   # 只剩備用路徑使用(2026-12-28 樣式改全寫在行內);前值 220;
    "email_inline.py": 130,   # 樣式全寫行內、靠繼承省大小(2026-12-28)
    "mail_design.py": 716,   # 只有標題的日子的排法(2027-01-02);前值 701; 敘事變化的則數每條都算(2027-01-01);前值 699;觀察點沒寫成清單也把期限放句首(2026-12-31);前值 697; 媒體名加底線、接上段號與兩欄(2026-12-30);前值 690; 小標併進句首、段名寫則數、清單後綴、集名後移(2026-12-28 第五輪改版);前值 602;其他要聞選則、週日文獻原題、天氣自己一段保險(2026-12-28 第五輪);前值 595;沒有標籤包著的字也收成一段、整封再比對一次(外審 PR #140);前值 575;寄出那一份的手機閱讀版型(2026-12-28)
    "mail_spec.py": 50,   # 字級、行高、顏色的規格表(2026-12-28)
    "mail_tables.py": 461,   # 關注名單的上榜理由(2026-12-31);前值 460; 大盤卡片的整句說明放在表格下面(2026-12-29);前值 455; 表格重排與逐段核對(2026-12-28)
    "mail_tidy.py": 92,   # 信大時縮短顏色寫法(2026-12-31);前值 88; 寄出前省重複樣式,超過 97KB 才省結尾標籤(2026-12-28)
    "mail_figures.py": 548,   # 沒放進去的圖寫成警告(2027-01-01);前值 547;三張新圖放在哪裡、什麼日子放(2026-12-30);前值 514; 行事曆圖不再寫「見下表」(2026-12-29);前值 512; 週日一週總覽的圖(12-29);前值 495; 寄出那一刻才放進信裡的九張圖,只用表格與底色(2026-12-28 使用者看過樣張同意)
    "mail_charts.py": 75,   # 一年裡的位置、漲跌家數(2026-12-28)
    "link_shorten.py": 40,   # Google 新聞轉址換成原文(2026-12-28)
    "email_syntax_compact.py": 130,
    "reader_fact_labels.py": 65,
    "news_display_quality.py": 130,   # 交通異動要真的講交通(2026-12-30);前值 129;疫情要真的講疫病(2026-12-29);前值 128; +標題日期過期、補充池與例行公告(2026-10-29)
    "news_memory_selection.py": 60,
    "news_memory.py": 330,
    "news_research_context.py": 310,
    "news_temporal_context.py": 65,
    "podcast_dates.py": 65,
    "podcast_evidence.py": 80,
    "podcast_comparison.py": 140,
    "podcast_prompt_context.py": 45,
    "podcast_revision.py": 40,
    "podcast_topic.py": 40,
    "podcast_stance.py": 170,   # 看多看空收緊:說法種類、說話者、共用原句(2026-12-31);前值 145; 週日:近兩週各節目對同一檔的看法(2026-12-28 使用者同意);前值 100
    "podcast_quotes.py": 45,
    "news_identity_guards.py": 50,
    "headline_amounts.py": 60,
    "calendar_uncertainty.py": 45,
    "numeric_evidence_audit.py": 65,
    "podcast_input.py": 20,
    "news_research_runtime.py": 250,
    "week_review.py": 315,   # 下週關注由程式寫一部分、上週說要看的事要交代(12-29);前值 300; 這週推動市場的事(12-29);前值 295; 日期規則、讀者用語與「標題：內文」格式(2026-12-27);前值 260
    "call_ledger.py": 434,   # 同一天重寄也對得到前一天的信(2027-01-02);前值 433; 每天記下期貨押的升降息機率(2026-12-31);前值 432; 判斷標題寫別的指數時不拿加權去對(2026-12-30);前值 431; 標題自己寫的價位已經到了就說(2026-12-30);前值 420;判斷記下來、隔天用收盤價對答案(2026-12-27)
    "plain_terms.py": 87,   # 也讀被取代的信補過的名詞(2027-01-02);前值 85; 名詞第一次出現補白話(2026-12-28)
    "news_corrections.py": 80,   # 新聞寫錯時公開更正,只由人登錄(2026-12-28)
    "cause_rule.py": 67,   # 「市場擔心」也要寫出處、說沒有的句子回素材找一次(2026-12-30);前值 55;泛稱不算出處(外審 PR #138);前值 50; 漲跌原因要寫是誰說的(2026-12-28)
    "index_drivers.py": 115,   # 誰推動指數與櫃買(2026-12-28)
    "market_rules.py": 95,   # 只刪解讀、不刪事實與標題(外審 PR #138);前值 70; 平盤以下能不能放空(2026-12-28)
    "nowcast.py": 110,   # 少見的標準前後一致(外審 PR #138);前值 105; 克里夫蘭聯準銀行的通膨即時估計(2026-12-28)
    "data_watch.py": 235,   # 重大數據的三種情況與公布結果(2026-12-27)
    "forecast_shadow.py": 110,   # 2330/0050/加權新公式並行測試,含連假的 ADR(2026-12-27);前值 80
    "fair_00662.py": 62,   # 00662 昨收溢價(2026-12-27)
    "futures_desk.py": 115,   # 外資台指期淨空的方向與投信並列(2026-12-28)
    "market_facts.py": 202,   # 當日法人缺席不寫成 0(2026-12-31);前值 186; 近 5 日法人合計給寫稿與核對用(2026-12-31);前值 179; 三大法人逐日紀錄(2026-12-30);前值 145; 外資與投信等量對作(12-28);前值 110;   # 法人買賣超與 2 年期、實質利率(2026-12-27)
    "reading_guide.py": 60,   # 讀多久與核心分界(2026-12-27)
    "newsroom_checks.py": 242,   # 核對多四項、素材簡體也對得上(2026-12-31);前值 223; 查核加五項、集中與普漲要和漲跌家數一致(2026-12-30);前值 214;反面證據要真的反面(2026-12-30);前值 213;查核自己算百分比、ADR 方向要有漲跌(2026-12-29);前值 210; 169→200:更正結論時核對數字方向,正負號要從資料找回來(外審 PR #137)   # 原句比對保留正負號與小數點、方向不可反(補審 PR #136);前值 158;換句前後括號要一致(外審 PR #136);前值 150;查核、潤稿、結論核對(2026-12-28 由 newsroom 拆出)
    "figure_wording.py": 90,   # 欄位說法與英文指標換成白話(2026-12-30);前值 75;算錯的百分比、看錯的期間、沒根據的 ADR 方向(2026-12-29)
    "prose_lint.py": 95,   # 同一則內重複的句子(2026-12-30);前值 71;只刪整句都是「看不出量級」的半句(補審 PR #136);前值 70;文風與「還沒完成寫成完成」(2026-12-28)
    "news_clock.py": 203,   # 報導比公布日晚就不說「還沒交易過」(2027-01-01);前值 184;消息時鐘:見報時間、之後的交易日與漲跌由程式寫(2026-12-31)
    "prior_chapters.py": 274,   # 在新聞存檔裡找同一件事以前的報導、核對後才放進信(2026-12-31)
    "same_facts.py": 83,   # 和前兩週同樣的數字:只記錄(2026-12-31)
    "fed_odds.py": 46,   # 聯準會期貨每天押多少(2026-12-31)
    "reaction_table.py": 50,   # 近五日反應表與類股近五日(2026-12-28)
    "night_clock.py": 85,   # 夜盤的真正交易時間與「還沒有價格反映過」(2026-12-28 實信)
    "news_graphic.py": 275,   # 新聞配圖試行:逐條核對,只記錄(2026-12-28 使用者同意)
    "newsroom.py": 658,   # 三大重點拿到前一章的候選(2026-12-31);前值 648; 回覆轉繁體、讀不懂再問一次(2026-12-31);前值 643; 美股漲跌原因列全、不選要寫理由(2026-12-30);前值 635;接上配圖試行(2026-12-28);前值 615;只有連假後第七段才可兩則(外審 PR #138);前值 600; 失敗的步驟重試或跳過、看法與反證傳給撰稿、結論核對(12-28);前值 530;   # 每一組都拿到前情(2026-12-27);前值 515;分工寫稿:稿單、撰稿、查核、潤稿、驗收;+逾時後的紀錄分離(2026-12-27 外審 PR #123)
    "run_recording.py": 115,   # 錄下一班的輸入供離線重播(2026-12-27)
    "outlook_2027.py": 80,   # 2027 展望與八題,只在 1/3 出現(2026-12-27)
    "revenue_table.py": 125,   # 月營收總表(2026-12-27)
    "tsmc_day.py": 245,   # 台積電法說前瞻與回顧(2026-12-27)
    "fed_day.py": 185,   # Fed 決議專版(2026-12-27)
    "cpi_day.py": 100,   # CPI 專版(2026-12-27)
    "big_day.py": 125,   # 大日子專版的入口(2026-12-27)
    "period_card.py": 301,   # 被後一封取代的判斷也列入本週(2027-01-02);前值 300; 年底價用證交所收盤(2027-01-01);前值 290;沒有收盤價的判斷另列(12-28 外審 PR #130);前值 280; 本週成績單與年終檢討(2026-12-27)
    "open_mood.py": 85,   # 開盤氣氛與今天波動(2026-12-27)
    "co_move.py": 65,   # 常見總經因果今天成不成立(2026-12-27)
    "extra_news.py": 162,   # 國際、前沿科技、環境與疫情的補充素材(2026-12-27)
    "tech_desk.py": 90,   # 前沿科技的來源與挑選(2026-12-27)
    "world_desk.py": 145,   # 國際素材的來源、嚴重度與中文對照(2026-12-27)
    "follow_up.py": 200,   # 上一封信說過的話、請讀者等的事、追過的大事、產業報價與剛公布的數字(2026-12-30)
    "told_before.py": 95,   # 兩週內寫過的舊聞(2026-12-27)
    "news_slots.py": 90,   # 昨天寫過的判定、同一件事的名額、每個來源則數(2026-12-27)
    "record_words.py": 50,   # 「一年新高」要是真的(2026-12-27)
    "week_data.py": 205,   # 週日一週總覽的證交所資料(2026-12-29)
    "daily_figures.py": 187,   # 離看錯還有多遠、外資近 8 天、AI 模型競賽(2026-12-30)
    "mail_wide.py": 276,   # 電腦上並排兩欄,手機不變(2026-12-30)
    "mail_wayfinding.py": 50,   # 段號、目錄與結束記號(2026-12-30)
    "headlines_only.py": 121,   # AI 寫不出分析那天的說明與新聞標題(2027-01-02)
    "mail_subject.py": 100,   # 主旨與收件匣預覽(2026-12-30)
    "week_figures.py": 203,   # 每月漲跌(2026-12-30);前值 170; 週日一週總覽的四張圖(2026-12-29)
    "week_overview.py": 335,   # 週日一週總覽的數字與句子(2026-12-29)
    "week_checks.py": 200,   # 週日回顧寄出前的核對(2026-12-29)
    "sunday_page.py": 194,   # 下週要對的事給收件匣預覽(2026-12-30);前值 190; 下週關注與對答案(12-29);前值 130;週日信前半段的組裝(2026-12-29)
    "week_watch.py": 350,   # 週日下週關注:門檻、一週行事曆、對答案(2026-12-29)
    "week_outlook.py": 80,   # 週日三段程式內容的接線(2026-12-28)
    "priced_in.py": 235,   # 期貨、選擇權與預測市場押多少(2026-12-28)
    "week_risk.py": 215,   # 本週最重要的一個風險(2026-12-28)
    "macro_board.py": 95,   # 總經五面向(2026-12-28)
    "week_themes.py": 175,   # 本週主題與事件日期(2026-12-27)
    "weekend_quality.py": 130,
    # 2026-09-06: candidate delivery gate and offline contract tests are new root
    # modules. Freeze their measured initial sizes; no existing cap is raised.
    "_delivery.py": 341,  # 2026-10-14 policy-selected review gate (gpt-6.1-sol); prior 329
    "_test_delivery.py": 204,  # 2026-10-14 gpt gate routing + unknown-gate block tests; prior 182
    # 2026-10-15: the per-PR review gate is a new root module (measured initial sizes).
    "_delivery_review.py": 56,
    "_test_delivery_review.py": 98,
    "news_coverage.py": 120,
    "finance_editorial.py": 220,  # 新模組首版含去重原始證據保留,不提高既有模組上限。
    "news_impact.py": 100,
    "email_mobile.py": 200,
    "email_content_audit.py": 138,   # 放圖之後再量一次大小(2026-12-28);前值 132;依信的大小決定行內樣式多寡(2026-12-27);前值 111;10-27:總經卡移到七之二,稽核段落多一段
    "email_quality_findings.py": 60,  # 最終 HTML 品質診斷；不讓 run_quality 再膨脹。
    # 2026-08-22 repo-wide 外審 P1-3:持久 state 的四態讀取政策(單一出口)。
    "state_store.py": 110,
    "news_events.py": 1_450,  # 2026-08-22 外審 P2-3:兩條入口共用 action→event_type;現況 1425  # 2026-08-22 外審 P1-2:別名/literal 共用 _usable_alias(裸數字不算指名);現況 1409
    "story_ledger.py": 2_000,
    "render_utils.py": 1_741,   # 2026-12-22 KPI 條移除(前值 1_900)
    "data_quality.py": 520,   # 2026-10-14 自主檔逐字搬入覆蓋率判準 73 行(主檔淨減 67)
    "model_history_store.py": 600,
    # 批#95:這兩個是批#89–#93 抽出來的接收端。**沒有被列進來就是後門** ——
    # 本檔的宣稱是「葉模組也有上限,否則只是把膨脹換個檔案繼續」,
    # 而它們正是這一輪所有搬遷的去處,漏掉它們等於那句話沒有兌現。
    # 批#100 調高 500 → 600(現況 515)。這是**刻意的接收端**:主模組的上限
    # 逼著把純函式搬到這裡,搬進來的東西當然會讓它長大。它仍然有上限 ——
    # 否則就變成「把膨脹換個檔案繼續」,而那正是本檔要防的。
    # 第十輪 P1-1 調高 600 → 700:價格表加上 cached_input 與 cache write 1.25×,
    # 並記下出處與 schema 版本(外審宣稱的價格錯誤,我逐頁查證後駁回,
    # 但同一條裡的 cached/cache-write 缺失是真的)。
    # 批#120(第十一輪 P2-1)**下修 700 → 450**(現況 393)。設定驗證那半
    # 搬去 `llm_config.py` 之後這個檔只剩計價與量測 —— 棘輪要跟著縮,
    # 否則它就變成一個「隨時可以再長 300 行」的空頭額度。
    "llm_telemetry.py": 450,
    # 單價與成本估算(第十三輪 P1-1 抽出)。計價自成一塊:自己的 schema
    # 版本、自己的出處、自己的失效方式,而且這個數字直接決定「換不換模型」。
    # 實測 191 行。
    # 2026-08-14:DeepSeek 峰谷計價(單價是時間的函數)
    "llm_pricing.py": 303,
    "deepseek_calendar.py": 44,   # 2027 年的假日(2027-01-01);前值 40;官方假期表與離峰判定;新模組 34 行
    # DeepSeek Responses 的專屬 adapter(外審 P1-2)。契約釘在實機
    # 捕獲的 fixture 上,說明佔了近半 —— 那是這個模組的重點:
    # 「DeepSeek 實際回什麼」必須是寫下來、測得到的東西。
    # 第二十五輪 P2-1:commentary 永遠不得當 final 替補(三個 bucket)。
    # 2026-08-09 P2:契約判準抽成 `contract_problems`(線上金絲雀與離線測試共用一份)
    "deepseek_responses.py": 500,  # 2026-08-25 生產:散文+圍欄裡的 JSON 要救得回來(否則白燒一輪修補);現況 469
    "json_segments.py": 75,  # Recover disjoint chunks; reject array-root extraction.
    "json_stray_brace.py": 35,  # Only the brace that ended the root early; 10/16-17 production.
    "traditional_guard.py": 70,  # Simplified-only chars before send; never touch shared 台/后/里.
    "legacy_layout.py": 60,  # Fallback-letter layout helpers for the specialized path (user 2026-10-19).
    "json_parse_diagnostic.py": 80,  # Public-safe structure only; never response text.
    "stance_score_alignment.py": 45,  # Canonicalize only a bare Python-owned score echo.
    "stance_score_claims.py": 60,  # Keep ambiguous numeric prose on the repair path.
    # 延燒事件的身分(外審 P1-9)。動作表是宣告式的,說明佔了大半 ——
    # 那是這個模組的重點:身分不能靠相似度,每一列都要說得出
    # 代碼與判準。`adopt_legacy` 由主模組搬進來(refactor_audit 判
    # ALL-CLEAR),所以這裡的額度換到的是主模組的等量縮減。
    # 2026-08-08 生產:display_label(鍵不是標籤)+ supersede_legacy
    # (接不到的舊線要收掉,否則同一件事兩條「第 N 天」)。
    # 2026-08-08 第二封信:drop_shadowed(主體 fallback 不得與
    # 已識別的事件並列,否則同一故事兩個「第 N 天」)。
    # 外審補審 F4/F5:`match_days`(主體相交**且動作相同**,同主體的兩個
    # 活躍事件不再共用天數)+ `_title_related` 遮蔽證據 + `_title_hint`
    # (不遮蔽時兩條線要分得開)。實測 452。
    # 第二輪外審 F1/F2/F3:`discriminative_tokens`(主體與通用動詞不算
    # 事件證據 —— 它們在上一層已經算過一次)+ 帶對象動作要比對象簽章。
    # 實測 511。**下一次要降**:動作表與身分計算是兩件事,
    # `ACTION_TABLE` + `event_action` 可以自成一個檔。
    # 第五輪外審後**調降**(530→470,實測 455):動作表與動作辨識搬到
    # `event_actions.py`。上一輪寫下「下一次要降,不是再升」,這是兌現。
    # 切點不是主題喜好 —— 宣告式詞彙與身分計算的失效方式不同:
    # 前者漏一個詞 → 退回主體 fallback;後者判準錯 → 兩件事黏成一條線。
    # Commit 2 identity v7:incident 判準(same_incident/incident_suffix)+ 對象依種類過濾。實測 513。
    # 第二十七輪外審 P1-3/P1-4A:辨識詞比對三態、後綴吃完整集合、
    # 法域動作先看方向詞取受詞。**實測 627 行**。
    # Batch A:lineage 端到端(match_lineage/簽章候選集合/世系接線)
    # 第三十二輪 P1-1:lineage 指派補逐樁 incident 判準(三態+跨語言錨)
    # 2026-08-17 外審 P1-1:UNKNOWN 分兩種(舊代記錄無辨識詞 = 遷移相容;
    # 記錄是現行代而今天證據不足 = 保守不承接)—— 判準與 producer 對齊。
    # 實測 1011。
    "event_identity.py": 1275,  # 2026-08-26 r2:組織身分+縮寫大小寫規則;現況 1191  # 2026-08-26 r2:被動由「後面有沒有受詞」判;現況 1144  # 2026-08-26 外審:制裁受詞位置剖析(sanction:Oil);現況 1120  # 2026-08-22 r1 外審 P2:_subjects_meet 套 usable_alias(裸數字別名);現況 1041  # r2:主體正規化走單一權威+別名納入標題比對;現況 1025
    # 動作表(宣告式資料 + 純字串函式)。實測 100。
    # Commit 2:ASCII 關鍵詞詞界 + 放行複數(硬化,非已確認缺陷)。實測 151。
    # 第二十七輪外審 P1-5:法域的宣告表(法域永遠不是可交易標的)
    # **實測 191 行**。
    # 2026-08-18 外審 P2-1:`cyberattack` 的詞彙表補上生產實際的寫法
    #(間諜軟體 / 駭客攻擊 / spyware …)—— 型別層也讀這一份,
    # 兩層曾經自己互相矛盾(一層 cyberattack、一層 geopolitical)。
    # 實測 249 行。
    "event_actions.py": 300,  # 2026-08-22 外審 P2-3:ACTION_EVENT_TYPE 宣告表;現況 270
    # 「今天的信跑成了嗎」的判準(不是「有沒有跑」)。每日看門狗與 CI
    # canary **共用同一份** —— 兩份各自演化的話,「canary 綠而生產壞」
    # 會再發生一次(2026-08-04→08 連續五天的形狀)。實測 145。
    # 第一輪外審 F2/F3/F4:三條誤報產生器都補了前提條件
    # (修補成功不算缺陷、零新聞不算接線壞、選配命名空間空掉是正常)。
    # 實測 176。
    # 外審 P1-3:strict canary 模式 + 必要區塊完整性(最小 manifest 先前真空通過)+ final request 旗標。實測 260。
    # 2026-08-09:多的是「週日綜合信不是壞掉的平日報」那條判準與理由
    # (生產每個週日發一封假警報)。**實測 296 行**。
    # 2026-08-09 P2:「沒東西可抓」與「接線斷了」分開。**實測 308 行**。
    # 2026-08-09 P2:recap 三態(沒東西可存≠存檔失敗)
    # 2026-08-09 P2:state 裡混著兩代身分要看得見(`legacy_remaining` 記了卻沒人讀)
    # 第二十七輪外審 P1-2:strict 的語意契約(「不是 None」不算跑過)
    # —— 四格各配一個判準 + 計畫/report_kind 必填。**實測 444 行**。
    # 第三十一輪外審:抽取器缺席/沒被呼叫不得真空通過
    # 第三十二輪 Commit C:partial salvage 與 watch drop 進品質守門
    # 2026-08-15:供應商擋下請求(402 餘額/401 金鑰)要說得出該做什麼 ——
    # 與「服務不穩」處置不同,而品質信當天只說得出「沒見過的降級」。實測 621。
    # 2026-09-01 r2 外審:schema 三態判準(缺席/壞掉/比我新)+ SLA 稽核;現況 802
    # 2026-09-01 r4 外審:day-SLA vs per-run 時刻拆成兩個 finding;現況 838
    # 2026-09-01 r5 外審:SLA 比完整期限(跨日遲到)+ first_delivered_at 世代;現況 875
    # 2026-09-01 r6 外審:壞 timestamp/壞營業日/時序倒置各自成 finding;現況 934。
    # ⚠ 連續四批調高(790→815→850→900→950)。`refactor_audit.py` 只服務
    # morning_report.py,這個檔沒有機械化評估;人工看:SLA 判定(約 90 行
    # + 3 個 helper)已經內聚到可以獨立成 `delivery_sla.py`。**下一批單獨做**
    # —— 與修正混批會讓外審難審,而且純搬移要用 verify-move 逐行比對。
    # 2026-09-01 r8:delivery 契約搬進 `delivery_contract.py`(1000 行硬閘門
    # 擋下來的第一次 —— 它逼出了這次搬移,而不是第六次調高數字)。
    "delivery_contract.py": 200,   # 現況 144(r9:兩維度 verdict + skip 型別契約)
    # 2026-09-02 r9:1000 行閘門**第二次**擋下「再加一點」,逼出兩個邊界。
    "state_publish.py": 250,   # 2026-09-04 外審 P2:收據發佈原語 + 交棒清單的詞法路徑驗證(Codex r2 P1);只用 stdlib,好讓有寫入權限的發佈 job 不必安裝第三方套件;現況 215
    "receipt_handoff.py": 100,  # 收據交棒的 run/attempt 歸屬判定;依賴鏈須維持 stdlib-only
    "receipt_freshness.py": 100,  # 新舊終局收據比較;避免舊班次重跑覆蓋新寄送證據
    "finding_domains.py": 150,     # 現況 99 —— finding 的分類登記表
    "degradation_registry.py": 133,  # 分工寫稿退回現行版(2026-12-27);前值 130; 2026-09-03 全案審查 TC-2:KNOWN_DEGRADED / OPEN_FAMILIES 從 run_quality 抽出(1000 行閘門要的是推出邊界,不是調高數字);現況約 92
    "delivery_sla.py": 320,        # 2026-09-05 第二批搬出:SLA 判準本體(assess_delivery)也住進來了,這是工單指定的抽出目標;現況 288  # 前值 150:期限原語
    # 2026-09-01 r7 外審:delivery.success 三態契約(三個模組共用一份判準);現況 978。
    # ⚠⚠ **一天內第五次調高**(790→815→850→900→950→1000)。外審已指出:
    # 「本來 ceiling 是阻止模組長大,現在變成記錄它目前多大」—— 棘輪失效。
    # `delivery_sla.py` 的抽出工單已經開了兩批,**下一批必須做**,
    # 而 `test_the_sla_extraction_is_not_deferred_forever` 會在超過
    # 1000 行時直接擋下來,不接受第六次調高。
    "run_quality.py": 855,  # 2026-09-05 SLA 判準本體搬到 delivery_sla —— 抽出**往下調**(棘輪政策);現況 833(含分析保險絲的 9f finding)。前值 1000  # 2026-08-22 外審 P3:state:corrupt 家族的專屬 finding(說得出哪份壞了);現況 666  # 2026-08-22:luna_path_failed 家族豁免+失敗原因騎在 not_specialized 上;現況 636
    # 批#120:`llm_telemetry` 撞到 700 行上限時的去處。上限守衛做了它該做的事:
    # 指出那個檔已經在做兩件事(計價量測 vs 設定驗證)。切點依相依方向選,
    # 不依主題喜好 —— 見 `llm_config` 的 docstring。
    "llm_config.py": 480,
    "gemini_adapter.py": 65,   # Gemini 型號差異、用量、牌價(2026-11-24)
    "extractor_failover.py": 58,   # 抽取器備援換手(2026-11-24)
    # 批#115:P1-12 的接收端。**沒有列進來就是後門** —— 批#95 已經因為漏列
    # llm_shadow / llm_telemetry 而被自己的宣稱打臉過一次。
    # Commit B:recorder 收下兩階段抓取的計畫(相位不得直接碰
    # _RUN_MANIFEST,所以這一筆只能放在 recorder 上)。實測 312。
    # 第二輪外審 F1/F2:成對量測獨立成 `request_measurements`(角色槽是彙總,
    # 合併會把 token 累加而字元只留最新 → 假的比例);fulltext_plan 帶
    # available_news(「分不出群」與「今天沒新聞」要分得開)。實測 343。
    # 外審 P1-2:manifest 綁定這一次執行(git_sha/run_id/nonce)—— 舊檔案永遠滿足不了。實測 381。
    "run_manifest.py": 450,  # 2026-08-22 r1 外審 P2:corrupt 明細由 recorder 擁有(整段覆寫會吃掉留痕);現況 419   # 2026-08-07:luna_path_failure 加 traceback 記錄(+13 行)
    # 批#122:P2-3 的共用狀態容器。它**應該一直很小** —— 它的全部工作是
    # 宣告欄位並用 `__slots__` 擋住打錯字。長大就表示邏輯漏進來了。
    "app_context.py": 120,
    # Luna 特化:provider 中立的證據包。它是**投影**不是渲染 ——
    # 任何 provider-specific 的文字都不該住在這裡(那是 prompt profile 的事)。
    # r2 折衷 (b):`core_evidence_sha` 與 `coverage` —— 可比性判準
    # 與深度揭露。300 → 350(現況 318)。
    # 第十六輪 P1-1 調高 400 → 430(**實測 415**)。長大的是 typed evidence
    # registry:行情事實先前沒有任何合法的引用對象,模型只能拿新聞 ID 去替
    # 數字背書。那是**契約內容**,不是邏輯膨脹;序列化那半(canonical_json /
    # _sorted_tree / evidence_sha)是下一個可拆的接縫,留待需要時再拆。
    # 第十七輪:序列化與指紋拆去 `evidence_serialize`(它有自己的失效方式
    # —— sort_keys 在混型別鍵上拋例外,讓 Luna 連兩天跑不起來)。
    # 拆完**實測 353 行**,棘輪跟著縮回 400。
    # 第十八輪:實測 409 —— 加的是 `evidence_meta` 出口與
    # `required_disclosures`。放寬到 420;再長就把 news 正規化拆出去。
    # Commit B:EVIDENCE v16 的版本說明(獨立性三個數各自的用途)。實測 424。
    # Commit C:top_events 進 packet(EVIDENCE v17)。實測 431。
    # 外審補審 F4:timeline 記錄整筆帶著走(先前折成 `{entity: days}`,
    # 同 entity 重複時後者覆蓋前者)+ yesterday_view 傳標題。實測 457。
    # 第三十一輪外審:identity 消費端補 summary
    # Batch A:lineage 端到端(match_lineage/簽章候選集合/世系接線)
    "evidence_packet.py": 855,  # 2026-10-31 PR #37:公報修補切片帶 document_date;現況 851   # 2026-08-24 外審 P1:gazette 專用 resolver(標題撐不住政策解讀);現況 815  # 2026-08-24 外審 P1:切片要帶語意(tension 左右/容器攤平);現況 730  # 2026-08-22 外審 P1-1:修補輪的證據切片(ID→內容的對照歸 packet 模組);現況 635
    # 2026-08-08 生產:ADR→2330 校準的**渲染**(表是投影,不是真相來源;
    # builder 因 yfinance 判 BLOCK 留在主模組)+ `_calibration_note`。
    # 兩個都是 refactor_audit ALL-CLEAR 的純函式。實測 47。
    "calibration_table.py": 60,
    # 證據包的序列化與指紋。指紋是實驗公平性的全部依據,值得自己的檔與
    # 測試。**只做序列化,不碰組裝** —— 出現欄位取捨就表示放錯地方。
    # 實測 134 行。
    # 2026-09-03 r17:邊界正規化(`normalize_json`)搬進來 —— 型別契約封在
    # 一個地方,而不是靠每個序列化點各自記得 `default=str`。170→215。
    "evidence_serialize.py": 320,
    # 第十八輪 P1-1/P1-2:證據**圖**(每個 ID 的值/單位/時間/來源/
    # 能不能推論)。與 `evidence_packet` 分開,是因為「packet 裡有什麼」
    # 與「這些東西各自是什麼、可不可信」是兩個問題,而後者才是
    # 引用檢查真正需要的。
    # 第十九輪:實測 228 —— 加的是 metadata 欄位(as_of_precision、
    # observed_session)。**假精確比沒有 metadata 更糟**,所以這幾格要留。
    # 深度加強第二批:實測 256 —— 加的是 fact: 命名空間(值/單位/上下文)。
    # 2026-08-14:universe 條目節點可引用
    "evidence_registry.py": 430,  # 2026-08-24:公報成為可引用的證據(gazette:<id>);現況 406
    # 第十八輪 P1-3:事件分群與必分析清單。與 `evidence_packet` 分開,
    # 因為門檻是**量出來的**(同語言同事件 0.69/0.90、不同事件同主體
    # 0.18),而量測值需要一個看得見、改得動的地方。
    # 重構規格 Commit B:群帶獨立性(已驗證 / 可能 / 未驗證三個數,
    # 兩種用途的保守方向相反,理由寫在原地)。實測 206。
    # 2026-08-09 外審:跨語言前置條件要認法域的中英對應
    # (`entity_alias` 刻意不收國家)。**實測 225 行**。
    "news_clusters.py": 235,
    "news_cluster_selection.py": 45,
    # Commit B 新增:來源註冊表(誰跟誰是同一個編輯台)與
    # 兩階段抓取計畫(全文預算逐事件群分配)。兩個都是純規則層。
    # 第二十三輪 P1-4:ASCII 別名 token 邊界 + 未知來源去重。實測 251。
    # 深度優化(橫向):+ 聚合器標題尾綴的發布者解析(`title_publisher` /
    # `bare_title`)。欄位空時發布者藏在「標題 - 發布者」裡 —— 先前整則
    # 記成 aggregator_only,實際解得出來。實測 288。
    # 2026-08-09 P2:未知發布者以註冊網域去重(同一站三種寫法算三個來源)。**實測 325 行**。
    "source_registry.py": 370,
    # 深度優化(縱向):延燒事件優先(`_continuing`/`timeline_map`)——
    # 延續事件要寫增量,增量需要全文細節。實測 187。
    # 2026-08-09 P2:可抓候選數,且「已經有全文」與「沒有連結」分開記
    # (兩種零的後果相反)。**實測 207 行**。
    # 2026-08-17 外審:規劃器跑在正規化之前,實體要在分群前補上(否則生產 402 則新聞 402 群,全文額度被同一事件的轉載吃掉)。實測 219。
    "fetch_plan.py": 242,   # +先挑要還原連結的、還原後再排計畫(2026-12-22);前值 230
    # 深度優化(橫向 P2-7):跨語言同事件的數字錨點橋接。三道防線
    # (跨語言限定/金額下限/幣別+容差)佔了大半 —— 那正是這個模組的
    # 重點:誤併比漏併危險。實測 108。
    # 外審補審 F6:金額只產生候選,合併還要**雙語事件類別一致**
    # (投資 $10B vs 營收 $10B 是兩件事)。實測 152。
    # 第二輪外審 F4:類別要 token 邊界、歧義詞先挖掉、多重命中回空。
    # 實測 170。
    # 2026-08-09 P2:非貨幣事件的跨語言錨(軍售/制裁/峰會多半沒有金額)。**實測 212 行**。
    # 縱深第四批 C:宣告式供應鏈地圖(橫向傳導候選)。**實測 86 行**。
    "sector_map.py": 200,
    # 第二十九輪 Commit 3:typed quantity anchors(裸數字不是事件身分)
    # **實測 352 行**。
    "cross_lang.py": 395,
    # 分析面縱深:昨日觀點閉環(存觀點 → 明天掛在事件群上 → 驗重述)。
    # 第二批:次要事件(top_news_analysis)也存 diff 基準,重述檢查
    # 本體從 analysis_depth 搬進來(同一個閉環拆兩處會各自漂移)。
    # 實測 222。
    # 外審補審 F3/F7:觀點存事件身分(動作+標題)、`view_for` 兩層判準
    # 且模稜兩可回空、壞檔與缺檔分得開。實測 280。
    # 第三輪外審 F2:觀點存對象簽章(動作不等於身分 —— 制裁伊朗與
    # 制裁俄羅斯共用動作碼與主體「美國」)。實測 304。
    # 2026-08-09 P2:`save()` 回三態,不是布林
    # 縱深第四批 B:首見判斷逐日 carry(`_carry_origins` + `best_view`
    # 抽出 + 首見渲染)。**實測 398 行**。
    # 第三十一輪外審:watch 容量掉條數的 telemetry
    # Batch A:lineage 端到端(match_lineage/簽章候選集合/世系接線)
    # 2026-08-17 外審 P2-1:`tracked_triggers()` —— 渲染端要問「帳本真的
    # 在追嗎」,而不是直接印模型提的 watch_triggers(帳本滿了那條明天
    # 就不存在)。實測 753。
    # 2026-08-17 外審 P2-1 r2:`ledger_triggers()` —— 存檔失敗時要問
    # 「磁碟上實際還追著誰」(舊帳本通常完整保留;傳空集合會少報)。
    # 2026-08-17 外審 r2 P2-1:`trigger_key()` —— 觀察點的**身分**是完整
    # 文字的雜湊,顯示才是截到 120 字。兩者共用一個函式時,前 120 字相同
    # 但結論相反的兩條(跌破 1100 / 突破 1200)會被壓成一條。
    # 2026-08-17 外審 r3:帳本要存**完整**文字(`trigger_full`)—— 身分拆開
    # 之後若只存截斷版,明天 prompt 裡兩個不同 ID 會配一模一樣、沒有結論的
    # 描述,模型分不出哪個 ID 是哪一條。截斷只在顯示時做。
    "analysis_recap.py": 900,  # 2026-08-24 外審 P2:昨日觀點要真的是上一個交易日;現況 872
    # 第二十四輪 P1-2:第二層壓縮(不可裁區塊本身超標時)。與 `payload_budget`
    # 分開,是因為兩者的判準不同 —— 前者「整塊拿掉背景」,後者「留下所有身分、
    # 只壓內容深度」;混在一起會讓「不可裁」這個清單的意義變模糊。實測 182 行。
    "payload_compact.py": 215,   # 2026-08-08:top_events dict 形狀修正 + 註解(外審 P1-3)
    "repair_contract_context.py": 70,
    "quality_rejection_detail.py": 30,
    "sports_news_selection.py": 101,   # 同一個人退休只佔一則(2027-01-01);前值 85;同一筆交易只佔一則(2026-12-30);前值 75
    "tennis_news_context.py": 45,
    "fallback_recap.py": 100,
    "fallback_recap_runtime.py": 65,
    "fallback_delivered.py": 45,
    # 第二十四輪 P1-1:新聞身分(`source_item_id`)從 `evidence_packet` 搬出來。
    # 搬的理由就是那個缺陷的形狀 —— ID 住在 packet 模組裡,就會讓人以為
    # 「那是 packet 階段的事」,而分群/計畫/抓取三個更早的相位全靠它。
    # 這是最底層的葉模組(只依賴 hashlib),實測 59 行。
    "news_ids.py": 80,
    # V2-N4/N3:Google 查詢註冊表與 30 天健康歷史的讀取端。
    # 兩個都是純規則層,說明寫在模組裡(主模組只留一行指路)。
    "gnews_registry.py": 150,
    "health_trends.py": 120,
    # Commit C:事件多軸計分 + 純價格變化的排除(「昨夜三大重點」
    # 要是三個事件)。判準詞表佔大半,純規則層。
    "event_score.py": 285,
    # Commit D:事件圖 —— 共同驅動(家族)、總經發布、方向衝突。
    # 驅動關鍵詞表佔大半,純規則層。
    # 2026-08-09:外國央行名單(沒被點名的會掉進台灣或 Fed)+ 同長度時
    # 具名機構優先(「日銀升息」被歸成 Fed)。**實測 251 行**。
    # 2026-08-14:總經發布每驅動至多一筆、標題級發布優先(PPI 日全場
    # 被歸成 us_inflation → 47 個「發布」結構上不可能滿足);外審兩輪
    # 補發布形狀層+純發布層(反應語句降級、數據類要求數值、決議豁免)。
    # 實測 308。
    "event_graph.py": 315,
    # 第十九輪 P1-3:新聞正規化與截斷拆出來 ——「誰留下來」是獨立的決定,
    # 而先前的順序錯誤(先截斷再算必分析)在 `build()` 裡看不出來。
    # 深度加強第二批:改版重發去重(+15 行)。
    "news_normalize.py": 263,
    # 深度加強第二批:數字事實抽取(帶單位的數字 → fact: 命名空間)與
    # 同源標題指紋。借自 5W1H 結構化抽取與 RSS 聚合器的內容指紋做法,
    # 取其中純規則做得到的一塊 —— ML 相依違反本 repo 的確定性約束。
    "news_facts.py": 130,
    # Luna 特化:strict 輸出契約與內容驗證。schema 本身會長大(欄位是產品決策),
    # 但**驗證邏輯**不該 —— 品質指標的家在 Phase 6 的模組,不在這裡。
    # 第十六輪調高 250 → 270(**實測 254**)。schema v2/v3 加的是因果鏈、
    # 量級、關係與 addressed_tension_ids —— 這個檔的全部工作就是宣告契約,
    # 而契約變深就是這幾輪的目的。`validate` 已經拆去 `analysis_validate`。
    # 第十七輪調高 270 → 310(**實測 289**)。加的是 `tension_resolutions`
    # (點名不等於處理)與 `CHAIN_STAGES`(鏈停在哪一層要驗得出來)——
    # 這個檔的全部工作就是宣告契約,而契約變深正是這幾輪的目的。
    # 第十八輪:實測 326 —— 逐標的影響、claim 圖、同向解讀三個新結構。
    # **契約變深就是這幾輪的目的**;檢查邏輯早已拆去 analysis_validate /
    # analysis_crosscheck,這裡剩下的幾乎都是欄位宣告與它們的理由。
    # 第十九輪:strict 預算拆去 `schema_budget`(provider 限制 ≠ 契約形狀,
    # 而且前者超標時測試全綠、真實 API 整份拒收)。
    # Commit C:`key_drivers[].cluster_id`(SCHEMA v11)。實測 382。
    # 2026-08-19:`taiwan_policy`(legacy 的「台灣本地動態」在特化 schema
    # 沒有對應欄位,那一段整個消失 —— 使用者連兩天反映)。實測 511 行。
    # 2026-08-19 第四批:legacy 骨架六個欄位。實測 562 行。
    "analysis_schema.py": 620,
    "stance_authority.py": 40,  # CR-02:結構化未知立場契約,獨立純函式邊界。
    "schema_budget.py": 90,
    # 第十九輪 P2-3:**「有沒有填欄位」與「有沒有真的做到」是兩種量測。**
    # 前者在 `analysis_metrics`/`analysis_stages`;後者要知道駁回不算覆蓋、
    # 一個實體不能覆蓋一整天、合法的證據未必相關 —— 判準完全不同。
    "quality_metrics.py": 280,
    # 2026-08-05 實機:**送得出去的 payload 有多大**。新聞側有上限,
    # 而 market 的外部文字區塊一個都沒有 —— 每一塊都有人負責,
    # 總和沒有人負責。實機估 111 萬 token、2.7 秒被 429 拒收。
    # 2026-08-08:`proxy_headroom` —— 字元閘門是 token 的**代理**,
    # 而代理的誤差先前從來沒被量過(註解裡的「1.1M ≈ 66 萬 token」是推的)。
    # 兩個數字本來就在 manifest 裡,缺的只是把它們除一下。實測 269。
    # 外審 P1-3:最終 request 超標要在 manifest 留旗標(先前只拋例外,
    # 而判準看的是 packet 層的 over_budget → canary 照樣 exit 0)。
    # 實測 293。
    "payload_budget.py": 313,
    # LLM-only ten-record historical projection; state and Python history stay full.
    "payload_history_context.py": 170,
    "payload_history_dates.py": 60,
    # 第二十輪 P2-5:**段落→主張的對照表只有一份。** 先前四個消費者
    # (驗證器、飽和率、加深保存、渲染)各自維護,schema 加了新段落之後
    # 只有驗證器知道。
    "claim_map.py": 110,
    # 2026-08-05 使用者回饋:信裡的財經專有名詞要先講中文。這些字串
    # **不是模型寫的** —— 財經日曆由 Python 直接排進 HTML。
    "econ_terms.py": 210,
    # 同一批:別縣市的單一場所規章不該佔一個政策版位。
    # 深度優化第三批:類股熱度表的一句話解讀 —— 表上四個數字都在,
    # 合起來的那句話沒有人說(2026-08-05 實信:半導體佔 40.5% 而
    # 台積電 -2.1%)。與 top5_readout 同規矩:衝突優先、不建議、可沉默。
    "sector_readout.py": 90,
    # 第二十一輪 P2-8:同一件事的兩種寫法(伊朗/德黑蘭、台積電/TSMC)。
    # 刻意只做一張小表,不做模糊比對 —— 誤併比漏併危險。
    "entity_alias.py": 175,  # 2026-08-22 外審 P1:組代表成為持久鍵的一部分(重複組清理+契約說明);現況 101
    # 第二十輪 P2-6:證據命名空間的單一宣告。prompt、schema 說明、
    # Python advisory 先前三邊各說各話,模型收到互相矛盾的規則。
    "evidence_namespaces.py": 130,
    # 同一天的另一半:LLM 呼叫沒有 429/5xx 退避(`_http_get` 早就有)。
    # 暫時性的失敗不該花掉一整天的分析。
    # 2026-08-09 P2:放棄也要記(429 打到預算用完的那天,manifest
    # 原本與乾淨的一天長得一樣)。**實測 133 行**。
    "llm_http.py": 155,
    # 「根據」的檢查(與 schema 的「形狀」檢查刻意分開 —— 第十二輪 P1-3
    # 的教訓正是這兩件事被混為一談)。**實測 97 行**(初訂 90 是依 64 行
    # 抓的頭寸,外審的兩條修正把它撐開;數字據實量測,不靠推估)。
    # 第十六輪調高 105 → 120(**實測 107**)。多的是 `priced_in` 進
    # EVIDENCE_BEARING 與版本註解 —— 判準本身仍然只有兩個函式。
    # 第二十六輪 P1-5:多的是 v26 的版本註記(判準在 `analysis_contracts`,
    # 這裡只有版本號)。**實測 137 行**。
    "analysis_grounding.py": 195,  # v22 RENDERED 六段+版本註解(2026-08-19 P1-B);現況 170
    # 本地 strict JSON Schema 檢查(第十三輪 P2-3/P2-4)。驗證只發生在遠端時,
    # 本地沒有東西會說「這個物件 API 根本不會接受」—— 而測試 fixture 與
    # 金絲雀探測都需要那個答案。**實測 137 行**(初訂 110 是依 95 行抓的
    # 頭寸,r1 的 minimum/maximum 與「從 schema 反推未實作關鍵字」撐開)。
    # 2026-09-03 r19:JSON 的數字語意集中到 `is_json_number()`(NaN/inf
    # 不是合法 JSON,而且比較運算全 False 會繞過 bounds)。150→175。
    "json_contract.py": 175,
    # Luna 特化:profile 登錄簿。prompt 文字佔大半,所以上限比別人寬;
    # 但**組裝邏輯**要保持薄 —— 任何 provider 的請求細節都屬於 adapter。
    # 第十四輪:寫作段搬去 `writing_rules.py` 之後**實測 223 行**。
    # 第十六輪調高 250 → 270(**實測 255**)。長大的是 developer 指令裡
    # 「怎麼用 signal_tensions / typed evidence ID」那幾條 —— 與
    # `writing_rules.py` 同理:**prompt 文字的長度由使用者要求決定**,
    # 而組裝邏輯仍然只有 `_bundle` 一個函式。
    # 第十七輪調高 270 → 290(**實測 271**)。多的是 stage 與逐筆張力
    # 調和的填法指引 —— 與 `writing_rules.py` 同理:**prompt 文字的長度
    # 由使用者要求決定**,而組裝邏輯仍只有 `_bundle` 一個函式。
    # 第十八輪:實測 301 —— 三條新規則(逐標的、同向解讀、claim 回指)。
    # 2026-08-19 第四批:legacy 骨架各欄位的寫法說明。實測 472 行。
    "prompt_profiles.py": 540,  # 2026-11-02:三大重點 2~3 句、世界大事嚴重性、台灣大事優先;現況 537   # 2026-10-31 PR #37:舊院會紀錄時效規則;現況 532   # 2026-08-24:公報引用形狀寫進 prompt;現況 501
    # 第十四輪抽出:兩份 prompt 的**寫作規則文字**(legacy R1–R16b + Luna 寫作)。
    # 搬過來的理由是使用者兩天內改了兩批寫法,而每一批都要同時動兩個檔;
    # 其中一個埋在 `morning_report.py` 中段的 f-string 裡,兩邊很容易漂開。
    #
    # 2026-08-04 放寬 300 → 420(現況 306)。**這一格與其他格不同:**
    # 行數上限防的是**邏輯**膨脹,而這個檔按設計一行邏輯都沒有 ——
    # 它的長度由「使用者要求信怎麼寫」決定,那不是該被擋住的東西
    # (三天內三批回饋,每批都讓規則變長,而每一批都是對的)。
    # 用行數當代理在這裡擋錯了東西,所以改成**直接驗那個性質**:
    # `test_the_writing_rules_module_holds_no_logic` 保證這裡只有字串常數。
    # 上限仍然留著,當「有人把整個 prompt 系統搬進來」的最後一道背牆。
    # 2026-10-30 410 → 420:使用者要求的 R21「同主題正反並陳」(純 prompt 文字,見上段理由)。
    "writing_rules.py": 425,  # 2026-11-02:三大重點 2~3 句、世界大事依嚴重性(現況 421). Reader editorial rules extracted.
    # 第十四輪 P1-4:**逐側**的成本與延遲(manifest 隔天被覆蓋,帳本是追加的)。
    # 兩件事:從 manifest 擷取一列、跨帳本彙總。**不做任何分攤** ——
    # 抽取器標 shared,按比例拆給兩側是編造。實測 151 行。
    # 2026-08-04:Top5 卡片的一句話解讀。**只描述不建議**,判準全部來自
    # 卡片上已有的欄位。長大就表示有人在這裡加新的資料來源或建議語氣。
    # 實測 120 行。
    "top5_readout.py": 236,   # 上榜理由與每天重算的當日成績(2026-12-31);前值 160
    # 第十四輪 P0-1:這封信的分析走的是哪一條路(特化/落回/備援)。
    # 純常數與判定,**不碰 manifest 也不碰檔案** —— 它要能被兩個帳本共用。
    "analysis_origin.py": 90,
    # Luna 特化:Responses API 的**純**適配層(組請求、解回應、正規化 usage)。
    # 網路呼叫刻意留在主模組 —— 那裡才有金鑰、逾時預算與 manifest。
    # 這個檔長大就表示網路或設定邏輯漏進來了。
    # Luna 特化:端到端 profile 比較實驗的身分與配對語意。
    # 它只做「這一天算不算一個有效配對」與「同群是誰」—— 品質指標的計算
    # 不屬於這裡(那會讓一個判定模組長成一個統計模組)。
    # r2(Codex,#3):加上**跨日帳本**(load/upsert/record_day)——
    # 沒有它,十配對的計數機制存在但不會計數。250 → 350(現況 296)。
    # 第十七輪調高 350 → 360(**實測 352**):版本註解。
    # 帳本的**儲存語意**(追加/代表樣本/嘗試統計)。與 `llm_experiment` 的
    # 判讀語意刻意分開 —— 第十二輪 P1-4:覆蓋掉的原始紀錄補不回來。
    # **實測 196 行**。這個上限已經跟著外審調過兩次(150→185→210):
    # 133 行時訂 150、LOCAL 排除與重跑時序撐到 173、第十三輪的 cohort 範圍
    # 與呼叫數語意再撐到 196。**每次都是據實量測後才調**,而不是先調再填;
    # 但調到第三次就該記下來:再撐下去該考慮把「代表樣本挑選」與
    # 「嘗試統計」拆成兩個模組,而不是繼續放寬同一個數字。
    # **第十四輪就是第三次**,所以照當初寫下的做法拆了(→ `attempt_stats.py`),
    # 這個數字沒有再動。實測 142 行。
    # 第十四輪:從 `experiment_ledger` 拆出的**嘗試層級統計**(重跑偏差、
    # 呼叫數、成本完整性)。與代表樣本挑選刻意分開 —— 兩邊回答不同問題,
    # 而合在一起的那個檔已經被撐開兩次。實測 106 行。
    # 實驗紀錄的落地(2026-08-03 從主模組抽出)。主模組已達上限,而前兩次
    # 都是靠壓縮註解擠進去 —— 那不是重構,是把問題往後推。實測 57 行。
    # Luna 特化:確定性品質指標。它刻意**不提供**綜合分數 ——
    # 結構相關的指標只有 Luna 有,合成單一分數會讓比較變成「有結構 vs 沒結構」。
    "analysis_metrics.py": 380,
    # 盲評卡端到端(產生/拆分/落地)。實測 165 行 —— 這一批從
    # `analysis_metrics` + `llm_experiment` 抽出來,兩邊都因此退回上限內。
    # Luna 特化:strict JSON → 晨報 Markdown 的確定性 renderer。
    # **模型不直接控制排版** —— 排版由程式決定,模型只負責判斷內容。
    # schema v2 拆出深度渲染之後**下修 250 → 235**(現況 225)——
    # 拆完變小,棘輪跟著縮,否則留一個「隨時可以長回來」的空頭額度。
    # 第十九輪:實測 256 —— 情境觸發條件、駁回事件、未完成鏈剩餘數。
    # Commit E:事件卡(這件事的來歷)+ 逐標的淨效果。實測 337。
    # 2026-08-17 外審 P2-1 r1:trigger 比對要用帳本的正規形式
    #(截到 WATCH_CHARS)—— 拿全文比會把超長但已收下的標成一次性。實測 399。
    # 2026-08-18 使用者定案:第八段依產業拆「科技類股 / 其他類股」,
    # 保留事項獨立成子段(掛在其他類股底下會讓讀者以為只有那一類有缺)。
    # 加的是分組、三個子標題與 `_blocks`(條目不再整塊掛在一個 bullet
    # 底下)。實測 453 行。
    # 2026-08-18 第二批:五段併成「九、今日市場關注與預測」(逐段的
    # 去重、子段區塊化),保留事項的識別碼換標題。實測 540 行。
    "analysis_render.py": 640,  # v22 macro 讀 analysis 子欄位 + r2 敘事原文依 ID 取回;現況 579
    # 第二十四輪 P1-12:標的的**型別身分**(canonical id + 範疇)。
    # 先前沒有「標的」這個型別 —— 判斷散在四處各憑字串形狀猜,而白名單
    # 被當成「與這件事有關」的免死金牌。實測 71 行。
    # 第二十八輪外審 P1-2:宣告清單(未知大寫字串不再算標的)
    # **實測 141 行**。
    "instrument_registry.py": 230,
    # 2026-08-18:「什麼算科技類股」的**唯一一份判準**。第八段改成依
    # 產業拆兩段之後,渲染層與「補非科技類股新聞」問的是同一個問題 ——
    # 兩份集合分歧會讓同一檔股票在兩處被分到不同類股。實測 57 行。
    "industry_class.py": 110,
    # 2026-08-18:外國個股的一句側寫。台股那半有 TW0050_CONSTITUENTS,
    # 外國沒有資料源 —— 這是宣告,與 sector_map.EDGES 同一種東西。
    # 實測 88 行;它會隨涵蓋面成長,上限給到 200。
    "company_profiles.py": 200,
    # 2026-08-18 P1-1:一次性的 state 清理(帳本/時間軸的錯歸因)。
    # 判準不在這裡重寫,呼叫 `news_events.mentions_entity`。實測 73 行。
    # 2026-08-18 外審 P2-1:再加「被標成地緣的資安事件」清理與舊鍵改名。
    # 實測 187 行。
    "state_migrations.py": 640,  # 2026-08-26 外審:制裁對象遷移;現況 601  # 2026-08-22 外審 P2-3:action→event_type 契約的鍵遷移(判準與 producer 同一份);現況 510
    "subject_identity.py": 230,  # 主體身分單一權威(2026-08-20 P1-2);現況 114 —— 加主體改表,不該長邏輯  # 第三輪 P1-2:legacy unverified 重驗+信任層級;現況 306
    # 2026-08-18 P1-2:三家 provider 共用的 completion contract。
    # adapter 只做對照,不自己發明政策 —— 三套政策一定會再漂。
    # 實測 125 行。
    "completion_contract.py": 200,
    # 第二十四輪 P1-5/P1-6:跨模組共用的結構契約判準(重點條數、可駁回集合)。
    # 抽出來的理由就是那兩個缺陷的形狀 —— 同一個契約被三個模組各自寫死一次,
    # 於是它們互相矛盾而沒有人發現。判準只能有一份。
    # P1-8/P1-9 再加上結構化引用的完整性(淨效果要有 claim 根據、
    # 引用的主張要真的關於那個標的、cluster 引用要指得到真的東西)——
    # 那是同一類東西:**schema 保證得了形狀,保證不了指涉**。實測 157 行。
    # 第二十五輪 P1-4/P1-5:先算 expected 再比 submitted;淨判斷要
    # 兩側各一條主張。
    # 第二十六輪 P1-5:那「兩側」要錨回**證據側**(`_side_grounding_problems`
    # 與 `_evidence_news_ids`)—— 判準留在這裡而不是散到呼叫端,
    # 正是本模組存在的理由。**實測 404 行**。
    "analysis_contracts.py": 480,   # 2026-08-25 生產:driver 名稱誤拒(label（code） vs code);現況 441  # 2026-08-08 外審 P1-7/P1-8:淨效果的標的/方向/抵銷集合與共用驅動比對(判準集中在這裡,呼叫端才不會各寫一份)
    # schema v2:深度欄位的渲染(因果鏈/量級/關係/橫向綜合)。
    # 與 `analysis_render` 分開:段落順序跟著信件結構走,條目寫法跟著
    # schema 版本走。實測 98 行。
    # 第十八輪:實測 137 —— 加的是 `_tension_head`(從 packet 回查這筆
    # 張力在調和什麼)。先前信裡連著三個「矛盾調和…(偏向前者)」,
    # 而讀者無從知道「前者」是 QQQ 還是產業中位數。放寬到 150。
    # 第十八輪:實測 173 —— 逐標的影響與同向解讀都要排進信。放寬到 190。
    # 第三十二輪 P1-3 選項 B:傳導分層+推測性標籤
    # 2026-08-17 使用者定案(敘事為主):鏈壓成一行要處理「鏈斷掉不假裝
    # 連續」、句子接合(先前接出「。、」)—— 收起來的欄位減不了行數,
    # 判斷邏輯反而變多。實測 229。
    # 2026-08-18 使用者定案:小標題回到「公司(代號,簡介):昨天發生
    # 什麼事」—— 加的是主體判定(編輯標註實體 → universe 查名稱/產業/
    # 簡介 → registry 判個股)、退化簡介不重複公司名、標題開頭去重。
    # 逐標的的方向/幅度標籤同批拿掉。實測 341 行。
    # 2026-08-18 第三次校正:公司側寫、發布者、佐證等級與信心的渲染。
    # 實測 412 行。
    "analysis_render_depth.py": 490,
    # schema v2 時從 `analysis_schema` 拆出的**引用檢查**(ID 存不存在、
    # 高重要性要有證據、關係要指向存在的條目、無證據的步驟不得自稱 fact)。
    # 形狀/根據/引用是三件事,那個檔的 docstring 自己說要分開。
    # 第十五輪同批加 depth_advisories/deepen_input(合法但淺的判準與
    # 加深指令)—— 深度判準與引用檢查同屬「schema 表達不了的不變式」。
    # 實測 181 行。
    # 第十八輪:實測 226 —— 加的兩條(重複的張力調和、調和的證據沒有
    # 涵蓋兩側)**正是這個檔存在的理由**:引用存在的 ID ≠ 引用相關的 ID。
    # 放寬到 240;再長就要把張力那一段整個拆出去。
    # 深度優化第三批:實測 399 —— 加的是「標的要是證據裡的人」
    # (字串格式分不出代號與概念,證據分得出)。超過 430 就把
    # affected_assets 檢查整段拆去 analysis_crosscheck。
    # 第二十二輪:實測 449 —— 概念詞黑名單與「中文名也要在證據裡」。
    # 超過 470 就把 affected_assets 檢查整段拆去 analysis_crosscheck。
    # 第二十五輪 P1-7:商用縮寫黑名單(CEO/IPO/EPS 不是 ticker)。
    # 第二十六輪 P1-6:`never_an_instrument` 從 `_asset_unknown_to_evidence`
    # 裡拆出來 —— 「永遠不是標的」與「與這件事無關」是兩個問題,
    # 混在一起的話訊息會說一句假話。外審第二輪把期間詞收窄成「只擋帶
    # 數字的」(`MTD` 是 Mettler-Toledo);第三輪再加「歧義縮寫要看上下文」
    # (`TTM` 在標題裡是期間、在 `entities` 裡才是公司);第四輪再加代號的
    # 標準寫法(`Mettler-Toledo (MTD)`、`NYSE: MTD`)。**實測 618 行**。
    # 第二十七輪外審 P1-5:法域不是標的 + 撞名的走上下文判準
    #(`EU` 也是 enCore Energy)。**實測 654 行**。
    # CI #502:need 集合改讀 required_disclosures(單一真相來源)
    # 第三十一輪外審:鏈交接拆 fail-open(泛用詞清單)
    # 第三十二輪 P1-3 選項 B:傳導分層+推測性標籤
    # 2026-08-19:taiwan_policy 的引用檢查(捏造的 source_item_id 不得
    # 讓政策「看起來有根據地」進信)。實測 1045 行。
    "analysis_validate.py": 1_230,  # 2026-09-04 Codex P2:world_events 空 what/why_it_matters 要擋(+7,bug fix);前值 1_220,  # 2026-09-04 實信:空 why_it_matters 的卡片靜默消失 —— 驗證器擋(+9,bug fix);前值 1_210,  # 2026-09-03 全案審查 LM-2/3/4:空欄位檢查、_q 截斷、weakly_corroborated 共用述詞(+59,全是 bug fix);前值 1_150,  # v22 敘事/總經證據檢查;現況 1089,    # 2026-08-08 外審 P1-8:key-driver 反證也要驗
    # 第十八輪:完整性檢查(必分析覆蓋、同向解讀、claim 圖)拆出來 ——
    # 「形狀對不對」與「有沒有真的做完」是兩種不同的失敗。
    # 第十九輪:實測 217 —— 加的是語意判準(總結要回指、立場的時間尺度
    # 要有主張撐著、asset_scope 不得是泛稱)。**這個檔存在的理由就是
    # 「有沒有真的做完」**,判準變細正是它該長的方向。
    # 第二十輪:實測 268 —— 情境/觀察點的回指、駁回的回頭條件與
    # 自引用檢查。**這個檔量的就是「有沒有真的做完」**,判準變細是
    # 它該長的方向;超過 300 就再拆。
    # Commit C:`top_event_problems`(三大重點要是三個事件的契約)。實測 320。
    # 第二十五輪 P1-6:已處理身分改 (驅動, 群集)。
    "analysis_crosscheck.py": 500,
    # 第十六輪:從 `analysis_validate` 再拆出的**深度判準**。與合法性刻意
    # 分開,因為兩者的後果不同:不合法 → 修補/落回;**淺 → 什麼都不擋**,
    # 只決定要不要把還沒用掉的那次呼叫拿去加深。實測 145 行。
    # 第十七輪調高 190 → 290(**實測 260**)。加的是 `depth_metrics`
    # (十配對要回答的正是「深度有沒有改善」,而先前量不到)與
    # `_identity`(加深不得換掉內容,只比數量攔不住)。
    # 判準與量測放同一個檔是刻意的:**它們必須用同一套定義**,
    # 分家的話「提示說夠深、指標說不夠深」會同時成立。
    # 分析面縱深第二批:重述檢查本體搬去 analysis_recap,這裡只剩
    # 三行委派 —— 棘輪跟著**降**(465→452 實測)。
    # 2026-08-19:條數 advisory(素材 ≥20 則而只分析 <6 則 → 加深)。
    # 實測 464 行。
    # 2026-08-19 第四批:加深身分保 legacy 骨架各段。實測 483 行。
    "analysis_depth.py": 850,  # 2026-09-04 使用者:世界大事五條的守衛(WORLD_EVENTS_TARGET + advisory,+21);前值 830,  # 2026-08-25 外審 P2:逐段可行性(拆掉全域門檻)+素材面只算認得出主體的;現況 793  # 2026-08-24 外審 r3:涵蓋率缺口的雙向規則(該在不在/不該在還在);現況 763
    # 第十八輪:階段與深度指標拆去 `analysis_stages` —— **後果不同**:
    # 深度提示錯了只是多跑一次;階段判斷錯了會讓收件人讀到假的完整度。
    # 第二十輪 P1-3:實測 230 —— 加的是 `is_numeric_anchor`
    # (錨點要是**這則新聞自己的、真的是數字的**;先前只看前綴,
    # 於是 value=None 的殼與別則新聞的 fact 都算錨點)。
    # 第二十二輪 P2-1:加「帶主體的錨點要在範圍裡」的判準
    # (`_SUBJECT_NAMESPACES` + `_subject_of` + 範圍比對)。實測 263。
    "analysis_stages.py": 275,
    # 第十五輪 P2-1:確定性的訊號張力偵測(矛盾/同向,附數字與門檻出處)。
    # **只陳述事實不下結論**,有測試用禁用詞掃著。實測 ~175 行。
    # 第十七輪調高 210 → 250(**實測 230**)。加的是廣度的方向/強度分離
    # (59.7% 不是方向相反)、四象限、stale 標記與 registry 路徑對齊。
    "signal_tensions.py": 250,
    # 第十八輪:查詢介面拆去 `tension_refs`。偵測端掛上一個 packet 裡
    # 不存在的 `market:` 路徑、查詢端原封不動當成合法引用 ——
    # 那個缺陷正好落在兩種責任的接縫上。
    # CI #495:多了「補前綴」的查詢(`known_tension_ids` /
    # `canonicalize_tension_ids`)—— 判準留在這個模組,
    # 接線在 morning_report,與證據 ID 那一對同一個形狀。
    # CI #506:再加自發現缺口的 `canonicalize_gap_ids`(與張力前綴
    # 同形狀的第二個正規化;判準集中在本模組)。
    "tension_refs.py": 210,
}

#: **明列的豁免**:這些根模組目前沒有行數上限。
#:
#: 批#120:上表原本只涵蓋 24 個根模組中的 8 個,而沒有任何守衛要求「新模組
#: 必須被決定」—— 於是我這一批新增 `llm_config.py` 時,漏列它不會有任何人
#: 知道。這正是本檔自己警告過兩次的形狀(「沒有列進來就是後門」),
#: 只是先前防的是**漏列既有檔**,沒有防**新增檔**。
#:
#: 這裡不假裝已經替每個檔想好數字。它要求的只有一件事:
#: **新增一個根模組時,必須明確選擇「設上限」或「列入豁免」** ——
#: 那是一個會出現在 diff 裡、有人看得到的動作。
UNCAPPED_MODULES = {
    "morning_report.py",        # 由 MAIN_MODULE_LINE_CEILING 單獨管
    "alpha_factors.py", "backtest_runner.py", "factor_ic.py", "fz_score.py",
    "gooaye_radar.py", "llm_postprocess.py", "model_confidence.py",
    "news_rules.py", "num_utils.py", "overfit_check.py", "podcast_digest.py",
    "portfolio_risk.py", "session_calendar.py", "tw_policy_sources.py",
    "valuation.py",
}


#: repo 根目錄。r1(Codex,P2):**路徑不能相依於 process CWD。**
#: 原本寫 `Path(name)`,從 repo 根目錄以外啟動 pytest 時檔案「不存在」→
#: `pytest.skip` → 三條尺寸測試全部跳過,凍結靜默失效。
#: 我在這個檔的 docstring 裡才剛寫過「永遠不會觸發的上限只是裝飾」。
_ROOT = Path(__file__).resolve().parents[1]


def _lines(name: str) -> int:
    """受控檔案的行數。**不存在就失敗,不跳過。**

    這些是 repo 裡必然存在的檔;`skip` 會讓整個凍結機制無聲消失,
    而那正是它要防的東西。真的要移除某個葉模組時,連同這裡的清單一起改 ——
    那是一個應該被看見的動作。
    """
    path = _ROOT / name
    if not path.exists():
        pytest.fail(f"{name} 不存在於 repo 根目錄({_ROOT})——"
                    "尺寸凍結的受控檔案清單需要同步更新")
    return len(path.read_text(encoding="utf-8").splitlines())


def test_main_module_does_not_grow_past_the_ceiling():
    """`morning_report.py` 不得繼續膨脹。

    超過上限時**不要直接調高數字** —— 先問這批新增的東西能不能放進既有的
    葉模組(news_events / story_ledger / data_quality / render_utils),
    或者能不能刪掉等量的舊東西。真的必須調高時,在 commit message 裡說明
    為什麼那些行無法放到別處。
    """
    n = _lines("morning_report.py")
    assert n <= MAIN_MODULE_LINE_CEILING, (
        f"morning_report.py 已達 {n} 行,超過上限 {MAIN_MODULE_LINE_CEILING}。\n"
        "  這是**棘輪**:請先把等量的邏輯搬到葉模組或刪除,而不是調高數字。\n"
        "  可搬性請用 `python tools/refactor_audit.py group <FUNC...>` 判定"
        "(判 BLOCK 的絕不搬)。")


def test_the_sla_extraction_is_not_deferred_forever():
    """**棘輪要有一個不能再調的點**(2026-09-01 r7 外審)。

    `run_quality.py` 的上限一天內調高五次 —— 每次新增契約就把數字往上推,
    測試照樣綠,那它記錄的是「目前多大」而不是「不准再大」。
    抽出 `delivery_sla.py` 的工單已經開了兩批。

    這條在**上限本身**超過 1000 時失敗:要繼續長,就得先把 SLA 判定
    搬出去,而不是再改一次數字。
    """
    # 2026-09-05:SLA 判定已搬到 delivery_sla.assess_delivery(第二次被這道閘門
    # 擋下時做的),run_quality 降到 833。硬點跟著往下:下一次撞到,抽的是
    # 9a–9f 那批「manifest 動態家族 → finding」的轉接(約 80 行),不是調數字。
    cap = MODULE_CEILINGS["run_quality.py"]
    assert cap <= 900, (
        f"run_quality.py 的上限已經是 {cap} —— 不要再調高了,"
        "先把 9a–9f 的動態家族轉接抽出去(工單見這一行上方的註解)")


def test_leaf_modules_do_not_absorb_the_bloat():
    """葉模組也有上限 —— 否則「抽出去」只是把膨脹換個檔案繼續。

    r1(Codex,P2):**逐檔收集,不要讓一個問題檔跳過整組。**
    原本整組寫在一個 comprehension 裡,任一檔缺失就 skip 掉全部 ——
    其他仍然存在**且超標**的模組不再被檢查。
    """
    missing, over = [], []
    for name, cap in MODULE_CEILINGS.items():
        path = _ROOT / name
        if not path.exists():
            missing.append(name)
            continue
        n = len(path.read_text(encoding="utf-8").splitlines())
        if n > cap:
            over.append(f"{name} {n} 行 > 上限 {cap}")
    problems = ([f"缺少受控檔案:{'、'.join(missing)}"] if missing else []) + over
    assert not problems, ";".join(problems)


def test_the_ceiling_is_not_far_above_reality():
    """**棘輪必須貼著現況**,否則它只是一個永遠不會觸發的裝飾。

    上限與實際行數差距過大時,這條會失敗並要求把上限調降到接近現況 ——
    也就是說「降低上限」是被強制的,而不是靠自律。
    """
    n = _lines("morning_report.py")
    assert ceiling_slack_ok(MAIN_MODULE_LINE_CEILING, n), (
        f"上限 {MAIN_MODULE_LINE_CEILING} 比實際 {n} 行高出 "
        f"{MAIN_MODULE_LINE_CEILING - n} 行 —— 棘輪鬆掉了,"
        "請把上限調降到接近現況(建議 現況 + 20)。")


#: 棘輪容許的餘裕。600 → 100(2026-09-03 r17 架構外審):**600 行的餘裕
#: 就是它一路長上來的那條路** —— 上限「貼著現況」卻仍容得下半個新功能。
MAX_CEILING_SLACK = 100


def ceiling_slack_ok(ceiling: int, actual: int) -> bool:
    """上限貼著現況嗎。**抽成述詞才驗得到那個常數本身** —— 先前它寫死在
    assert 裡,而「把上限與餘裕一起放寬」的突變不會讓任何測試變紅
    (反例沒有隔離出被測的那條規則)。"""
    return ceiling - actual <= MAX_CEILING_SLACK


def test_the_slack_rule_itself_is_enforced():
    """那個常數要真的擋得住東西 —— 用假設的數字驗,不依賴今天的行數。"""
    assert ceiling_slack_ok(26_289, 26_289)         # 貼著現況
    assert ceiling_slack_ok(26_389, 26_289)         # 剛好 100
    assert not ceiling_slack_ok(26_390, 26_289)     # 101 就不行
    assert not ceiling_slack_ok(26_889, 26_289), (
        "600 行的餘裕又回來了 —— 那正是主檔從 22,243 長到 26,290 的那條路")


def test_every_root_module_is_either_capped_or_explicitly_exempt():
    """新增根模組時,**必須明確決定**它有沒有行數上限(批#120)。

    本檔已經兩次因為「漏列」而讓自己的宣稱落空(批#95 漏 llm_shadow /
    llm_telemetry)。那兩次防的是漏列既有檔;這條防的是**新增檔** ——
    上限表是手抄的,新檔不列進來不會紅,只會少檢查一個檔。

    這條刻意不要求每個檔都有數字(那會逼出一堆沒人想過的門檻),
    只要求那個選擇出現在 diff 裡。
    """
    known = set(MODULE_CEILINGS) | UNCAPPED_MODULES
    actual = {p.name for p in _ROOT.glob("*.py")}
    assert actual, f"{_ROOT} 底下找不到任何模組 —— 這條測試不得空集合真空通過"
    unknown = sorted(actual - known)
    assert not unknown, (
        f"這些根模組既沒有行數上限也沒有列入豁免:{unknown} —— "
        "請在 MODULE_CEILINGS 給一個上限,或在 UNCAPPED_MODULES 明列並說明")
    gone = sorted(known - actual)
    assert not gone, (
        f"清單裡有已經不存在的檔:{gone} —— 清單漂移會讓人以為它還被管著")
    assert not (set(MODULE_CEILINGS) & UNCAPPED_MODULES), (
        "同一個檔同時被設上限又被豁免 —— 豁免會讓讀的人以為它沒有上限")


def test_the_writing_rules_module_holds_no_logic():
    """**`writing_rules.py` 只放文字,不放邏輯。**

    它的行數上限比別人寬,理由是「長度由使用者要求決定,不是開發者散漫」。
    那個理由只有在它**真的沒有邏輯**時才成立 —— 否則寬上限就變成一個
    「隨時可以塞 100 行程式進去」的空頭額度,而那正是本檔要防的。

    所以把代理換成性質本身:AST 掃到函式、類別、迴圈、條件、推導式就紅。
    (`from __future__ import annotations` 與模組層的字串常數指派是允許的。)
    """
    import ast
    src = (_ROOT / "writing_rules.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    banned = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.For,
              ast.While, ast.If, ast.Try, ast.With, ast.Lambda,
              ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp,
              ast.Call)
    found = sorted({type(n).__name__ for n in ast.walk(tree)
                    if isinstance(n, banned)})
    assert not found, (
        f"writing_rules.py 出現了邏輯:{found} —— "
        "這個檔的寬上限建立在「它只有字串」上,有邏輯就該搬去別的模組")
    # 反向:掃描器不得因為找不到檔案或解析失敗而真空通過
    assert len(src) > 5000, "writing_rules.py 突然變得很小 —— 掃描器可能掃錯檔"
    assert any(isinstance(n, ast.Assign) for n in tree.body), "找不到任何常數"
