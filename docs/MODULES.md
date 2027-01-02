# 模組地圖

> 本檔由 `python tools/gen_module_map.py` 產生,請勿手改。說明取自各模組開頭的第一句。
> 系統如何運作請先看 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 1. 主流程

把一天的工作串成八個階段;從 `main()` 與 `_PIPELINE` 讀起。

| 模組 | 負責什麼 |
|---|---|
| [`morning_report`](../morning_report.py) | 晨報主程式：抓資料、預測、請 AI 撰寫分析、核對、排版並寄出 |
| [`app_context`](../app_context.py) | 一次執行中各階段共用的資料容器 |
| [`num_utils`](../num_utils.py) | 數值基礎工具 |

## 2. 新聞抓取與篩選

決定去哪裡找新聞、哪些留下、哪些值得讀全文。

| 模組 | 負責什麼 |
|---|---|
| [`extra_news`](../extra_news.py) | 給撰稿看的補充素材:國際、前沿科技、環境與疫情 |
| [`world_desk`](../world_desk.py) | 國際素材:Google 新聞「世界」主題英文版與法廣中文,依嚴重度排序,英文先找中文報導 |
| [`tech_desk`](../tech_desk.py) | 前沿科技素材:一般新聞每天四五百則搶 30 格,AI、資安、晶片管制常排不進去 |
| [`told_before`](../told_before.py) | 這則新聞最近兩週寫過沒有、當時怎麼說 |
| [`follow_up`](../follow_up.py) | 前幾封信說過什麼、請讀者等什麼、追過哪些大事:今天寫稿時要接得上 |
| [`gnews_registry`](../gnews_registry.py) | 所有 Google 新聞查詢的登記表 |
| [`gnews_resolve`](../gnews_resolve.py) | 把 Google 新聞的轉址還原成原始文章網址 |
| [`fetch_plan`](../fetch_plan.py) | 安排哪些新聞要抓全文,時間優先分給重要事件 |
| [`fulltext_fetch`](../fulltext_fetch.py) | 依抓取計畫並行抓新聞全文 |
| [`source_depth`](../source_depth.py) | 新聞素材的深度:內文摘錄、「僅標題」標示 |
| [`source_text`](../source_text.py) | 取出 RSS 摘要的可見文字;來源網址另存於證據欄位 |
| [`news_rules`](../news_rules.py) | 新聞分類 / 來源分級 / 降噪規則 + 台灣政策·醫界情報關鍵字 |
| [`news_coverage`](../news_coverage.py) | 各主題的新聞保留名額,避免被熱門題材擠光;不是投資分數 |
| [`news_display_quality`](../news_display_quality.py) | 顯示前過濾不相關與重複的新聞;規則保守、不呼叫模型 |
| [`news_staleness`](../news_staleness.py) | 標題寫的資料月份太舊的新聞不當成新消息 |
| [`news_taxonomy_guard`](../news_taxonomy_guard.py) | 避免把「未分配盈餘」等會計用語誤判成收購事件 |
| [`news_identity_guards`](../news_identity_guards.py) | 標題模糊合併之前的防呆,避免把不同事件併成一件 |
| [`news_ids`](../news_ids.py) | 產生每則新聞的固定識別碼 |
| [`announcement_filter`](../announcement_filter.py) | 觀測站例行公告不寫成新聞卡 |
| [`official_announcements`](../official_announcements.py) | 公司身分以證交所公告介面為準,不採用新聞標籤 |
| [`mover_news`](../mover_news.py) | 市值前百大裡當日大漲大跌的個股,補查自家新聞 |
| [`finance_editorial`](../finance_editorial.py) | 金控類新聞的版面保留名額;不掛個股標籤、不影響個股計分 |
| [`tw_policy_sources`](../tw_policy_sources.py) | 台灣政策的一手資料源:行政院公報每日 XML |
| [`local_news_routing`](../local_news_routing.py) | 在分類名額與全域去重之前,先把在地新聞分到正確主題 |
| [`local_news_event_dates`](../local_news_event_dates.py) | 過濾被重新收錄的舊交通管制消息 |
| [`world_severity`](../world_severity.py) | 世界大事的嚴重性分級(純函式,只看標題;無網路、不改權威欄位) |
| [`typhoon_staleness`](../typhoon_staleness.py) | 舊颱風的「現況」新聞被重新收錄時不當成今天的事 |
| [`content_risk`](../content_risk.py) | 供應商以「內容風險」拒收整份提示詞時,拿掉可能觸發的新聞再送 |
| [`company_ingress`](../company_ingress.py) | 用公司登記名稱核對新聞歸屬,不拿搜尋詞當作歸屬證據 |

## 3. 事件辨識與長期記憶

認出多篇報導是同一件事,並跨日追蹤它的發展。

