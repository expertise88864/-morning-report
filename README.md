# 個人化晨報系統

每天清晨自動閱讀數百則新聞與市場資料，寫成一封有來源、經過程式核對的繁體中文晨報，寄到信箱。

專案從 2026 年 5 月開始開發，目前每天正式運作。讀者是一位關注台股、總經、科技與國際局勢的個人使用者。

## 三分鐘認識這個專案

**要解決的問題**：重要資訊散在數十個媒體、官方網站與 Podcast，每天自己看要花很多時間；直接請 AI 摘要，又可能出現編造的數字、錯誤的來源與沒有根據的因果。

**做法**：能計算的交給程式，AI 負責閱讀與表達。AI 寫完之後，再由程式逐句核對。

```mermaid
flowchart LR
  A[新聞 市場 官方資料 Podcast] --> B[去重 篩選 編號]
  B --> C[程式計算 行情 預測 立場分數]
  C --> D[AI 閱讀並撰寫分析]
  D --> E[程式核對 來源 數字 因果說法]
  E --> F[排版寄出]
  F --> G[保存紀錄 供隔天延續與檢討]
  G --> C
```

**AI 用在哪裡**

| 工作 | 使用的技術 | 程式 |
|---|---|---|
| 撰寫新聞分析 | 大型語言模型（DeepSeek），依編號素材寫作 | `morning_report.py`、`writing_rules.py` |
| 從新聞抽出事件 | 大型語言模型輸出結構化資料，再由規則驗證 | `news_events.py`、`extractor_failover.py` |
| Podcast 摘要 | 本機語音辨識（faster-whisper）加語言模型 | `podcast_digest.py` |
| 開盤預測 | 多個統計模型加權，並依過往誤差校正 | `morning_report.py` |
| 選股研究 | Ridge 迴歸、機率校準、滾動驗證 | `morning_report.py`、`backtest_data/`、`overfit_check.py` |

**與一般 AI 摘要不同的地方**

1. **數字要有出處**：新聞段落的金額與漲跌幅，若在引用的新聞、行情或官方財報裡都找不到，會標上「（未核實）」。
2. **立場不由 AI 決定**：市場立場由 11 個指標計算，AI 只負責解釋。
3. **有記憶**：同一事件跨日追蹤，只寫新進展；定期公布的數據會附上前幾期。
4. **可檢討**：每個預測都記錄下來與實際結果比較，包含表現不好的項目。
5. **容許部分失敗**：個別來源失敗只會少一塊內容；寄送另有多層觸發與檢查。

## 實際成效

以下由儲存庫內的紀錄計算，截至 2026-12-22。

**開盤預測**（每日寄信前預測，與實際開盤比較）

| 標的 | 樣本 | 方向正確率 | 若每天都猜上漲 | 平均誤差 | 直接用前一日收盤的誤差 |
|---|---|---|---|---|---|
| 2330 台積電 | 145 日 | 78.6% | 51.7% | 1.05% | 1.38% |
| 0050 | 143 日 | 81.8% | 56.9% | 0.99% | 1.35% |
| 加權指數 | 148 日 | 81.0% | 55.6% | **0.72%** | **0.56%** |

- 加權指數的方向判斷有效，但**全期平均的點位誤差比直接用前一日收盤還大**，而且前後期差異明顯：

  | 期間 | 樣本 | 預測平均誤差 | 直接用前一日收盤的誤差 |
  |---|---|---|---|
  | 5～10 月 | 112 日 | 0.66% | 0.33% |
  | 11 月起 | 36 日 | 0.91% | 1.27% |

  5～10 月的官方開盤指數多半貼近前一日收盤；11 月起開盤跳動變大，預測才優於基準。後段樣本仍少，差異尚未達統計顯著，而且分界是事後觀察到的。
- 期間內模型曾改版，數字是實際寄出版本的成績，不是單一模型的回測。
- 預測的是**開盤價**。開盤前，美股與夜盤已反映大部分資訊，因此方向正確率高不代表能獲利。

**寄送與成本**

| 項目 | 結果 |
|---|---|
| 最近 60 天 | 全部寄出，其中 53 天在 07:00 前寄達；寄達時間中位數 06:17 |
| 2026-07-31 以來 | 145 天中有 1 天沒有寄送紀錄（10 月 13 日） |
| 每班處理的新聞 | 約 650 則，去重後約 550 則 |
| 每班執行時間 | 約 11 分鐘 |
| 每班模型費用 | 約 US$0.04，不含 Podcast 摘要 |

後三項為近 26 個平日班次的統計。

**品質保證**：4,700+ 測試（展開參數後約 5,900 項），不連網即可執行。每次上線都要通過完整 CI，並由另一個 AI 模型獨立審查程式；審查額度用完時會標記待補審，不視為通過。

