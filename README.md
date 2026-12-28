# 個人化晨報系統

每天清晨執行一次的批次程式：抓取數百則新聞與市場資料，計算開盤預測與市場立場，請大型語言模型（LLM）撰寫繁體中文分析，再由程式核對數字與來源，最後寄出一封 HTML 信。

2026 年 5 月開始開發，目前每天正式運作，讀者是一位關注台股、總經、科技與國際局勢的個人使用者。

| 項目 | 現況 |
|---|---|
| 執行環境 | GitHub Actions 排程批次；沒有常駐伺服器，也沒有資料庫 |
| 語言與主要套件 | Python 3.11、NumPy、pandas、requests、feedparser、yfinance、trafilatura；Podcast 另用 faster-whisper |
| 模型 | 主分析與事件抽取使用 DeepSeek；數值模型以 NumPy 實作，沒有使用機器學習框架 |
| 規模 | 根目錄約 300 個模組、約 7.2 萬行，其中 `morning_report.py` 約 2.6 萬行；5,300+ 測試（展開參數後約 7,000 項） |
| 狀態儲存 | `state/` 內的 JSON 與 gzip 檔，由獨立的工作檢查後提交回儲存庫 |
| 每班資源 | 約 11 分鐘、約 US$0.04 模型費用（不含 Podcast 摘要） |

## 核心設計

**能計算的交給程式，LLM 負責閱讀與表達，寫完再由程式核對。**

```mermaid
flowchart LR
  A[新聞 市場 官方資料 Podcast] --> B[去重 分級 歸群 編號]
  B --> C[程式計算 預測 立場 選股]
  C --> D[LLM 依編號素材撰寫]
  D --> E[程式核對 來源 數字 因果]
  E --> F[排版寄出]
  F --> G[(state 紀錄與記憶)]
  G --> B
  G --> C
```

| 決定 | 作法 | 程式 |
|---|---|---|
| 數字要能追到來源 | 每則新聞有 `[N12]` 這類編號；新聞段落的金額與漲跌幅，若在引用來源、行情或官方財報都找不到，標上「（未核實）」 | `legacy_evidence.py`、`evidence_units.py` |
| 立場由程式決定 | 11 個指標各給 −1、0、+1 後加總；LLM 只負責解釋，寫出不同立場時，結論改用程式產生的文字 | `morning_report.py` 的 `render_html`、`conclusion_guard.py` |
| 事件有跨日狀態 | 事件識別、題材階段與歷史報導分開保存；階段轉換由規則決定 | `event_identity.py`、`story_ledger.py`、`news_memory.py` |
| 預測要能檢討 | 寄信前寫下預測，之後以實際結果結算 | `morning_report.py` 的 `update_forecast_ledger` |
| 局部失敗不影響寄信 | 每個來源各自處理錯誤，失敗就少一塊並記錄原因 | `degradation_registry.py`、`run_quality.py` |
| 外部文字不能下指令 | 先移除可疑指令、限制長度，再放進標明不可信的圍欄 | `morning_report.py` 的 `_sanitize_untrusted_text` |

完整流程、模型公式與狀態格式見 [系統架構](docs/ARCHITECTURE.md)。

## 功能