| 模組 | 負責什麼 |
|---|---|
| [`news_events`](../news_events.py) | 結構化新聞事件的純規則層 |
| [`news_clusters`](../news_clusters.py) | 把多家媒體報導的同一件事歸成一群,避免重複計算 |
| [`news_cluster_selection`](../news_cluster_selection.py) | 讓新聞群組的引用只指向後續步驟真的拿得到的新聞 |
| [`event_identity`](../event_identity.py) | 判斷今天的新聞是否延續先前同一個事件 |
| [`event_actions`](../event_actions.py) | 事件動作(併購、財報、裁罰等)的定義表 |
| [`event_graph`](../event_graph.py) | 用程式算出事件之間的關聯 |
| [`event_score`](../event_score.py) | 挑選「昨夜三大重點」的事件計分 |
| [`cross_lang`](../cross_lang.py) | 用數字比對,辨認中英文報導講的是同一件事 |
| [`entity_alias`](../entity_alias.py) | 同一家公司或主題的不同寫法對照 |
| [`subject_identity`](../subject_identity.py) | 判斷兩則內容講的是不是同一個主體 |
| [`story_ledger`](../story_ledger.py) | 跨日追蹤同一個新聞題材的發展階段 |
| [`news_memory`](../news_memory.py) | 新聞記憶庫:保存有日期、有來源的原始報導,不保存模型寫出的結論 |
| [`news_memory_selection`](../news_memory_selection.py) | 從新聞記憶挑選歷史來源時兼顧來源多樣性,不改變事件身分 |
| [`news_research_context`](../news_research_context.py) | 替重點新聞補查歷史來源並整理研究問題;有數量上限、不參與投資判斷 |
| [`news_research_runtime`](../news_research_runtime.py) | 新聞研究流程的執行入口;屬於加值步驟,與渲染和投資計算分離 |
| [`news_temporal_context`](../news_temporal_context.py) | 整理新聞的發布先後;先後順序不代表事件演變或因果關係 |
| [`release_series`](../release_series.py) | 定期公布的數據附上前幾期 |
| [`week_review`](../week_review.py) | 每週回顧:彙整有來源的事件發展;不連網、不呼叫模型 |
| [`week_themes`](../week_themes.py) | 星期日回顧用的本週主題與事件日期 |
| [`week_outlook`](../week_outlook.py) | 週日信的三段程式內容:市場已經押多少、本週最重要的一個風險、每月第一個週日的總經五面向 |
| [`priced_in`](../priced_in.py) | 週日的「市場已經押多少」:取代預測市場表裡的三場聯準會 |
| [`week_risk`](../week_risk.py) | 週日的「本週最重要的一個風險」:固定五格,取代「主題進度」 |
| [`macro_board`](../macro_board.py) | 總經五面向 |
| [`news_slots`](../news_slots.py) | 新聞名額:哪些算昨天寫過、同一件大事最多占幾格、每個來源收幾則 |

## 4. 市場資料與交易日

行情、總經、交易日曆,以及資料過期或缺漏時的補救。

| 模組 | 負責什麼 |
|---|---|
| [`us_market_session`](../us_market_session.py) | 美股交易時段判定,供收盤後(台北 06:00)產出的晨報使用 |
| [`us_quote_backup`](../us_quote_backup.py) | 美股日線的備用來源:Nasdaq 官網的歷史報價 |
| [`us_quote_recovery`](../us_quote_recovery.py) | yfinance 回傳過期日線時,改用 Yahoo 圖表介面做有限次數的補抓 |
| [`us_earnings`](../us_earnings.py) | 重點美股財報日 |
| [`session_calendar`](../session_calendar.py) | 交易日 / 預測目標日 / 突破追蹤 日期工具 |
| [`tw_holidays`](../tw_holidays.py) | 台股休市日 |
| [`official_quotes`](../official_quotes.py) | 個股行情的日期核對:用到的價格必須真的屬於上一個交易日 |
| [`t86_archive`](../t86_archive.py) | 證交所三大法人買賣超(T86)的逐日存檔:已收盤的日子只抓一次 |
| [`bar_gaps`](../bar_gaps.py) | 補上 Yahoo 日線漏掉的交易日 |
| [`second_source`](../second_source.py) | 重要行情的第二來源核對 |
| [`index_open`](../index_open.py) | 加權指數預測的對照值:開盤後第一分鐘(09:01)的指數 |
| [`trading_halts`](../trading_halts.py) | 停牌與台股連假後的開盤估算 |
| [`corporate_splits`](../corporate_splits.py) | 股票/ETF 分割的價格還原 |
| [`futures_roll`](../futures_roll.py) | 美股期貨換月日的漲跌幅核對 |
| [`taiex_close`](../taiex_close.py) | 加權指數昨收:Yahoo ^TWII 少一天時改用證交所收盤 |
| [`market_fresh`](../market_fresh.py) | 總經列的資料新鮮度 |
| [`macro_observation_time`](../macro_observation_time.py) | 總經數據寫進文字時帶上它自己的日期,不讓舊資料看起來像最新報價 |
| [`fomc_calendar`](../fomc_calendar.py) | 把美國官方公布的 FOMC 會議結束日換算成台北的決議與會議紀要公布時刻 |
| [`event_clock`](../event_clock.py) | 行事曆事件的共用時間過濾,與事件來源無關 |
| [`calendar_uncertainty`](../calendar_uncertainty.py) | 只有日期、沒有時間的行事曆項目照樣顯示,不自行編造時間 |
| [`scenario_window`](../scenario_window.py) | 情境預測的時間範圍一律由行事曆計算,不採用模型寫的日期 |
| [`data_quality`](../data_quality.py) | 資料品質檢查:來源有回應、但內容明顯異常時擋下 |
| [`net_retry`](../net_retry.py) | 逾時的同一天再試一次 |
| [`taifex_open`](../taifex_open.py) | 期交所官方開放資料 API:官網報表下載被擋時的備援 |
| [`taifex_night`](../taifex_night.py) | 夜盤台指期的備援 |
| [`official_numbers`](../official_numbers.py) | 官方營收與財報數字 |
| [`sector_rotation`](../sector_rotation.py) | 把既有的五日類股輪動資料彙整成摘要,純計算 |
| [`market_facts`](../market_facts.py) | 兩句官方數字:三大法人現貨買賣超、美債 2 年期與實質利率 |
| [`futures_desk`](../futures_desk.py) | 外資台指期淨空的說法:方向由程式寫,投信的反向部位一起列 |
| [`night_clock`](../night_clock.py) | 價格看到哪一刻為止:夜盤與美股收盤之後的消息,還沒有任何價格反映過 |
| [`news_clock`](../news_clock.py) | 消息時鐘:這則消息什麼時候見報,之後哪個市場開過盤、累計動了多少 |
| [`prior_chapters`](../prior_chapters.py) | 在自己的新聞存檔裡找「同一件事以前的報導」 |
| [`same_facts`](../same_facts.py) | 這一段的數字是不是前兩週就寫過了:先只記錄,不改信 |
| [`fed_odds`](../fed_odds.py) | 聯準會期貨每天押多少:給「市場反映了多少」當依據,並每天記下來 |
| [`reaction_table`](../reaction_table.py) | 近五個交易日的「反應表」:給模型寫「市場反映了多少」用,不顯示在信上 |
| [`co_move`](../co_move.py) | 利率、美元與股市今天是不是同方向、近 60 日的關係有多強 |
| [`open_mood`](../open_mood.py) | 開盤氣氛與今天波動:取代信上的「立場:偏多／中性／偏空」 |
| [`index_drivers`](../index_drivers.py) | 誰推動了指數:台積電一檔貢獻幾點、其他股票合起來漲跌多少,以及櫃買指數有沒有走不同方向 |
| [`market_rules`](../market_rules.py) | 現在生效的市場規則:平盤以下能不能放空 |
| [`nowcast`](../nowcast.py) | 美國通膨公布前後:克里夫蘭聯準銀行的即時估計,以及差多少才算意外 |