## 目前的限制

- 核對的對象是來源與數字，不是語意；AI 的推論仍可能有誤，重要決定請點開原文。
- 部分新聞只能讀到標題，系統會標明並避免把這類新聞當成主要重點。
- 為單一使用者設計，沒有多人帳號或網頁介面。
- 內容僅供參考，不構成投資建議；系統不下單、不交易。

## 文件導覽

| 你是 | 建議閱讀 |
|---|---|
| 專案審查者 | 本頁上半部 → [系統架構](docs/ARCHITECTURE.md) 的第 3、4 節 |
| 接手的工程師 | [接手手冊](docs/HANDOVER.md) → [系統架構](docs/ARCHITECTURE.md) → [模組地圖](docs/MODULES.md) |
| 想自己架設的人 | 本頁「一、初次設定」以下 |

## 信件內容

| 區塊 | 內容 | 主要資料來源 |
|---|---|---|
| 總經指標 | 美股、波動率、半導體指數、匯率、利率、商品 | Yahoo Finance、證交所 |
| 預測市場 | 聯準會利率、選舉等市場機率；只供參考，不進模型 | Polymarket |
| 行情與開盤展望 | 加權指數、2330、0050 開盤預測，00662 公允價 | 期交所、內部模型 |
| 昨夜三大重點、世界大事 | 事件經過、影響與後續觀察 | 媒體 RSS、Google 新聞、SEC |
| 科技與其他類股 | 依公司分列的新聞分析 | Google 新聞、公開資訊觀測站 |
| Podcast 重點 | 平常 4 則，有股癌新集時 5 則 | 12 個節目，獨立排程轉錄 |
| 生活資訊 | 天氣、體育、在地快訊、醫學文獻 | Open-Meteo、ESPN、PubMed 等 |

星期日改寄較短的週末信，沒有新內容時不寄。

---

## 一、初次設定(一次性,約 30 分鐘)

### 步驟 1:申請 Gmail App Password

1. https://myaccount.google.com/security 確認兩步驟驗證已開啟
2. https://myaccount.google.com/apppasswords 建立「Morning Report」,複製 16 碼密碼

### 步驟 2:申請 LLM API Key

| Provider | 申請處 | 備註 |
|---|---|---|
| `deepseek`(**預設**) | https://platform.deepseek.com | `DEEPSEEK_API_KEY`;固定 `deepseek-v4-flash` + 思考模式;唯一支援結構化路徑的 provider |
| `gemini`(備援) | https://aistudio.google.com/apikey | `GEMINI_API_KEY` |
| `anthropic` | https://console.anthropic.com | `ANTHROPIC_API_KEY` |
| `openai` | https://platform.openai.com | `OPENAI_API_KEY`;抽取器備援也會用到;走單一提示詞路徑 |

各家費用請以官方牌價為準。建議同時設 `GEMINI_API_KEY` 當備援;全部 LLM 失敗時,仍會寄出含行情與新聞的基本版。

### 步驟 3:建立 GitHub repo 並上傳全部檔案

**建議設為 Private**:`state/` 會保存每天的信件存檔與關注主題。

### 步驟 4:設定 GitHub Secrets / Variables

| Name | 必填 | 放哪 | 說明 |
|---|---|---|---|
| `GMAIL_USER` / `GMAIL_APP_PASSWORD` | ✅ | Secret | 寄信帳號與 App Password |
| `RECIPIENT` | 選填 | Variable 或 Secret | 收件人,逗號分隔多位;不設寄給自己 |
| `DEEPSEEK_API_KEY` | ✅(預設 provider) | Secret | |
| `GEMINI_API_KEY` | 建議 | Secret | 備援 |
| `ANTHROPIC_API_KEY` | 選填 | Secret | |
| `OPENAI_API_KEY` | 選填 | **Secret** | 用 `openai` provider 時必填 |
| `CONTACT_EMAIL` | 選填 | Secret | SEC EDGAR User-Agent;預設用 GMAIL_USER |
| `PORTFOLIO_1` / `PORTFOLIO_2` | 選填 | Secret | 持股(`2330:5,0050:10` 或 JSON);信中只顯示彙總 %,**明細絕不落地** |
| `PORTFOLIO_1_NAME` / `PORTFOLIO_2_NAME` | 選填 | Variable | 倉位顯示名 |
| `FINMIND_TOKEN` | 選填 | Secret | 提高 FinMind 配息 API 額度 |
| `NBA_FAVORITE_TEAMS` | 選填 | Variable | 逗號分隔關注隊(如 `Celtics,Lakers`) |
| `EMAIL_OVERFLOW_MODE` | 選填 | Variable | `full`(預設,不砍內容)/`keep`/`trim` |