| 信件區塊 | 內容 | 主要資料來源 |
|---|---|---|
| 今日結論與三個判斷 | 一句話結論、導言，以及三個附「什麼情況代表看錯」的判斷 | 內部計分與 LLM |
| 預測與檢討 | 加權指數、2330、0050 開盤預測與 00662 公允價；同表列出上次誤差、平均誤差與「直接用昨收」的誤差 | 期交所（官網擋程式時改用其開放資料，夜盤改用鉅亨與 FinMind）、內部模型 |
| 跨市場表現 | 股市、利率、匯率、商品與波動率的 1 日、5 日、1 個月、今年漲跌與一年位置；台積電推動了大盤幾點、平盤以下能不能放空 | Yahoo Finance、證交所、櫃買中心 |
| 關鍵數據的三種情況 | 未來 48 小時最重要的一項數據，三種結果各對應的市場反應；美國通膨公布前後附模型估計與差多少才算意外 | 財經行事曆、克里夫蘭聯準銀行與 LLM |
| 接下來的日子 | 未來三週的美國與台灣經濟數據、休市日、結算日與法說會 | 美國勞工統計局、普查局、經濟分析局、FRED，主計總處預告發布時間表 |
| 預測市場 | 聯準會利率、選舉等市場機率；只供參考，不進模型 | Polymarket |
| 週日專欄 | 一週總覽（股匯利率、每天漲跌、類股貢獻、法人與融資，四張圖）、市場已經押多少、本週最重要的一個風險（到期自動對答案）、每月一次總經五面向；數字全由程式計算 | 聯邦基金期貨與選擇權（Yahoo）、Kalshi、Polymarket、FRED |
| 昨夜重點、世界大事 | 每則標題獨立一行,敘述分成短段落,最後一行是把握程度與來源 | 媒體 RSS、Google 新聞（含英文「世界」主題，優先附中文報導）、法廣中文、SEC |
| 科技與其他類股 | 依公司分列的新聞分析 | Google 新聞、公開資訊觀測站、Techmeme、OpenAI、Google AI、iThome、SK 海力士、三星、DIGITIMES、Korea Herald、韓聯社 |
| Podcast 重點 | 平常 4 則，有股癌新集時 5 則 | 12 個節目，獨立排程轉錄 |
| 生活資訊 | 天氣、體育、在地快訊、醫學文獻 | Open-Meteo（備援：中央氣象署）、ESPN、PubMed 等 |

星期日改寄較短的週末信，沒有新內容時不寄。

## 運作結果

由儲存庫內的紀錄計算，截至 2026-12-22。

**開盤預測**（寄信前預測，與實際開盤比較）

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
- 選股名單**目前沒有顯示出優於大盤的能力**：用更正後的價格重算（截至 2026-12-21），5 日平均超額 -0.30%（77 期，51% 勝過大盤），20 日 -1.68%（40 期，38%）。信中同時列出近 12 期與累計。

**寄送**

| 項目 | 結果 |
|---|---|
| 最近 60 天 | 全部寄出，其中 53 天在 07:00 前寄達；寄達時間中位數 06:17 |
| 2026-07-31 以來 | 145 天中有 1 天沒有寄送紀錄（10 月 13 日） |
| 每班處理的新聞 | 約 650 則，去重後約 550 則（近 26 個平日班次） |

## 已知限制

- 核對的對象是來源與數字，不是語意；LLM 的推論仍可能有誤。
- 部分新聞只能讀到標題，系統會標明，並避免當成主要重點。
- 主分析只用一家供應商；失敗時寄出由程式產生的基本版，不換另一家代寫。
- 每日五檔觀察名單的 5 日與 20 日成效期間互相重疊，不是獨立樣本；期間內遇除權息、停牌或停牌資料缺漏的期數不計。
- 2026-12-22 逐日比對證交所後，發現歷史行情有 45 個交易日存到別天的價格或加權收盤。程式會在上線後數個早上內自動更正，之後每個交易日都在隔天再核對一次。更正前的模型訓練與回測結果含有這些錯誤。
- 選股模型的自我監測目前顯示異常，系統已自動扣分並放寬預測區間。
- `morning_report.py` 仍然過大，正在逐步拆分。
- 為單一使用者設計，沒有多人帳號或網頁介面。
- 內容僅供參考，不構成投資建議；系統不下單、不交易。

## 文件導覽

| 目的 | 閱讀 |
|---|---|
| 理解設計、模型與資料流 | [系統架構](docs/ARCHITECTURE.md) |
| 修改程式、上線、排查問題 | [接手手冊](docs/HANDOVER.md) |
| 查某個模組負責什麼 | [模組地圖](docs/MODULES.md)（由程式自動產生） |
| 自行架設 | 本頁「一、初次設定」以下 |

---

## 一、初次設定(一次性,約 30 分鐘)

### 步驟 1:申請 Gmail App Password

1. https://myaccount.google.com/security 確認兩步驟驗證已開啟
2. https://myaccount.google.com/apppasswords 建立「Morning Report」,複製 16 碼密碼

