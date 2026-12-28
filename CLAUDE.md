# 晨報系統(-morning-report-main)— 常駐工作規則

## 最新使用者定案：所有 review 與第二意見一律 Gemini 4 Neon／high（2026-12-23；2026-12-19 起原為 xhigh，因太花額度改 high）

本節優先於下方所有關於審查模型的敘述（下方 gpt-6.3-astra／gpt-6.2-astra／gpt-6.1-sol 一律讀成 Gemini 4 Neon／high）；每個 PR 審一次、read-only、逐條驗證 finding、`--resume` 到 APPROVE、一次 `--rebuttal`、quota-pending、CI 與資料保護等流程不變。
- diff review、PR review、續審、反駁續審、quota-pending 補審，以及諮詢第二意見，一律 Antigravity CLI（`agy`）的 `gemini-4-neon-high`，經 `tools/pr_review.py` → `tools/gemini_review.py`；第二意見用 `python tools/gemini_review.py ask <問題檔>`。不得 fallback 到其他模型或 effort，不再使用 `codex exec`／`tools/codex_review.sh`。
- commit status 改為 `gemini-review/gemini-4-neon-high`；推 main 的 hook 只認這個 context。`gemini-review/gemini-4-neon-xhigh` 與所有 `codex-review/gpt-*` context 的 APPROVE 只代表切換前已審（已合併者不再列待審），不再能放行 main；它們的 quota-pending 以新模型補審。
- `agy` 沒有唯讀沙箱，wrapper 自己 fail closed：唯讀代理 `ro-reviewer`（只有讀檔與執行指令，無網路搜尋／瀏覽器／子代理／MCP，定義檔逐字比對）、`tools/gemini_review_settings.json`（拒絕寫檔與 URL，只允許純 git 唯讀子指令）、跑完稽核每個工具步驟與 HEAD／工作樹不變，並從本機對話紀錄證明每次生成都是 `gemini-4-neon` + high 代碼；證明不了就不算一輪（exit 6）。
- 例外（使用者 2026-12-24）：Gemini 額度用完期間已上線的 #103、#105、#107–#111，改由 `gpt-6.3-astra`／medium 補審（`python tools/pr_review.py --pr N --worktree W --astra`，只接受 Gemini 額度不足的 PR），APPROVE 後不必再給 Gemini 審；補審產生的修正 PR 也用同一個審查者確認；其他 PR 與推 main 仍照上述規則。
- 例外（使用者 2026-12-28）：Gemini 額度 2027-01-02 恢復前，新 PR 也由 `gpt-6.3-astra`／medium 審（先照常跑 Gemini，記為 quota-pending 後加 `--astra`），APPROVE 才上線，之後不必再給 Gemini 審；額度恢復後新 PR 改回 Gemini。
- 只認 Antigravity CLI 1.6.1（winget `Google.AntigravityCLI`，2026-12-19 安裝並登入 Google AI Pro）；升級前須重新核對模型代碼，否則 fail closed。

## 舊定案：所有 review 與第二意見一律 gpt-6.3-astra／medium（2026-12-12，已由上方 2026-12-19 取代）

本節優先於下方所有關於審查模型的敘述（下方 2026-11-18 一節的 gpt-6.2-astra 一律讀成 gpt-6.3-astra）。
- PR review、續審、反駁續審、quota-pending 補審，以及諮詢第二意見（`codex exec`），一律 `gpt-6.3-astra`、reasoning effort `medium`，經 `tools/pr_review.py` → `tools/codex_review.sh`（read-only，以 session 紀錄驗證實際模型；不得 fallback）。
- commit status 改為 `codex-review/gpt-6.3-astra`；推 main 的 hook 只認這個 context。舊 `gpt-6.2-astra`／`gpt-6.1-sol` context 的 APPROVE 只代表切換前已審（已合併者不再列待審），不再能放行 main；它們的 quota-pending 以新模型補審。
- gpt-6.3-astra 需要 Codex CLI 0.177.3 以上（2026-12-12 實測：0.169.1 回「not supported when using Codex with a ChatGPT account」，npm 全域已升 0.177.3 可用）。仍只用套件內附的原生 `codex.exe`，不用 `codex.cmd` 批次檔。