## 5. 預測、計分與回測

數值預測與選股研究;係數凍結,改動須有回測證據。

| 模組 | 負責什麼 |
|---|---|
| [`model_confidence`](../model_confidence.py) | 模型信賴集合(MCS)+ 優越預測能力檢定(SPA):回答「合成到底有沒有比單一模型好」 |
| [`model_history_store`](../model_history_store.py) | 共用 model_history loader(純 stdlib,無第三方依賴) |
| [`history_quality`](../history_quality.py) | 研究用歷史資料的保守排除條件;原始存檔與事件分數都不更動 |
| [`valuation`](../valuation.py) | 個股內在價值估算 — 移植 virattt/ai-hedge-fund 的 Valuation agent 邏輯,改吃 FinMind 台股財報 |
| [`forecast_shadow`](../forecast_shadow.py) | 2330、0050 與加權預估公式的並行測試:納入夜盤台指期與連假期間的 ADR |
| [`fair_00662`](../fair_00662.py) | 00662 開盤預估 v3:加入「昨收溢價」 |
| [`fz_score`](../fz_score.py) | 財報品質評分:Piotroski F-score(9 分)+ Altman Z-score(破產風險) |
| [`factor_ic`](../factor_ic.py) | 因子有效性檢驗(Information Coefficient)— 用完整性驗證後的合併歷史面板 |
| [`alpha_factors`](../alpha_factors.py) | WorldQuant Alpha101 風格的公式因子工具箱 + IC 驗效(離線研究、不進每日信) |
| [`overfit_check`](../overfit_check.py) | 回測過度配適檢測:Deflated Sharpe Ratio(DSR)+ Probability of Backtest Overfitting(PBO) |
| [`backtest_runner`](../backtest_runner.py) | 長窗回測(GitHub Actions 跑;那裡 Yahoo 與 TAIFEX 都連得到,本機 Yahoo 被 geo-block) |
| [`portfolio_risk`](../portfolio_risk.py) | 持倉曝險引擎(白話)的純計算核心 |
| [`calibration_table`](../calibration_table.py) | ADR→2330 校準對照的渲染 |

## 6. 證據包與提示詞

把素材編號、控制長度,組成送給模型的內容。

| 模組 | 負責什麼 |
|---|---|
| [`evidence_packet`](../evidence_packet.py) | 組裝送給模型的證據包,格式與模型供應商無關 |
| [`evidence_registry`](../evidence_registry.py) | 登記每個可引用的證據編號:內容、時間、能否用於推論 |
| [`evidence_namespaces`](../evidence_namespaces.py) | 證據編號的命名規則,全系統唯一來源 |
| [`evidence_serialize`](../evidence_serialize.py) | 把證據包轉成文字並計算指紋 |
| [`news_normalize`](../news_normalize.py) | 決定哪些新聞進入證據包,並整理欄位 |
| [`news_facts`](../news_facts.py) | 從新聞取出可引用、可核對的數字 |
| [`source_registry`](../source_registry.py) | 判斷多家媒體是不是真正獨立的消息來源 |
| [`signal_tensions`](../signal_tensions.py) | 用程式找出市場訊號之間的矛盾與同向 |
| [`tension_refs`](../tension_refs.py) | 規範哪些段落可以引用哪些訊號矛盾 |
| [`sector_map`](../sector_map.py) | 產業供應鏈關係表 |
| [`payload_budget`](../payload_budget.py) | 控制送給模型的資料量,避免超過上限 |
| [`payload_compact`](../payload_compact.py) | 資料量仍超標時的第二層壓縮 |
| [`payload_history_context`](../payload_history_context.py) | 提供分析用的歷史背景;有長度上限,且只用當時已知的資料 |
| [`payload_history_dates`](../payload_history_dates.py) | 檢查歷史背景的日期,避免把事後才知道的資料放進分析 |
| [`prompt_profiles`](../prompt_profiles.py) | 管理不同模型使用的提示詞版本 |
| [`writing_rules`](../writing_rules.py) | 兩份提示詞共用的寫作規則 |
| [`news_impact`](../news_impact.py) | 兩條分析路徑共用的「影響」寫法規範;不涉及模型計分或外部事實 |
| [`reader_evidence_writing`](../reader_evidence_writing.py) | 兩條分析路徑共用的證據與因果寫作規範 |
| [`instrument_registry`](../instrument_registry.py) | 判斷文字中的代號或名稱是不是金融標的、屬於哪一種 |