#### 切換 LLM 模型(全部是 **Variable**,不是 Secret)

> ⚠ **Variables 與 Secrets 是兩個不同的分頁。** workflow 讀的是 `vars.X`,讀不到 Secret。
> 設錯地方不會有錯誤訊息,只會繼續使用預設值。
> 實際使用的值與來源記在 `state/run_manifest.json` 的 `llm.config.sources`:
> `repo_variable`(你設的)、`workflow_default`(沒設,用預設)、`workflow_fixed`(固定值)。
> `llm.config_issues` 只列真正的設定錯誤。

| Variable | 預設 | 說明 |
|---|---|---|
| `LLM_PROVIDER` | `deepseek` | `deepseek` / `openai` / `gemini` / `anthropic` |
| `DEEPSEEK_REASONING_EFFORT` | `high` | 2026-09-19 使用者核可;兼顧分析完整度與輸出預算 |
| `OPENAI_MODEL` | `gpt-5.6-terra` | 主分析模型 |
| `OPENAI_REASONING_EFFORT` | `medium` | 支援值依模型與 endpoint 而定;額度與 timeout 會一起放大 |
| `EXTRACTOR_PROVIDER` | 空 | 事件抽取器可獨立指定;空 = 跟隨主分析 |
| `OPENAI_EXTRACTOR_MODEL` | `gpt-5.6-luna` | 抽取是機械性任務,不必用旗艦 |
| `OPENAI_EXTRACTOR_REASONING` | `low` | 刻意壓低:推理吃光額度會導致 0 產出 |
| `LLM_TOTAL_TIMEOUT_SECONDS` | 空 | 空 = 由程式依 provider 與推理強度算(見 `llm_telemetry.timeout_base`);設了會**壓過**自動放大 |
| `LLM_REQUEST_TIMEOUT_SECONDS` | 空 | 同上;另受「不得超過總預算 70%」上限 |
| `LLM_PRIMARY_PROMPT_PROFILE` | 空 | 分析路徑。空 = 依 provider 自動選(deepseek→`luna56_xhigh_v1` 結構化路徑、其餘→`deepseek_legacy_v1` 單一提示詞路徑)。**本專案正式信目前走單一提示詞路徑**,差別見 [系統架構](docs/ARCHITECTURE.md) 第 5 節 |
| `OPENAI_STORE` | `0` | 1 = 允許 OpenAI 保存這次請求。預設 0 |
| `OPENAI_TEXT_VERBOSITY` | `high` | Responses 的 `text.verbosity` |
| `OPENAI_REASONING_SUMMARY` | `auto` | 推理摘要,**僅供遙測不進信件**;需組織驗證,取不到不算錯 |
| `OPENAI_REASONING_CONTEXT` | `current_turn` | 晨報每天是獨立判斷,故不沿用先前回合 |
| `OPENAI_PROMPT_CACHE_TTL_SECONDS` | 空 | 快取存活秒數。空 = 用 provider 預設 |

上表的預設值由 `tests/test_workflow_contract.py` 與 workflow 逐格比對,兩邊不一致時測試會失敗。

推理強度會同時放大**輸出額度**與**時間預算**(`llm_telemetry.CAP_MULTIPLIER`、`EFFORT_TIME_MULTIPLIER`);只放大額度會導致逾時。

### 步驟 5:在 Actions 手動執行 Morning Report

這會真的寄出一封信並產生模型費用,只用來確認初次設定。

---

## 二、排程

| Workflow | 台北時間 | 功能 |
|---|---|---|
| `morning-report-b.yml` | 05:07、05:52、06:42 | 主晨報;後兩班是補漏,已寄過就直接結束 |
| `report-watchdog-b.yml` | 08:17 | 檢查今天的信是否寄出 |
| `podcast-digest.yml` | 03:30、09:30、15:30、21:30 | Podcast 轉錄與摘要 |
| `ci.yml`、`delivery.yml` | 每次推送與 PR | 語法、風格、型別、完整測試與發佈門檻測試 |
| `monthly-ic-report.yml` | 每月 1 日 10:00 | 預測因子的離線檢討報告 |
| `deps-canary.yml`、`lock-refresh.yml` | 每週一、每月 1 日 | 套件相容性檢查與鎖定版本更新 |
| `gooaye-radar.yml` | 停用中 | 股癌新集的獨立分析信 |

GitHub 排程可能延遲或漏跑,因此另有 [Cloudflare 觸發程式](ops/cloudflare-morning-trigger/README.md) 於 06:05 檢查並補啟動。

---

## 三、程式架構