## 使用者定案：所有 review 一律 gpt-6.2-astra／medium（2026-11-18；模型已由 2026-12-12 定案改為 gpt-6.3-astra）

本節優先於下方所有關於審查模型與 effort 的敘述。
- PR review、續審（`--resume`）、反駁續審與 quota-pending 補審，一律 `gpt-6.2-astra`、reasoning effort `medium`（取代 2026-10-14 的 `gpt-6.1-sol`／`xhigh`），經 `tools/pr_review.py` → `tools/codex_review.sh`（read-only，以 session 紀錄驗證實際模型，證明不了就不算一輪；不得 fallback 到其他模型或 effort）。
- commit status 改為 `codex-review/gpt-6.2-astra`；推 main 的 hook 只認這個 context，舊 `gpt-6.1-sol` 的 APPROVE 不再算數。
- gpt-6.2-astra 需要 Codex CLI 0.169.1 以上（2026-11-18 實測：桌面版內附 0.163.0-alpha 被拒、npm 全域 0.169.1 可用；`python tools/gpt_diff_review.py which` 顯示實際選用的 CLI）。npm 的 `codex.cmd` 是批次檔，會把多行 prompt 截成第一行（2026-11-18 實測，PR #58 前四輪因此作廢）；wrapper 一律改用同套件內附的原生 `codex.exe`，找不到就擋下，不得用批次檔。CLI 不支援時先問使用者，不得默默降級。
- 歷史 trailer 名稱（`GPT-6-1-Sol-Review` 等）沿用，只用來辨認切換前的 pending commit；它們改由新模型補審。

## 最新使用者定案：每個 PR review 一次（2026-10-15）

本節優先於下方及舊文件中所有「逐 commit review」「review trailer」「audit commit」規則；模型、CI、禁止付費測試與資料保護要求不變。
- 不再逐 commit review，也不用 pre-commit／commit-msg hook 審查（兩支 hook 已刪除）；commit 不需要 review trailer。
- 分支推上 `codex/*` 後執行 `python tools/pr_review.py`：開（或找到）指向 main 的 PR，以 `gpt-6.3-astra`／`medium`（2026-12-12 起）唯讀審查 `merge-base(main, head)..head` 整段 diff（`tools/codex_review.sh`，以 session 紀錄驗證實際模型，證明不了就不算一輪），結論與 findings 寫成 PR comment，並在 exact head SHA 設 `codex-review/gpt-6.1-sol` commit status。
- findings 逐條驗證（CONFIRMED／REJECTED／UNCERTAIN），只修 CONFIRMED；修正後 push，再跑 `python tools/pr_review.py --resume`（同一 session）直到 APPROVE。head 一變，舊 APPROVE 即作廢。
- 有 finding 經驗證為 REJECTED、程式不該改時：把證據寫成反駁檔（不可含 diff），執行 `python tools/pr_review.py --resume --rebuttal 反駁檔`，在同一 session 請審查者重新查證；同一 head 只能反駁一次，審查者不接受就維持 REQUEST_CHANGES（使用者定案 2026-10-15）。
- 推 main 時 pre-push hook（`_delivery.py`，policy `pr_review: true`）除候選 CI 外，還要求 exact head 有本人建立的 APPROVE status，且審查範圍涵蓋所有要進 main 的 commit。額度不足時 status 為 quota-pending：可照常發佈但不是通過；額度恢復後用 `python tools/pr_review.py --pending` 找出並補審，結果寫在同一 PR。
- 不再產生 audit commit；「空 audit commit 也走候選流程」已刪除。純文件變更仍走候選分支、CI 與 PR review。
- 切換前帶 `Claude-Opus-5-Review: pending`（或 `GPT-6-1-Sol-Review: pending`）的舊 commit 仍補審（Claude 佇列用 `claude-opus-5-5`／high），結果記在 PR comment 或 issue，不再寫 audit commit。