## 7. 呼叫大型語言模型

供應商轉接、重試、備援、費用與輸出格式的還原。

| 模組 | 負責什麼 |
|---|---|
| [`llm_config`](../llm_config.py) | 模型設定的驗證、來源追蹤與時間預算 |
| [`llm_http`](../llm_http.py) | 呼叫模型時的連線重試與逾時處理 |
| [`llm_telemetry`](../llm_telemetry.py) | 記錄每次模型呼叫的用量、時間與結果 |
| [`llm_pricing`](../llm_pricing.py) | 各模型的單價與費用估算 |
| [`deepseek_responses`](../deepseek_responses.py) | DeepSeek Responses API 的轉接層 |
| [`deepseek_calendar`](../deepseek_calendar.py) | DeepSeek 尖峰計價不適用的北京假日清單(已對官方行事曆查證) |
| [`gemini_adapter`](../gemini_adapter.py) | Gemini 備援的型號差異:思考設定、用量欄位與官方牌價 |
| [`extractor_failover`](../extractor_failover.py) | 事件抽取器的備援換手 |
| [`completion_contract`](../completion_contract.py) | 三家模型供應商共用的「回應是否完整」判準 |
| [`json_contract`](../json_contract.py) | 在本機檢查模型輸出是否符合 JSON Schema |
| [`json_parse_diagnostic`](../json_parse_diagnostic.py) | 模型回傳的 JSON 被退件時,只記錄結構形狀、不記錄內容的診斷 |
| [`json_segments`](../json_segments.py) | 模型把一份 JSON 拆成多個相鄰的完整物件時,保守地還原 |
| [`json_stray_brace`](../json_stray_brace.py) | 修正多一個右大括號、導致 JSON 提早結束的單一情況;不處理其他錯誤 |
| [`schema_budget`](../schema_budget.py) | 檢查輸出格式的定義是否小到模型供應商能接受 |
| [`repair_contract_context`](../repair_contract_context.py) | 請模型修復輸出時,把欄位之間的關聯規則一起帶上 |
| [`newsroom`](../newsroom.py) | 分工寫稿:總編定稿單 → 分段撰稿 → 逐句查核 → 潤稿 → 結論 |
| [`newsroom_checks`](../newsroom_checks.py) | 分工寫稿的查核、潤稿、結論核對:交給模型的工作說明,和讀回結果的程式 |
| [`news_graphic`](../news_graphic.py) | 新聞配圖的試行:撰稿時附上圖說,程式逐條核對,只記錄,不放進信裡 |

## 8. 分析結果的驗證

模型寫完之後,由程式檢查證據、數字、立場與因果說法。

