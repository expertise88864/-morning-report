# 工程師接手手冊

## 第一天

1. 讀 [ARCHITECTURE.md](ARCHITECTURE.md)。
2. 在 `morning_report.py` 找到 `main()` 與 `_PIPELINE`，依序瀏覽八個 `_phase_*` 函式。
3. 建立環境並執行檢查。測試不連網、不寄信、不呼叫付費模型。

```bash
pip install -r requirements-dev.txt
python -m ruff check .
python -m pytest -q
```

完整測試約需十多分鐘；開發時先跑相關的測試檔。

4. 看最近一次執行：`state/run_manifest.json` 有各階段耗時、來源狀況、模型用量與寄送結果。

## 不能破壞的事

| 規則 | 說明 |
|---|---|
| 晨報不可中斷 | 新的抓取或解析都要能失敗而不影響寄信 |
| 持股不得外流 | 不得出現在信件明細、提示詞、狀態檔或紀錄；儲存庫目前是公開的 |
| 預測與計分係數不可任意修改 | 需要回測證據，而且使用者同意 |
| 不為測試呼叫付費模型 | 包含 `DRY_RUN`：它不寄信，但會產生費用 |
| 不得繞過發佈檢查 | 不使用 `--no-verify`、不強制推送、不降低測試門檻 |

完整規則以 [CLAUDE.md](../CLAUDE.md) 為準。該檔保留了多代規則，互相衝突時以日期最新的定案為準。

## 常見工作

| 想做的事 | 從哪裡改 | 注意 |
|---|---|---|
| 新增或調整新聞搜尋 | `gnews_registry.py` | 每條只取前 10 則；空格代表「而且」，`OR` 代表「或」。新增 `世界-` 類別時，`news_coverage.py` 的 `WORLD` 要一起改 |
| 調整 Podcast 節目 | `podcast_digest.py` 的 `PODCASTS`；每日配額在 `podcast_pick.py` | 先確認節目仍在更新 |
| 調整寫作要求 | `writing_rules.py`，以及主程式的 `_build_prompt` | 能由程式保證的，不要只寫在提示詞裡 |
| 補強數字核對 | `evidence_units.py` | 先用真實信件的句子寫測試 |
| 新增信件區塊 | 階段 1～4 抓資料，`render_html` 排版 | 排版函式不得連網 |
| 新增狀態檔 | 主程式 `_state_push_paths()` 的檔名清單 | 漏登記的檔案不會被保存 |
| 新增根目錄模組 | `tools/gen_module_map.py` 分組，`tests/test_module_size_freeze.py` 登記行數 | 接著執行 `python tools/gen_module_map.py` |
| 更換模型 | [README 的模型設定表](../README.md) | 設在 GitHub 的 Variables，不是 Secrets |

新模組不要 `import morning_report`，否則會循環引用；需要的函式由呼叫端傳入。`gooaye_radar.py` 是獨立程式，屬於例外。

## 從修改到上線

```mermaid
flowchart LR
  A[本機測試] --> B[推到 codex/ 分支]
  B --> C[GitHub 完整 CI]
  B --> D[PR 外部模型審查]
  C --> E{同一個 commit 都通過}
  D --> E
  E --> F[推到 main]
  F --> G[確認 main 的 CI]
  G --> H[隔天正式信驗收內容]
```

指令與例外情況見 [REMOTE_CI_DELIVERY.md](../REMOTE_CI_DELIVERY.md)。審查意見要逐條查證，只修正確認屬實的問題。

## 出事時先看哪裡