- [系統架構](docs/ARCHITECTURE.md):八個處理階段、AI 防錯方式、狀態檔與設計取捨
- [模組地圖](docs/MODULES.md):每個程式檔負責什麼,由程式自動產生
- [接手手冊](docs/HANDOVER.md):環境、常見修改、上線流程與故障排查

```
morning_report.py     主程式,八個階段的流程
*.py                  依功能拆分的模組(見模組地圖)
tests/                離線測試;tests/incidents/ 是實際事故的回歸測試
tools/                審查、稽核、告警與產生文件的工具
backtest_data/        回測程式與每月報告
ops/                  Cloudflare 觸發程式
state/                執行狀態與歷史,由正式排程自動寫入
```

---

## 四、預測模型(計分與係數凍結,改動需回測)

- **2330 開盤**:以四種方法估算 —— 跟隨 ADR 漲跌幅、ADR 與現股的比值回歸、ADR 影響衰減、近五日動能;依各自近期誤差加權,再修正系統性偏差。
- **加權指數開盤**:依前一日收盤、半導體指數、台積電 ADR 與夜盤台指期估算。
- **0050 開盤**:由 2330 與加權指數的預測推算。
- **00662 公允價**:依 QQQ、匯率與折溢價估算。
- **台股觀察名單**:市值前百大的法人籌碼、月營收與大戶持股,經 Ridge 迴歸、產業中性化與機率校準排序;屬相對排名,不是買賣建議。

---

## 五、預測市場(Polymarket)

使用免金鑰的公開介面,連續失敗會停止呼叫,並有總時間上限,不拖累晨報。
所有機率只供顯示,不進入計分;本專案不下單、不交易。

體育區塊中,「賭盤(90分鐘)」是含和局的單場市場,「冠軍機率」是整屆奪冠市場,兩者不可混稱。

---

## 六、Email 大小

`EMAIL_OVERFLOW_MODE=full`(預設)接受 Gmail 在約 102 KB 處摺疊,不刪內容;
`trim` 會依優先序縮減,被刪掉的 Podcast **不會**標成已顯示。

---

## 七、本地測試

```bash
# 測試工具(pytest / PyYAML / ruff)與正式環境的套件分開,本機開發請裝這一份。
pip install -r requirements-dev.txt
python -m ruff check .
pytest -q                        # 不連網、不寄信、不呼叫付費模型
```

`DRY_RUN=1` 會連真實資料並**呼叫付費模型**,只是不寄信。本專案目前禁止為測試或預覽執行它;
內容改動以隔天的正式晨報驗收。

---

## 八、成本

| 項目 | 費用 |
|---|---|
| DeepSeek API:晨報主分析與事件抽取 | 每班約 US$0.04(2026-12 近 26 個平日班次平均) |
| DeepSeek API:Podcast 摘要 | 另計,未列入上列數字 |
| GitHub Actions | 依儲存庫類型與方案的免費額度而定 |
| 其餘資料源 | 使用免費介面 |

---

## 九、故障排查

- **沒收到信** → 先看 Actions 最近一次執行與 `state/delivery_receipt.json`。資料源失敗會降級寄出,「完全沒信」通常是 SMTP 或排程問題。
- **信少了一塊** → 看 `state/run_manifest.json` 的 `degraded_steps`。
- **Polymarket 全缺** → 可能是連續失敗後停止呼叫,隔天自動恢復。
- **state 發佈失敗** → 信已寄出不受影響,另有告警信。
- **部分政府網站抓不到** → 對方憑證格式不完整,改用新聞來源替代;**不得關閉憑證驗證**。

更多情況見 [接手手冊](docs/HANDOVER.md)。

---

## 十、開發紀律

1. **計分與預測係數凍結**:任何改動需先有回測證據,並經使用者同意。
2. **先確認資料源可用**:新增來源或查詢前,先實測筆數與內容。
3. **上線前雙重檢查**:每個 PR 都要跑完整 CI 與外部模型的唯讀審查(`tools/pr_review.py`)。
4. **隱私**:持股明細只存在 Secrets;信件存檔去識別。
5. **顯示與計算分離**:隱藏的卡片只關閉顯示;新增資訊不自動進入計分。
6. **降級優先**:每個來源獨立處理錯誤;內容可以少一塊,信必須寄出。

### 更換模型

「Validate LLM Config」等付費檢查目前停用。更換前請查證供應商文件中的模型名稱、推理強度與結構化輸出支援;
更換後看隔天 `state/run_manifest.json` 的 `llm.config` 與實際信件。

### 儲存庫的限制

- 儲存庫若為公開,`state/` 與查詢主題會透露個人關注的領域。
- `state/` 每天寫回儲存庫,長期會讓 Git 歷史變大。
- `state/model_history/` 只保存 520 個交易日。