| 模組 | 負責什麼 |
|---|---|
| [`analysis_schema`](../analysis_schema.py) | 規定主分析模型必須遵守的 JSON 輸出格式 |
| [`analysis_contracts`](../analysis_contracts.py) | 分析結果的共用結構檢查 |
| [`analysis_validate`](../analysis_validate.py) | 驗證模型引用的證據編號真的存在 |
| [`analysis_grounding`](../analysis_grounding.py) | 檢查分析的說法是否有證據支持 |
| [`analysis_depth`](../analysis_depth.py) | 判斷分析是否「格式合格但內容太淺」,並決定要不要請模型加深一次 |
| [`analysis_stages`](../analysis_stages.py) | 檢查因果鏈的每個階段是否完整、順序是否正確 |
| [`analysis_crosscheck`](../analysis_crosscheck.py) | 檢查分析有沒有漏談重要證據、前後文是否銜接 |
| [`analysis_metrics`](../analysis_metrics.py) | 用固定規則計算分析品質指標,不靠模型評分 |
| [`analysis_origin`](../analysis_origin.py) | 記錄這份分析由哪個模型、哪條路徑產生 |
| [`analysis_recap`](../analysis_recap.py) | 回顧昨日觀點:哪些應驗、哪些改變,只寫新增的部分 |
| [`claim_map`](../claim_map.py) | 記錄每段文字引用了哪些主張,供多個檢查共用 |
| [`legacy_evidence`](../legacy_evidence.py) | 備援路徑的逐句證據核對 |
| [`evidence_autocite`](../evidence_autocite.py) | 引用錯新聞時補上正確來源 |
| [`evidence_context`](../evidence_context.py) | 證據核對前的整理:引用寫法統一,以及兩種不在新聞原句裡的依據 |
| [`evidence_units`](../evidence_units.py) | 備援證據核對(legacy_evidence)的寫法補強 |
| [`headline_amounts`](../headline_amounts.py) | 把標題寫明的金額統一成可比較的數值;單獨的日期或序號不算金額 |
| [`target_price`](../target_price.py) | 目標價金額在原文的位置 |
| [`numeric_evidence_audit`](../numeric_evidence_audit.py) | 統計數字有沒有附來源資訊;只記數量,不記錄私人數值,也不等於查核事實 |
| [`legacy_actor_guard`](../legacy_actor_guard.py) | 備援文字把買方與被收購方寫反時,依來源證據更正 |
| [`news_actor_roles`](../news_actor_roles.py) | 標題點名競爭對手時的角色判定;範圍刻意很窄,不猜公司 |
| [`price_reaction_guard`](../price_reaction_guard.py) | 把沒有根據的「因為某事所以股價漲跌」改成中性說法 |
| [`reader_causality_guard`](../reader_causality_guard.py) | 修正信件中沒有根據的因果說法;只處理已確認的句型 |
| [`reader_hedge_0921`](../reader_hedge_0921.py) | 針對 9/21 信件中避險說法的精確修正;不做一般性改寫 |
| [`reader_hedge_causality_guard`](../reader_hedge_causality_guard.py) | 替「期現貨合計避險」的說法加上限定語;不改來源原文 |
| [`reader_price_causality_guard`](../reader_price_causality_guard.py) | 替 9/23 確認過的股價因果句型加上限定語;引述原文不動 |
| [`conclusion_guard`](../conclusion_guard.py) | 核對結論文字與系統立場是否一致,保守比對、不參與計分 |
| [`figure_guard`](../figure_guard.py) | 寄出前核對分析文字與本報自己的數字,不一致就改正 |
| [`day_words`](../day_words.py) | 日期要配對那一天的收盤;「前日」要寫成昨天 |
| [`record_words`](../record_words.py) | 「一年新高／新低」要和行情表一致 |
| [`stance_authority`](../stance_authority.py) | 核對模型寫的立場是否與 Python 算出的權威立場一致 |
| [`stance_score_alignment`](../stance_score_alignment.py) | 模型抄錯立場分數時直接以 Python 的分數更正,不必付費重問 |
| [`stance_score_claims`](../stance_score_claims.py) | 檢查模型文字裡提到的分數是否與系統分數相符 |
| [`quality_rejection_detail`](../quality_rejection_detail.py) | 區分「最後被退件的原因」與修復過程累積的診斷訊息 |
| [`llm_postprocess`](../llm_postprocess.py) | LLM 分析輸出的後處理純函式 |

## 9. 觀察點與備援延續

昨天說要觀察的事,今天有沒有交代。

| 模組 | 負責什麼 |
|---|---|
| [`call_ledger`](../call_ledger.py) | 判斷帳本:記住每天信上的兩個判斷,到期前用收盤價對答案,看錯就在下一封的前段寫「看錯了」和原因 |
| [`headlines_only`](../headlines_only.py) | AI 寫不出分析的那一天,信裡改放什麼 |
| [`news_corrections`](../news_corrections.py) | 新聞寫錯時公開更正 |
| [`data_watch`](../data_watch.py) | 重大美國數據:公布前一定列出三種情況,公布後隔天一定對照結果 |
| [`legacy_watch`](../legacy_watch.py) | 備援路徑的觀察點跨日追蹤 |
| [`watch_assessment`](../watch_assessment.py) | 觀察點檢討不完整時的保守顯示方式,共用且不改 state |
| [`watch_expiry`](../watch_expiry.py) | 觀察點到期的唯讀診斷,依已知交易日計算 |
| [`fallback_delivered`](../fallback_delivered.py) | 從實際寄出的新聞段落取回有出處的觀點;取回的是觀點,不當作事實 |
| [`fallback_recap`](../fallback_recap.py) | 備援路徑的前次文字摘要;不具權威性,與已驗證的觀點和觀察點分開存放 |
| [`fallback_recap_runtime`](../fallback_recap_runtime.py) | 寄信成功後才保存備援路徑的摘要;保存失敗會留下可見紀錄 |
| [`fallback_watch_gap`](../fallback_watch_gap.py) | 走備援分析而無法驗證到期觀察點時,把這個缺口列出來 |

## 10. 給讀者的文字整理

標題、排序、用語與來源連結;不改證據、不改分數。