| 狀況 | 檢查順序 |
|---|---|
| 沒收到信 | GitHub Actions 的 Morning Report → `state/delivery_receipt.json` → [Cloudflare 觸發程式](../ops/cloudflare-morning-trigger/README.md) 的紀錄 |
| 信少了一塊 | `run_manifest.json` 的 `degraded_steps`，對照 `degradation_registry.py` |
| 數字被標「（未核實）」 | `run_manifest.json` 的 `llm.legacy_evidence`，會列出句子與引用的新聞 |
| 想知道今天寄的是分工稿還是單次寫法 | `run_manifest.json` 的 `llm.editorial`：`status` 是 `used` 才是分工稿，其他狀態看 `reason`；各步驟耗時在 `steps` |
| 某來源長期沒資料 | `state/source_health_history.json`，或每月報告的零命中清單 |
| 程式異常結束，代碼 139 | 原生函式庫當機；重試邏輯在 `tools/native_crash_retry.py` |
| 模型設定好像沒生效 | `run_manifest.json` 的 `llm.config.sources`，會寫明每個值的來源 |

需要補寄時，在 GitHub Actions 手動執行 Morning Report。這會真的寄信並產生模型費用。

## 程式註解的慣例

- 模組第一行用一句話說明用途，會自動出現在 [MODULES.md](MODULES.md)。
- 註解主要記錄**為什麼**這樣做，常附日期與實際案例；「12-22 實信」代表當天寄出的信。
- 「外審」指外部模型的程式審查；「批#」「P1」「r2」是歷史批次、嚴重度與審查輪次，略過不影響理解。
- `legacy`、「備援」、`luna` 的含義見 [架構文件第 6 節](ARCHITECTURE.md)。

## 已知的技術債

1. `morning_report.py` 過大。拆分方法見 [A5_MODULARIZATION_MAP.md](../A5_MODULARIZATION_MAP.md)；`tests/test_module_size_freeze.py` 防止它繼續變大。
2. `state/story_ledger.json` 改成一筆一行後仍約 45 MB，GitHub 單檔上限是 100 MB，需要決定保留多久。
3. 加權指數的開盤預測和 09:01 的指數比，平均誤差低於直接採用前一日收盤；和 09:00 的官方開盤指數比則相反，原因見 [README 的成效表](../README.md)。
4. 歷史行情曾有 45 個交易日存錯（清單在 `official_quotes.py` 的 `KNOWN_WRONG_SESSIONS`，2026-12-22 發現）。45 天都已更正；之後每個交易日在隔天再核對，`state/model_history/` 的紀錄帶 `quotes_checked` 代表核對過。每月回測報告若產生於更正之前，應重跑後再引用。
   法人買賣超也有四天存錯（2026-11-05、12-07 全為 0，11-30 是 11-27 的資料，11-10 是 11-11 的資料），2026-12-30 用證交所 T86 重算 `foreign_lot` 等 9 個欄位；同一算法算出的買賣超張數和 11、12 月其他 36 個交易日的存檔一致。11-11 那天沒有存到法人欄位，維持空白。當時算好的分數與預測沒有改。
5. 模型審查遇到額度用完後，同一段對話會留下失敗的回應，之後續審一律無法通過模型身分檢查。遇到時不加 `--resume`，改開新對話重新首審。
6. `CLAUDE.md` 與 `AGENTS.md` 累積多代規則，閱讀成本高。

## 歷史文件

以下保留決策過程，**內容不一定符合現況**：

- [ARCHITECTURE_REVIEW_2026-07.md](../ARCHITECTURE_REVIEW_2026-07.md)、[CODE_REVIEW_2026-09-05.md](../CODE_REVIEW_2026-09-05.md)、[CODE_REVIEW_2026-10-09.md](../CODE_REVIEW_2026-10-09.md)：歷次檢視
- [NEWS_QUALITY_2026-09-06.md](../NEWS_QUALITY_2026-09-06.md)、[NEWS_RESEARCH_DESIGN.md](NEWS_RESEARCH_DESIGN.md)：新聞品質與研究功能的設計
- [LUNA_EXPERIMENT.md](LUNA_EXPERIMENT.md)、[20d_horizon_design.md](20d_horizon_design.md)：模型比較與較長期預測的研究