### 步驟 2:申請 LLM API Key

| Provider | 申請處 | 備註 |
|---|---|---|
| `deepseek`(**預設**) | https://platform.deepseek.com | `DEEPSEEK_API_KEY`;固定 `deepseek-v4-flash` + 思考模式;唯一支援結構化路徑的 provider |
| `gemini` | https://aistudio.google.com/apikey | `GEMINI_API_KEY`;也是事件抽取器的備援 |
| `anthropic` | https://console.anthropic.com | `ANTHROPIC_API_KEY` |
| `openai` | https://platform.openai.com | `OPENAI_API_KEY`;也是事件抽取器的備援;走單一提示詞路徑 |

各家費用請以官方牌價為準。**備援只涵蓋事件抽取**:主供應商連線失敗或帳號不可用時,抽取器會改用已設定金鑰的 OpenAI 或 Gemini。
主分析不換供應商;失敗時仍會寄出由程式產生、含行情與新聞的基本版。

### 步驟 3:建立 GitHub repo 並上傳全部檔案

**建議設為 Private**:`state/` 會保存每天的信件存檔與關注主題。

### 步驟 4:設定 GitHub Secrets / Variables

| Name | 必填 | 放哪 | 說明 |
|---|---|---|---|
| `GMAIL_USER` / `GMAIL_APP_PASSWORD` | ✅ | Secret | 寄信帳號與 App Password |
| `RECIPIENT` | 選填 | Secret | 收件人,逗號分隔多位;不設寄給自己 |
| `QUALITY_RECIPIENT` | 選填 | Secret 或 Variable | 品質告警信的收件人;不設寄給晨報收件人 |
| `DEEPSEEK_API_KEY` | ✅(預設 provider) | Secret | |
| `GEMINI_API_KEY` | 建議 | Secret | 事件抽取器的備援 |
| `ANTHROPIC_API_KEY` | 選填 | Secret | |
| `OPENAI_API_KEY` | 選填 | **Secret** | 用 `openai` provider 時必填;也是事件抽取器的備援 |
| `CONTACT_EMAIL` | 選填 | Secret | SEC EDGAR User-Agent;預設用 GMAIL_USER |
| `PORTFOLIO_1` / `PORTFOLIO_2` | 選填 | Secret | 持股(`2330:5,0050:10` 或 JSON);信中只顯示彙總 %,**明細絕不落地** |
| `PORTFOLIO_1_NAME` / `PORTFOLIO_2_NAME` | 選填 | Variable | 倉位顯示名 |
| `FRED_API_KEY` | 選填 | Secret | 美國總經數據的前值修正;不設就不顯示(行事曆裡的前值不需要金鑰) |

以下設定程式讀得到,但**排程沒有傳入**,只在自行執行程式時以環境變數生效:`EMAIL_OVERFLOW_MODE`、`NBA_FAVORITE_TEAMS`、`FINMIND_TOKEN`。
要在正式排程使用,需先在 `morning-report-b.yml` 的執行步驟加上對應的環境變數。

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
| `EXTRACTOR_PROVIDER` | 空 | 事件抽取器可獨立指定;空 = 跟隨主分析 |
| `LLM_TOTAL_TIMEOUT_SECONDS` | 空 | 空 = 由程式依 provider 與推理強度算(見 `llm_config.timeout_base`);設了會**壓過**自動放大 |
| `LLM_REQUEST_TIMEOUT_SECONDS` | 空 | 同上;另受「不得超過總預算 70%」上限 |
| `LLM_PRIMARY_PROMPT_PROFILE` | 空 | 分析路徑。空 = 依 provider 自動選(deepseek→`luna56_xhigh_v1` 結構化路徑、其餘→`deepseek_legacy_v1` 單一提示詞路徑)。**本專案正式信目前走單一提示詞路徑**,差別見 [系統架構](docs/ARCHITECTURE.md) 第 6 節 |
| `NEWSROOM` | `on` | 分工寫稿:總編定稿單 → 分段撰稿 → 逐句查核 → 潤稿,與單次寫法同時進行,驗收不過就寄單次寫法的版本。設 `off` 只跑單次寫法 |