## 最新使用者定案：禁止付費測試，隔日正式晨報驗收（2026-09-07）

- 本節取代舊規則中晨報上線前必跑付費 dry-run／canary 的要求。
- 禁止為測試、預覽、修正驗證呼叫付費模型 API；不寄信的 DRY_RUN 也會收費，不得執行。不得用手動觸發正式晨報代替測試。
- 保留離線 fixture／渲染回歸、lint、型別、完整遠端 CI、exact-SHA 候選驗證與正常 main 發佈流程；不是略過 CI。
- 實際新聞內容與手機閱讀效果等隔天正式排程寄出的晨報再驗收；此前標記「已上線、內容待隔日驗收」，不得宣稱已實機驗證。有問題修正後仍走相同流程，不另付費重跑。
- 每週 DeepSeek 線上契約 canary 同樣停用。正式晨報、Podcast 正式資料整理及品質告警不變；原有 Codex／Claude 程式審查與額度恢復補審不變。
- 舊任務或排程要求付費驗證時，以本節為準。恢復付費測試需使用者重新明確同意。

## 最新使用者定案：遠端 CI 候選驗證與正式發佈（2026-09-06）
本節取代下方／舊任務／舊排程中「每次候選 push 前完整本機 CI」及「直接推 main 再修」的規則；不變更醫療內容核可、獨立 Codex/Claude review 或資料保護要求。
- 四個專案採本機快速檢查與相關回歸測試 → codex/* 候選分支 → 完整遠端 CI → 已驗證同一 SHA 才正常快轉進 main；候選 push 不要求先有完整本機 CI。
- 使用 _delivery.py 與 _delivery_policy.json；正式 push 的 pre-push hook 必須驗證 exact SHA 的候選 push workflows/jobs/steps 成功，並確認最新 main 是候選祖先。新的修改、生成、整合或 rebase 使旧證據失效。
- 網站還須 same-repository PR、exact-SHA Vercel Preview 與瀏覽器檢查；Vercel 正式建置前另驗證候選 CI，未驗證版本不可上線。部署成功不等於 CI 通過。
- HsiaoEye 視覺基準只能由 Ubuntu 產生並人工確認，不自動接受差異；保留 CMS 新修改，衝突停止，不 force-push。CMS 存檔不等於正式發佈完成。
- 晨報候選 CI 不得寄信、寫回正式 state 或觸發正式排程；變更產報/LLM/外部資料關鍵路徑時另做不寄信 dry-run。既有正式寄信排程不得因候選驗證中斷。
- CI 失敗持續診斷並修正可確認缺陷，修正後重跑完整遠端驗證；取消、逾時、缺失、讀不到及應跑卻跳過皆不通過。禁止 skip-ci、降門檻或繞 hook 製造全綠。
- 審查方式見上方 2026-10-15 定案（每個 PR 一次，gpt-6.3-astra／medium／read-only）；quota pending 只延後模型審查，不豁免正式發佈的遠端 CI。
- main 發佈後還要驗證 exact-SHA 正式 CI／部署及適用 smoke checks，才可宣告交付；純文件變更也走候選流程。
- 詳細入口、範圍與限制見 REMOTE_CI_DELIVERY.md。不得把本機快速檢查說成完整 CI，也不得把候選 CI 綠燈當作正式部署成功。

## 使用者最新定案：push 前本機 CI 全綠，push 後驗證 GitHub CI（2026-09-05）

- 所有專案、所有改動都適用，包括程式、文件、設定、測試、生成物及修正；任何分支的 push 都不得自行豁免。
- 任何分支 push 前，核對實際待推內容的完整適用本機 CI 等效檢查，全部必須成功；push 後追蹤該完整 SHA 的 GitHub CI，全綠才可宣告交付完成。失敗、取消、逾時、等待、應跑卻跳過、無結果或讀不到，都不是通過。
- 保留可核對的 SHA、CI 執行連結／ID 與各項結果。本機測試、lint、build、preflight 通過，以及模型 review APPROVE，都不能冒充遠端 CI 成功。
- 修正、重新生成、合併、rebase 或新增 commit 後，舊版本的 CI 結果不得直接沿用；必須驗證新的實際待推版本。
- 模型審查額度不足時，PR review 記為 quota-pending、額度恢復後補審（2026-10-15 定案）；這只延後模型審查，絕不豁免 CI 全綠。
- 使用者已明確選擇「任何分支 push 前先通過本機 CI 等效檢查，push 後再驗證 GitHub CI」；不要再要求第一次 push 前先有遠端 CI。任何分支都無本機檢查豁免；缺 CI 或本機必要檢查無法執行時仍須回報並取得決定，不能視為全綠。
- 不得透過 `--no-verify`、skip-ci 標記、關閉／刪除檢查、降低門檻、改 branch protection 或宣稱非必要檢查等方式製造全綠。
- 本定案優先於本檔及舊任務／排程中「本機驗證後可直接 push」「額度不足可先 push」等較寬鬆敘述；既有醫療內容核可、模型、effort 與 review 要求仍須同時滿足。


> 本檔每個 session 自動載入。地圖:`OPTIMIZATION_PLAN.md`(路線圖+進度);
> 重構施工圖:`A5_MODULARIZATION_MAP.md`;檢核工具:`tools/refactor_audit.py`。
> 這三份多為 untracked(reset --hard 不會刪)。**以文件為地圖、以程式碼為準**——
> 文件描述可能過期,動手前先讀碼確認仍成立。回覆一律繁體中文。

## 0. 這是正式營運系統
每天 06:00–07:00 GitHub Actions 產出晨報 email(另有獨立股癌雷達信,schedule 停用中)。
**晨報不可斷**:所有抓取/解析 try + graceful degrade;寧可少一塊資料,不可整封信失敗。

## 1. 開工儀式(每次固定)
1. 先 `git status --short`,再 `git fetch`。若已有任何本機 diff,必須保留(審查在推上 codex/* 後
   以 PR 為單位進行);**不得**用 `git reset --hard`、checkout 或 clean 把尚未審查的 diff 消掉。
   只有使用者明確指定要放棄的精確變更才可另行處理。
2. `python -m pytest -q` 確認基準全綠(2026-07-04 基準:**476 passed**;之後以
   OPTIMIZATION_PLAN.md 頂部進度區記載的最新數為準——**只能增、不能減**)。
3. 讀 OPTIMIZATION_PLAN.md 頂部進度區,確認要做的事沒被做過、沒被否決過。

## 2. 驗收流水線(每個 PR)
使用者 2026-09-05 最新定案：**任何分支 push 前，本機 CI 等效檢查必須全綠；
push 後繼續驗證該 SHA 的 GitHub CI 全綠，才可宣告交付完成。** 詳見 AGENTS.md
「所有改動的 CI 推送門檻」。這包含文件／測試，模型審查 quota pending
不豁免 CI；不得加入 skip-CI 或放寬測試以製造綠燈。

ruff → `python -m py_compile <改過的檔>` → `python -m pytest`(全套)→
動渲染則離線預覽 → push `codex/*` → 候選 CI → **`python tools/pr_review.py`(每個 PR 一次)**。
一主題一 commit;繁中 commit message;結尾 `Co-Authored-By: Claude <當前模型名> <noreply@anthropic.com>`。

### GPT PR review(使用者 2026-10-15 定案;模型 2026-12-12 改 gpt-6.3-astra / medium)

**每個 PR 審一次,包括 docs-only、tests-only 與 cosmetic。** commit 時不審、不加 trailer;
推上 `codex/*` 後執行 `python tools/pr_review.py`(第一輪;沒有 PR 會自動開),reviewer 固定
`gpt-6.3-astra`、effort `medium`(Codex CLI read-only,經 `tools/codex_review.sh`);**不得 fallback**
到其他模型或較低 effort。wrapper 以 Codex session rollout 的 `turn_context` 證明實際模型、repo
與本次呼叫,證明不了、未登入或沒有明確裁決一律不算一輪(PR status 記 error)。

**額度不足**:PR status 記 `quota-pending base=<SHA>`,照常可發佈但不是通過;額度恢復後
`python tools/pr_review.py --pending` 列出未 APPROVE 的 PR;在目前 main 的 checkout 執行
`git worktree add --detach <路徑> <PR head>`,再 `python tools/pr_review.py --pr <號碼> --worktree <路徑>` 補審
(工具與模型用目前版本;**不可**直接 checkout 舊 head 再跑,那會退回舊工具、用舊模型審 —— 外審 PR #79),結果寫在同一 PR。不得改寫已 push 的歷史,不產生 audit commit。

**審查意見不照單全收**:逐條對目前程式碼驗證 CONFIRMED / REJECTED / UNCERTAIN,只修 CONFIRMED;
修正 push 後以 `python tools/pr_review.py --resume` 續審同一 session,直到 APPROVE。REJECTED 的 finding
不改程式,改用 `--resume --rebuttal 反駁檔` 附證據請審查者重新查證(同一 head 一次)。切換前已帶
pending trailer 的歷史 commit 仍補審(Claude 佇列用 `claude-opus-5-5` / `high`,
`tools/claude_diff_review.py pending` / `commit --commit`),結果記在 PR comment 或 issue。

Git 只保留 `.githooks/pre-push`(`_delivery.py`:codex/* 跑離線 delivery 測試;推 main 驗證
候選 CI 與 PR review status);不得使用 `--no-verify`、改掉 `core.hooksPath` 或以任何方式繞過。
安裝/修復:`powershell -NoProfile -ExecutionPolicy Bypass -File tools/install_claude_review_hooks.ps1`。

## External Codex review policy

每個 PR 一次(2026-10-15):推上 `codex/*` 並跑完本機驗證之後:

1. 使用 `python tools/pr_review.py`(內部呼叫本 repo 專用 wrapper `tools/codex_review.sh`);不得直接呼叫
   `codex exec`,也不得透過 Codex MCP(user-scope `codex` MCP 已於 2026-07-10 移除)。
2. 一般實作用 `targeted` + gpt-6.3-astra medium(2026-11-18 起所有模式一律 medium;2026-12-12 起模型 gpt-6.3-astra)。
3. 只有 authentication、authorization、payments、破壞性 DB 變更、concurrency、產線事故、
   資料完整性風險、大型跨模組 refactor 才用 `deep`(範圍較大;同樣 gpt-6.3-astra medium)。
4. 不得把完整 diff 貼進 Codex prompt(Codex 自行在 repo 內跑 git)。
5. Codex 必須 read-only,且關閉 web search 與 apps。
6. 獨立驗證每一項 Codex finding(CONFIRMED / REJECTED / UNCERTAIN)。
7. 只修 CONFIRMED 的 finding。
8. **迭代到 APPROVE 為止,無輪數上限**(使用者定案 2026-07-13,取代舊「最多兩輪」;
   與 `tools/codex_review.sh` 檔頭一致 —— 全案審查 2026-09-03 DC-1 發現這裡還停在舊政策,
   照字面執行會在 REQUEST_CHANGES 未收斂時提前 push)。
9. 每一輪都 `--resume` 同一個 session,不得重建;每次 resume 都必須跟在真正 CONFIRMED 的修正之後,
   REJECTED 的 finding 附證據說明,不為它再跑一輪。
10. 每個 PR 都審(含 documentation-only、tests-only、cosmetic);不再逐 commit 審。

**推 main 前 PR 必須 APPROVE**(額度不足的 quota-pending 例外,事後補審)。 歷史上 Codex 擋下多個真 bug
(state 檔漏登錄、stale FX 誤入計分、`float('nan')` 不拋例外、podcast 集數餓死、2026 世足第 3 名
仍可晉級)——不要跳過。**模型 gpt-6.3-astra 需 Codex CLI 0.177.3 以上**(2026-12-12:0.169.1 被拒、npm 全域 0.177.3 可用;`python tools/gpt_diff_review.py which` 顯示實際選用的 CLI);若不可用,**先問使用者**,
勿默默降級。

## 3. 禁改清單(違反即失敗)
- **計分/權重/預測係數**(ranking_score、smart_money、radar_score、us_beta 0.31、模型特徵、
  Top5 熔斷):須「回測證據(IC |t|>2、方向正確、bt_top5 複驗)+ 使用者同意」兩者兼備。顯示/門檻不在此限。
- 信件**區塊不裁**;**Top5 不前移**(使用者已婉拒,不要再提)。
- gooaye-radar.yml schedule 維持停用(使用者 2026-06-22 停)。
- **隱私**:PORTFOLIO 持股代號/股數不得進 HTML、LLM prompt、state、log。
- render 函式**不做網路呼叫**;新增 GET 一律走 `_http_get`(morning_report 內)或該模組自己的
  mini-retry helper(podcast_digest/fz_score 已各有一份,理由見其 docstring),勿寫裸 `requests.get`。
- 禁一次性大爆改;被測試 monkeypatch 的名稱不可無聲搬家(先跑 `python tools/refactor_audit.py nomove`)。

## 4. 結構鐵律
- **import 方向**:gooaye_radar → import morning_report(用 mr._http_get);morning_report →
  函式內 lazy import fz_score(反向會循環);podcast_digest 獨立(勿 import mr,拖入 15k 行+pandas)。
- **搬函式標準手法**:新模組 + morning_report 同名 re-export(`from X import (...)`),tests 零修改仍綠、
  函式本體逐字不改;完整程序照 A5_MODULARIZATION_MAP.md §A 一步不跳。
- 新模組**不得** import morning_report(循環);依賴 mr 符號的函式=不可搬(誠實少搬,不硬搬)。

## 5. 常見地雷(每條都真踩過)
1. 新增 state 檔必須加進 `_git_commit_and_push_state` 的**明確檔名清單**(已踩兩次:N4、V2-N1)。
2. `_http_get` 內部呼叫 `requests.get`(tests patch `mr.requests.get` 仍攔得到);status 判斷用
   `getattr(r, "status_code", 200)` 相容 fake——改它前先讀 tests。
3. TWSE OpenAPI 可能回非 list 的 JSON → 一律 `isinstance` 防禦再迭代。
4. yfinance 在本機被 geo-block(Actions 上正常)→ 本機跑不動 ≠ bug;也因此**本機無法完整跑 pipeline**。
5. Gmail ~102KB 剪信:量的是**解碼後 HTML 大小**,勿再乘 1.37;低優先區塊放信末,被剪先剪它們。
6. 金融股判定:看產業代碼 `"17"` 或產業/描述關鍵字,不能只看中文標籤。
7. LLM 事件抽取重試:只有「解析出非空但全不合格」才重試一次;**合法空結果不重試**(有測試釘死)。
8. 股癌 podcast 週三/六下午發;radar/podcast 收錄少通常是新鮮度/排程,不是 bug,先查 digest 時間戳。

## 6. 升級與求援(能力極限的誠實處理)
- **可自己做**:機械性重構(照施工圖+audit 工具)、修 bug、加測試、文件。
- **要第二意見**:設計取捨、分析結論 → 併行問 Codex GPT-5.5(MCP 或 CLI),整合兩者觀點。
- **必須先問使用者**:改 main() 控制流、任何輸出行為變化、計分相關、刪任何東西、新資料源、
  以及所有規格沒寫到的模糊題/品味題。**不確定就問,查不到就標註,不要編造。**
- **本機 harness 極限**:需要「跑一次完整 pipeline 才能驗證」的改動(如 main() 拆分),
  只能靠 CI dry-run artifact 對比;做不到就明說並擱置,不要硬上。
- 本檔與計劃文件目前 untracked;**未經使用者同意不要 commit 它們**。