| 模組 | 負責什麼 |
|---|---|
| [`analysis_render`](../analysis_render.py) | 把模型輸出的結構化 JSON 轉成晨報文字 |
| [`analysis_render_depth`](../analysis_render_depth.py) | 渲染因果鏈、影響量級與橫向比較等深度欄位 |
| [`card_curation`](../card_curation.py) | 新聞卡的編輯判準:主角要有卡片內容支撐、主題去重、產業輪替、影響標的節制(純函式,無網路) |
| [`editorial_priority`](../editorial_priority.py) | 新聞在信中的排列順序,規則可解釋;與投資計分、三大重點的選擇無關 |
| [`reader_editorial`](../reader_editorial.py) | 顯示用的分段與新舊提示;不改證據、不改分數 |
| [`reader_fact_labels`](../reader_fact_labels.py) | 顯示用的事實標籤;不改來源證據與模型分數 |
| [`reader_prose`](../reader_prose.py) | 產生給讀者看的文字版本;原始分析與稽核資料保持不變 |
| [`reader_revision`](../reader_revision.py) | 給讀者看的保守修訂,並保護尚未完成檢討的觀察點 |
| [`reader_selection`](../reader_selection.py) | 挑選要顯示的內容;唯讀,不呼叫模型、不寫 state |
| [`brief_theme`](../brief_theme.py) | 信件的統一版面:一套顏色、一套字級、一種標題 |
| [`brief_blocks`](../brief_blocks.py) | 信件最前面的幾塊與新聞的手機排版 |
| [`deep_read`](../deep_read.py) | 深度解讀與先看這裡 |
| [`impact_path`](../impact_path.py) | 影響路徑:這件大事會先動到誰,再傳到台股哪裡 |
| [`guidance`](../guidance.py) | 公司這次說的和上次差在哪 |
| [`prose_lint`](../prose_lint.py) | 文風與「還沒完成寫成完成」的檢查 |
| [`figure_wording`](../figure_wording.py) | 新聞裡算錯的百分比、會看錯的期間與沒有根據的方向詞,寄出前由程式改掉 |
| [`cause_rule`](../cause_rule.py) | 漲跌的原因要寫出是誰說的 |
| [`plain_terms`](../plain_terms.py) | 專有名詞第一次出現時,由程式補一句固定的白話 |
| [`one_event`](../one_event.py) | 同一件事全信只寫一次、每則不過長 |
| [`ahead`](../ahead.py) | 接下來的日子:未來三週的行事曆 |
| [`econ_dates`](../econ_dates.py) | 未來三週的美國與台灣重要經濟數據:公布日與前值 |
| [`base_rates`](../base_rates.py) | 大漲或大跌之後隔天怎麼走:用本報存檔的加權收盤計算 |
| [`podcast_card`](../podcast_card.py) | 每日信的 Podcast 卡:一句結論加三點 |
| [`weather_card`](../weather_card.py) | 信首的天氣:今天兩地各一列、警示、一句建議、未來一週一天一欄 |
| [`market_table`](../market_table.py) | 跨市場表現表:同一個市場的 1 日、5 日、1 個月、今年漲跌與一年位置 |
| [`period_card`](../period_card.py) | 週日的「本週成績單」與 1/1 的「年終檢討」 |
| [`sunday_page`](../sunday_page.py) | 週日信前半段的組裝 |
| [`week_watch`](../week_watch.py) | 週日「下週關注」的程式部分:有門檻的事件、一週行事曆,以及下週日對答案 |
| [`week_data`](../week_data.py) | 週日「一週總覽」要用的證交所與櫃買中心資料 |
| [`week_overview`](../week_overview.py) | 週日的「一週總覽」:發生什麼、幅度算不算大、誰造成的、錢往哪裡走 |
| [`week_figures`](../week_figures.py) | 週日「一週總覽」的四張圖 |
| [`week_checks`](../week_checks.py) | 週日回顧寄出前的核對:模型寫的漲跌要和程式算的一致,原因要有這週的報導,數據的公布日要寫對 |
| [`outlook_2027`](../outlook_2027.py) | 2027 展望:只在 2027/1/3(日)的信出現一次 |
| [`tsmc_day`](../tsmc_day.py) | 台積電法說專版:前一天與當天早上寫「先看哪幾格」,隔天早上寫「公司上次說的、這次的實際」 |
| [`cpi_day`](../cpi_day.py) | CPI 公布隔天早上的專版:這次、預期、上次,以及是哪一項在推 |
| [`fed_day`](../fed_day.py) | Fed 決議隔天早上的專版:利率、票數、官員的利率預測,以及聲明改了哪幾句 |
| [`big_day`](../big_day.py) | 大日子專版:Fed 決議、CPI、台積電法說當天,把同主題那則深度解讀換成有對照表的版本 |
| [`revenue_table`](../revenue_table.py) | 月營收總表:每月官方資料到齊後的第一封平日信出現一次 |
| [`forecast_review`](../forecast_review.py) | 開盤預估與檢討:每天公布上一個交易日的誤差,並和「直接用昨收當預測」比較 |
| [`report_polish`](../report_polish.py) | 信件內容的確定性整理 |
| [`report_tidy`](../report_tidy.py) | 模型照不照規則不一定,這幾件事由 Python 收尾 |
| [`news_heading`](../news_heading.py) | 從新聞標題取公司名稱當卡片標籤;不從「受影響標的」反推公司 |
| [`industry_class`](../industry_class.py) | 判斷新聞屬於科技類股或其他類股 |
| [`company_profiles`](../company_profiles.py) | 公司簡介資料 |
| [`econ_terms`](../econ_terms.py) | 經濟專有名詞的中文對照 |
| [`sector_readout`](../sector_readout.py) | 用一句話解讀類股熱度 |
| [`top5_readout`](../top5_readout.py) | 用一句話解讀關注清單 |
| [`content_overlap`](../content_overlap.py) | 偵測顯示內容的重複段落;只影響顯示,不判斷語意真偽 |
| [`source_link_policy`](../source_link_policy.py) | 只有系統實際收集到的來源網址才能變成信中的連結 |
| [`source_placement`](../source_placement.py) | 來源連結移到每一段的最後面 |
| [`session_wording`](../session_wording.py) | 報告日不是交易日時(週六、連假),「今日開盤」要寫成下一個交易日 |
| [`traditional_guard`](../traditional_guard.py) | 寄出前把簡體字換成繁體;繁簡共用字、標籤屬性與網址一律不動 |
| [`prose_join`](../prose_join.py) | 把多個文字欄位接成一段,不更動用詞、數字與不確定語氣 |
| [`weekend_quality`](../weekend_quality.py) | 週末信的閱讀背景說明;離線產生,不推論投資立場或因果 |
| [`journal_selection`](../journal_selection.py) | 挑選要顯示的 PubMed 文獻;不做臨床解讀、不另外呼叫 API |
| [`derm_papers`](../derm_papers.py) | 醫學文獻:列過的不再列、整週收齊再排序、綜合期刊的皮膚科論文、歐洲藥品安全通知 |
| [`weather_dedupe`](../weather_dedupe.py) | 天氣卡片的重複訊息 |
| [`weather_cwa`](../weather_cwa.py) | 天氣備援:中央氣象署「鄉鎮未來 1 週預報」開放資料 |