上表的名稱與預設值由測試和 workflow 雙向比對,兩邊不一致時測試會失敗。

使用 OpenAI 時,`OPENAI_MODEL`(程式預設 `gpt-5.6-terra`)、`OPENAI_REASONING_EFFORT`、`OPENAI_EXTRACTOR_MODEL`、`OPENAI_EXTRACTOR_REASONING` 等細項
**沒有接到正式排程**,設成 Variable 不會生效,正式執行一律用程式預設值;`OPENAI_EXTRACTOR_MODEL` 未設定時沿用 `OPENAI_MODEL`。

推理強度會同時放大**輸出額度**(`llm_telemetry.CAP_MULTIPLIER`)與**時間預算**(`llm_config.EFFORT_TIME_MULTIPLIER`);只放大額度會導致逾時。

### 步驟 5:在 Actions 手動執行 Morning Report

這會真的寄出一封信並產生模型費用,只用來確認初次設定。

---

## 二、排程

| Workflow | 台北時間 | 功能 |
|---|---|---|
| `morning-report-b.yml` | 05:07、05:52、06:42 | 主晨報;後兩班是補漏,已寄過就直接結束 |
| `report-watchdog-b.yml` | 08:17 | 檢查今天的信是否寄出;沒寄出時自動補寄(Variable `WATCHDOG_AUTO_RESCUE` 可關閉) |
| `podcast-digest.yml` | 03:30、09:30、15:30、21:30 | Podcast 轉錄與摘要 |
| `ci.yml`、`delivery.yml` | 每次推送與 PR | 語法、風格、型別、完整測試與發佈門檻測試 |
| `monthly-ic-report.yml` | 每月 1 日 10:00 | 預測因子的離線檢討報告 |
| `deps-canary.yml`、`lock-refresh.yml` | 每週一、每月 1 日 | 套件相容性檢查與鎖定版本更新 |
| `gooaye-radar.yml` | 停用中 | 股癌新集的獨立分析信 |

GitHub 排程可能延遲或漏跑,因此另有 [Cloudflare 觸發程式](ops/cloudflare-morning-trigger/README.md) 於 06:05 啟動，07:25 前每 20 分鐘確認一次，確定沒寄出才再啟動。

---

## 三、程式架構

- [系統架構](docs/ARCHITECTURE.md):處理階段、事件與記憶、數值模型、內容核對、可靠性與狀態檔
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

| 標的 | 方法 |
|---|---|
| 2330 開盤 | 採用 ADR 衰減模型(500 日回測選定),再修正系統性偏差;另外三種估算供對照 |
| 加權指數開盤 | 美股組合 70% + 夜盤台指期 30%;與籌碼、油價或波動訊號衝突時縮小幅度 |
| 0050 開盤 | 由 2330 與加權指數的預測推算 |
| 00662 公允價 | QQQ、匯率與昨收溢價（昨收偏貴就少算一點；算不出溢價時退回近 60 日的歷史偏離） |
| 台股觀察名單 | 市值前百大、22 個特徵的 Ridge 迴歸,加上機率校準與預測區間;屬相對排名,不是買賣建議 |

公式、參數與驗證方式見 [系統架構](docs/ARCHITECTURE.md) 第 5 節。

---

## 五、預測市場(Polymarket)

使用免金鑰的公開介面,連續失敗會停止呼叫,並有總時間上限,不拖累晨報。
所有機率只供顯示,不進入計分;本專案不下單、不交易。

體育區塊中,「賭盤(90分鐘)」是含和局的單場市場,「冠軍機率」是整屆奪冠市場,兩者不可混稱。

---

## 六、Email 大小

正式排程固定使用 `EMAIL_OVERFLOW_MODE=full`:接受 Gmail 在約 102 KB 處摺疊,不刪內容。
自行執行時可改用 `keep`(只壓縮 Podcast)或 `trim`(依優先序縮減);被刪掉的 Podcast **不會**標成已顯示。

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