## 11. Email 版面

HTML 元件、手機閱讀與信件大小。

| 模組 | 負責什麼 |
|---|---|
| [`render_utils`](../render_utils.py) | 渲染格式 helpers |
| [`daily_chart`](../daily_chart.py) | 市場數字下面的一句「值得留意」:今天最不尋常的指標 |
| [`email_mobile`](../email_mobile.py) | 手機窄螢幕的閱讀加強;原始內容完整保留 |
| [`email_markup`](../email_markup.py) | 移除 HTML 排版用的多餘空白;不刪減內容、不改樣式 |
| [`email_size`](../email_size.py) | 量真正寄出去的那一份有多大,超過約 100KB 就留紀錄 |
| [`email_inline`](../email_inline.py) | 信件樣式全部寫在行內,靠繼承省大小 |
| [`mail_design`](../mail_design.py) | 寄出去的那一份套上手機閱讀版型 |
| [`mail_spec`](../mail_spec.py) | 寄出前最後的整理:字級、行高、顏色收斂到一張規格表 |
| [`mail_tables`](../mail_tables.py) | 寄出那一份的表格重排:同一種東西用同一種格子,單位與日期只寫一次 |
| [`mail_tidy`](../mail_tidy.py) | 寄出前最後的整理:只省標籤與樣式,看得到的字、連結與畫面不變 |
| [`mail_charts`](../mail_charts.py) | 信裡的兩張小圖:一年裡的位置、漲跌家數 |
| [`mail_figures`](../mail_figures.py) | 寄出那一刻才放進信裡的小圖 |
| [`daily_figures`](../daily_figures.py) | 平日的三張圖:離看錯還有多遠、外資近 8 個交易日、AI 模型競賽這一個月 |
| [`mail_wide`](../mail_wide.py) | 電腦上並排、手機不變:只用一個行內樣式 `columns` |
| [`mail_wayfinding`](../mail_wayfinding.py) | 寄出前加的路標:「核心到這裡」之後每一段的段號、目錄上的同一個號碼、信末的結束記號 |
| [`mail_subject`](../mail_subject.py) | 信件主旨與收件匣預覽:當天的事寫最前面,報名與日期放最後 |
| [`link_shorten`](../link_shorten.py) | 寄信前把還留著的 Google 新聞轉址換成原文網址 |
| [`email_style_dictionary`](../email_style_dictionary.py) | 把重複的行內樣式集中到信件開頭的樣式表,縮小信件體積 |
| [`email_syntax_compact`](../email_syntax_compact.py) | 寄出前最後一道 HTML 語法精簡,做法保守、不動內容 |
| [`email_content_audit`](../email_content_audit.py) | 直接檢查最後寄出的 HTML 內容是否齊全,不只看模型或 Markdown 階段的計數 |
| [`email_quality_findings`](../email_quality_findings.py) | 針對最後寄出的 HTML,列出讀者看得到的品質問題 |
| [`legacy_layout`](../legacy_layout.py) | 讓特化路徑的分析沿用備援信件的版面 |
| [`reading_guide`](../reading_guide.py) | 信頭寫要讀多久;核心段落之後放分界,列出後面有什麼 |

## 12. Podcast

獨立排程轉錄與摘要,晨報只讀結果。

| 模組 | 負責什麼 |
|---|---|
| [`podcast_digest`](../podcast_digest.py) | Podcast 重點摘要產生器(獨立於晨報主流程) |
| [`podcast_pick`](../podcast_pick.py) | 每天 Podcast:平常 4 則,有股癌新集時 5 則 |
| [`podcast_reupload`](../podcast_reupload.py) | 同一節目「重複上傳」的辨識 |
| [`podcast_dates`](../podcast_dates.py) | 讀取 Podcast 集數的發布日期;不推測錄音日期 |
| [`podcast_input`](../podcast_input.py) | 隔離不可信的逐字稿與重試文字,避免被當成指令 |
| [`podcast_prompt_context`](../podcast_prompt_context.py) | 在提示詞裡用並列的圍欄標示 Podcast 觀點,修復與備援提示共用 |
| [`podcast_evidence`](../podcast_evidence.py) | 把 Podcast 觀點整理成有出處的對照素材;不當作市場事實 |
| [`podcast_stance`](../podcast_stance.py) | 整理來賓對標的的立場並附出處;不作為市場判斷依據 |
| [`claim_ledger`](../claim_ledger.py) | Podcast 對個股的看多看空:當下就記、只增不改,之後補上股價結果 |
| [`podcast_quotes`](../podcast_quotes.py) | 確認節目金句逐字出自逐字稿;只證明有說過,不證明內容正確 |
| [`podcast_topic`](../podcast_topic.py) | 偵測 Podcast 觀點與新聞主題明顯不符的情況;不判斷語意是否一致 |
| [`podcast_overlap`](../podcast_overlap.py) | 挑選與晨報內容重複較少的 Podcast 觀點 |
| [`podcast_comparison`](../podcast_comparison.py) | Podcast 觀點與新聞並列對照,來源摘錄各自獨立核對 |
| [`podcast_revision`](../podcast_revision.py) | 修訂 Podcast 摘要時保留有出處的對照,並限制可新增的內容 |
| [`gooaye_radar`](../gooaye_radar.py) | 股癌雷達(Gooaye Radar):偵測《股癌》新集 → 本地轉錄 → LLM 萃取「討論到的族群 + 立場 + 深入重點」 |

## 13. 體育與預測市場

只供顯示,不進任何投資模型。

| 模組 | 負責什麼 |
|---|---|
| [`sports_season`](../sports_season.py) | 賽季感知的體育整理:季後賽系列戰況、昨日比分、今日焦點 |
| [`sports_quality`](../sports_quality.py) | 體育資料的來源狀態與數字顯示輔助;不推測結果、不連網 |
| [`sports_news_selection`](../sports_news_selection.py) | 體育新聞在顯示上限之前的挑選;不推測比賽結果 |
| [`nba_scoreboard`](../nba_scoreboard.py) | NBA 賽程與比分:有限次數的補抓、辨識比賽狀態、輸出前跳脫 HTML |
| [`apbc`](../apbc.py) | 亞洲職棒冠軍爭霸賽(亞冠賽):中華隊賽程與比分 |
| [`tennis_market_context`](../tennis_market_context.py) | 把網球冠軍預測市場對應到有來源的決賽結果,不用四捨五入的價格判斷 |
| [`tennis_news_context`](../tennis_news_context.py) | 賽果已知時,濾掉同一場決賽的賽前預告 |
| [`polymarket_binary`](../polymarket_binary.py) | 挑出唯一對應的二元(是/否)預測市場,顯示與存檔共用 |
| [`polymarket_outcomes`](../polymarket_outcomes.py) | 先保存完整的市場選項快照,再套用顯示數量上限 |
| [`polymarket_rates`](../polymarket_rates.py) | 聯準會利率相關的預測市場;只供顯示 |
| [`polymarket_pulse_history`](../polymarket_pulse_history.py) | 預測市場的每日歷史,用來顯示變化;寫檔由呼叫端負責 |
| [`polymarket_local_elections`](../polymarket_local_elections.py) | 台灣地方選舉的預測市場價格;只供顯示,不進模型、不用付費介面 |

## 14. 執行紀錄、寄送與狀態

確保信寄得出去、只寄一次,且出錯看得見。

| 模組 | 負責什麼 |
|---|---|
| [`run_manifest`](../run_manifest.py) | 記錄每次執行的耗時、來源狀態與結果 |
| [`run_recording`](../run_recording.py) | 錄下一班晨報寫稿前後的輸入,供之後離線重播:改了提示詞、查核或版面,可以拿真實的早晨重跑,不必付費 |
| [`run_quality`](../run_quality.py) | 判斷今天這封信的品質是否合格 |
| [`quality_metrics`](../quality_metrics.py) | 衡量分析是否真的做到要求,而不只是填滿欄位 |
| [`finding_domains`](../finding_domains.py) | 把每一種品質問題歸類到所屬領域 |
| [`degradation_registry`](../degradation_registry.py) | 所有降級標籤的登記表,說明每種降級代表什麼 |
| [`health_trends`](../health_trends.py) | 讀取 30 天的來源健康紀錄,找出長期異常的來源 |
| [`delivery_contract`](../delivery_contract.py) | 判定一次執行的寄送結果:寄出、刻意不寄或失敗 |
| [`delivery_sla`](../delivery_sla.py) | 計算當日送達期限與營業日 |
| [`schedule_window`](../schedule_window.py) | 排程觸發的時間窗:被 GitHub 拖過午夜的前一天觸發點不可以寄信 |
| [`receipt_handoff`](../receipt_handoff.py) | 發佈寄送收據之前,確認它屬於這一次執行 |
| [`receipt_freshness`](../receipt_freshness.py) | 避免較舊的重跑覆蓋較新的寄送證據 |
| [`state_store`](../state_store.py) | 讀取狀態檔,並區分「檔案壞掉」與「第一次執行」 |
| [`state_publish`](../state_publish.py) | 把每日狀態檔發佈回儲存庫 |
| [`state_migrations`](../state_migrations.py) | 修正舊版本寫壞的歷史資料 |

## 15. 發佈門檻

程式上線前的檢查;`_delivery*.py` 由多個專案共用。

| 模組 | 負責什麼 |
|---|---|
| [`_delivery`](../_delivery.py) | 推送到 main 之前,向 GitHub 查證同一個 commit 的完整 CI 結果 |
| [`_delivery_review`](../_delivery_review.py) | 推送到 main 之前,確認整個 PR 已通過外部模型審查 |
| [`delivery_destination`](../delivery_destination.py) | 推送前確認目的地就是本專案的 GitHub HTTPS 網址,必須完全相符 |
| [`_test_delivery`](../_test_delivery.py) | 發佈門檻的離線測試 |
| [`_test_delivery_review`](../_test_delivery_review.py) | PR 審查門檻的離線測試 |
