<#
tools/codex_review.ps1 — 本 repo 唯一的外部 code-review 入口(Codex CLI, read-only)。
與 tools/codex_review.sh 功能等價。

用法:
  .\tools\codex_review.ps1 <mode> <base-ref> [task-context-file]
  .\tools\codex_review.ps1 resume [session-id]

mode:
  diff      低風險/局部(文案、註解、CSS、tests-only)      medium / 額外檔 3 / findings 3
  targeted  一般非 trivial 實作(預設)                      medium / 額外檔 12 / findings 5
  deep      auth、金流、DB migration、併發、資安、大重構     medium  / 額外檔 30 / findings 8
  resume    後續輪(僅限 confirmed P0/P1/material P2 修正後;沿用同一 session)

設計原則(勿改):
  * 絕不把完整 diff 放進 prompt 或 argv;Codex 在 repo 內自行跑 git。
  * --ignore-user-config 隔離 ~/.codex/config.toml(不載 plugins/apps/browser/notify/node_repl)。
  * --sandbox read-only:Codex 不得寫檔、commit、跑 tests/build/lint/probe。
  * 迭代到 APPROVE 為止,無輪數上限;每一輪必須 resume 同一 session。
  * 結果只讀「最後一則訊息」(-o),不掃整份輸出(prompt 回顯會誤判)。

環境變數(選用):
  CODEX_REVIEW_VERIFICATION  本機驗證結果摘要,填入 prompt。
  CODEX_REVIEW_HARDEN=0      關閉 web_search/apps 的額外 -c 硬化。
  CODEX_REVIEW_STRICT=0      關閉 --strict-config。
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Mode,
    [Parameter(Mandatory = $false)][string]$BaseRef,
    [Parameter(Mandatory = $false)][string]$TaskContextFile
)

# 刻意用 Continue 而非 Stop:PS 5.1 對 native exe 做 2>&1 會把每行 stderr 包成 NativeCommandError,
# 在 Stop 模式下被誤判為終止錯誤。本腳本改以 $LASTEXITCODE 與明確 Die() 控制流程。
$ErrorActionPreference = 'Continue'
$Model = 'gpt-6.3-astra'   # 使用者 2026-12-12 定案:任何 review(含續審、補審)一律 gpt-6.3-astra / medium
$Harden = if ($env:CODEX_REVIEW_HARDEN) { $env:CODEX_REVIEW_HARDEN } else { '1' }
$Strict = if ($env:CODEX_REVIEW_STRICT) { $env:CODEX_REVIEW_STRICT } else { '1' }

function Die([string]$Msg) { [Console]::Error.WriteLine("[codex-review] ERROR: $Msg"); exit 64 }

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
# Windows PowerShell 5.1 以 [Console]::OutputEncoding(本機 gb2312)解碼外部程式輸出,git 輸出的是
# UTF-8:路徑裡的「程式」會變成「绋嬪紡」,--cd / Push-Location / safe.directory 全部對不上。
# 2026-10-14 實測(python subprocess 起的 powershell -File):舊寫法 7ECB 5B2A、Test-Path=False。
$PrevOutputEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $RepoRoot = & git -C $ScriptDir rev-parse --show-toplevel 2>$null
} finally { [Console]::OutputEncoding = $PrevOutputEncoding }
if ($LASTEXITCODE -ne 0 -or -not $RepoRoot) { Die '必須在 git repository 內執行。' }
$RepoRoot = $RepoRoot.Trim()
$RepoName = Split-Path -Leaf $RepoRoot
$StateDir = Join-Path $RepoRoot '.codex-review'
if (-not (Test-Path $StateDir)) { New-Item -ItemType Directory -Path $StateDir | Out-Null }
$UsageTsv    = Join-Path $StateDir 'usage.tsv'
$SessionFile = Join-Path $StateDir 'last_session_id'
$PassFile    = Join-Path $StateDir 'last_pass'
$LastMsg     = Join-Path $StateDir 'last_message.txt'
$RawLog      = Join-Path $StateDir 'last_raw.log'

if (-not (Test-Path $UsageTsv)) {
    "timestamp`trepository`tmode`tmodel`teffort`tbase_ref`tsession_id`ttokens_used`tresult`tfindings`tpass" |
        Out-File -FilePath $UsageTsv -Encoding utf8
}

switch ($Mode) {
    'diff'     { $Effort = 'medium';   $ExtraFileLimit = 3;  $FindingLimit = 3 }
    'targeted' { $Effort = 'medium';   $ExtraFileLimit = 12; $FindingLimit = 5 }
    'deep'     { $Effort = 'medium';   $ExtraFileLimit = 30; $FindingLimit = 8 }
    'resume'   { $Effort = '';       $ExtraFileLimit = ''; $FindingLimit = '' }
    default    { Die "未知 mode '$Mode'(可用:diff | targeted | deep | resume)" }
}

# CLI 與強制閘門同一個選擇邏輯(gpt-6.3-astra 需要 Codex CLI 0.177.3 以上;不降級)
$PyBin = (Get-Command python3, python -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $PyBin) { Die '找不到 Python,無法決定要用哪一支 Codex CLI。' }
# CLI 路徑可能含非 ASCII(中文使用者名稱):Python 以 UTF-8 輸出,這裡也暫時以 UTF-8 解碼
$PrevOutputEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $CodexBin = (& $PyBin -X utf8 (Join-Path $RepoRoot 'tools\gpt_diff_review.py') which 2>$null | Select-Object -First 1)
} finally { [Console]::OutputEncoding = $PrevOutputEncoding }
if (-not $CodexBin) { Die '找不到可用的 Codex CLI(見 tools/gpt_diff_review.py which);不降級到其他模型。' }
$CodexBin = $CodexBin.Trim()

# Windows 唯讀沙箱以受限權杖執行審查者;repo 由 BUILTIN\Administrators 擁有時 git 回
# dubious ownership、讀不到 diff。只對本行程與子行程把這個 repo 標成 safe.directory
# (GIT_CONFIG_PARAMETERS 是命令列層級,git 承認);使用者的全域 gitconfig 不動。
$SafeEntry = "'safe.directory'='" + ($RepoRoot -replace "'", "'\''") + "'"
$env:GIT_CONFIG_PARAMETERS = if ($env:GIT_CONFIG_PARAMETERS) { "$($env:GIT_CONFIG_PARAMETERS) $SafeEntry" } else { $SafeEntry }

function Build-Flags([string]$EffortValue, [string]$Kind = 'exec') {
    # 不含內層引號的 -c key=value:codex 對 value 先試 TOML,失敗即當字面字串。
    # 明確不使用:--ask-for-approval(exec 無此旗標)、--skip-git-repo-check、--ephemeral、--dangerously-*。
    $f = @('--ignore-user-config', '--model', $Model,
           '-c', "model_reasoning_effort=$EffortValue", '-o', $LastMsg)
    # User-approved Windows implementation; access remains read-only below.
    # --ignore-user-config otherwise drops the machine's configured sandbox mode.
    $f += @('-c', 'windows.sandbox=unelevated')
    if ($Kind -eq 'resume') {
        # `codex exec resume` 不接受 --sandbox / --cd:sandbox 改用 config 鍵覆寫,
        # 工作目錄改由呼叫端 Push-Location 進 $RepoRoot 解決。
        $f += @('-c', 'sandbox_mode=read-only')
    }
    else {
        $f += @('--sandbox', 'read-only', '--cd', $RepoRoot)
    }
    if ($Strict -eq '1') { $f += '--strict-config' }
    if ($Harden -eq '1') { $f += @('-c', 'web_search=disabled', '-c', 'features.apps=false') }
    return $f
}

function Get-SessionId {
    if (-not (Test-Path $RawLog)) { return 'unavailable' }
    $m = Select-String -Path $RawLog -Pattern 'session id:\s*([0-9a-fA-F-]{36})' | Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value }
    return 'unavailable'
}
function Get-TokensUsed {
    # 取「最後一次」tokens used 之後的數字:codex 的 token footer 在輸出結尾;
    # 取第一次會被 transcript 引用的程式碼污染(與 .sh 版同步修正,2026-07-12 自查)。
    if (-not (Test-Path $RawLog)) { return 'unavailable' }
    $lines = Get-Content $RawLog
    $val = ''
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '(?i)tokens used') {
            for ($j = $i; $j -lt [Math]::Min($i + 3, $lines.Count); $j++) {
                $d = ($lines[$j] -replace '[^0-9]', '')
                if ($d) { $val = $d; break }
            }
        }
    }
    if ($val) { return $val }
    return 'unavailable'
}
function Get-Result {
    # 只認「最後一個非空白行」的精確裁決(prompt 契約:End with exactly APPROVE / REQUEST_CHANGES;
    # 容忍 **APPROVE** 這類 markdown 包裹)。舊版全文 -match:一句「I cannot APPROVE …」的散文
    # 就會被誤判成核准 → gate 誤 push(Codex review P1)。非精確裁決一律 UNKNOWN(exit 5,人工看)。
    if (-not (Test-Path $LastMsg)) { return 'UNKNOWN' }
    $lines = @(Get-Content $LastMsg | Where-Object { $_.Trim() -ne '' })
    if ($lines.Count -eq 0) { return 'UNKNOWN' }
    # 只去前後空白,再對三種明確形式錨定精確匹配:裸字 / 平衡 **粗體** / 平衡 `反引號`。
    # 不泛剝 * `(會把 "* APPROVE"/"APP**ROVE" 誤判;理由同 .sh,Codex re-review 兩輪 P1)。
    $line = $lines[-1].Trim()
    if ($line -cmatch '^(APPROVE|\*\*APPROVE\*\*|`APPROVE`)$') { return 'APPROVE' }
    if ($line -cmatch '^(REQUEST_CHANGES|\*\*REQUEST_CHANGES\*\*|`REQUEST_CHANGES`)$') { return 'REQUEST_CHANGES' }
    return 'UNKNOWN'
}
function Get-FindingCount {
    if (-not (Test-Path $LastMsg)) { return 'unavailable' }
    $t = Get-Content $LastMsg -Raw
    if ($t -match 'NO_ACTIONABLE_FINDINGS') { return 0 }
    $n = ([regex]::Matches($t, '(?im)^\s*[-*]?\s*severity:')).Count
    if ($n -gt 0) { return $n }
    return 'unavailable'
}
function Test-RateLimited {
    if (-not (Test-Path $RawLog)) { return $false }
    $t = Get-Content $RawLog -Raw
    return ($t -match '(?i)usage limit|rate limit|try again at')
}
function Write-Usage([string]$M, [string]$E, [string]$B, [int]$Pass) {
    $sid = Get-SessionId; $tok = Get-TokensUsed; $res = Get-Result; $fnd = Get-FindingCount
    $ts = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    "$ts`t$RepoName`t$M`t$Model`t$E`t$B`t$sid`t$tok`t$res`t$fnd`t$Pass" |
        Out-File -FilePath $UsageTsv -Append -Encoding utf8
    if ($sid -ne 'unavailable') { $sid | Out-File -FilePath $SessionFile -Encoding ascii -NoNewline }
    return $res
}

# ================= resume(後續輪) =================
if ($Mode -eq 'resume') {
    $RecordedSid = if (Test-Path $SessionFile) {
        (Get-Content $SessionFile -Raw).Trim().ToLowerInvariant()
    } else { '' }
    $Sid = if ($BaseRef) { $BaseRef.Trim().ToLowerInvariant() } else { '' }
    if (-not $Sid) {
        if (-not $RecordedSid) {
            Die "找不到第一輪 session id($SessionFile 不存在)。請先在同一 repo 完成第一輪,不要用 --last(可能 resume 到別的專案)。"
        }
        $Sid = $RecordedSid
    } elseif (-not $RecordedSid) {
        Die '本 repo 沒有第一輪 session 紀錄可比對;拒絕以未經驗證的 session id resume。'
    } elseif ($Sid -cne $RecordedSid) {
        Die "提供的 session id 與本 repo 第一輪紀錄不符。提供:$Sid;紀錄:$RecordedSid。resume 只能沿用同一 task 的 session。"
    }
    if ($Sid -notmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$') {
        Die "session id 格式不正確:'$Sid'(需為 UUID)。"
    }
    $PrevPass = if (Test-Path $PassFile) { (Get-Content $PassFile -Raw).Trim() } else { '0' }
    $ParsedPass = 0
    if (-not [int]::TryParse($PrevPass, [ref]$ParsedPass) -or $ParsedPass -lt 1) {
        Die "續審只能在完成第一輪之後執行(目前 pass=$PrevPass)。"
    }
    $ThisPass = $ParsedPass + 1
    if ($ThisPass -ge 6) {
        [Console]::Error.WriteLine("[codex-review] 提醒:這是第 $ThisPass 輪;若 finding 已被證據否定,應據理 REJECTED,不要只為綠燈迴圈。")
    }

    $last = (Get-Content $UsageTsv | Select-Object -Last 1) -split "`t"
    $ResumeEffort = 'medium'   # 2026-11-18:一律 medium,不沿用舊紀錄裡的 xhigh / high
    $ResumeBase   = if ($last.Count -ge 6 -and $last[5]) { $last[5] } else { 'unavailable' }

    $ResumePrompt = @"
Follow-up review pass #$ThisPass. Inspect only the corrections made for CONFIRMED
findings from the previous review. Verify that those defects are resolved and
that the corrections introduced no concrete regression. Do not repeat the
original full repository exploration. Remain strictly read-only: do not modify
files, run tests, builds, linters, package managers, application code, or ad hoc
probes, and do not use web search, browser, apps, connectors, or external MCP
tools. End with exactly APPROVE or REQUEST_CHANGES.
"@
    if ((Test-Path $LastMsg) -and
        ((Get-Content $LastMsg -Raw) -match '(?m)^REVIEW_NOT_COMPLETED\s*$')) {
        $ResumePrompt = @"
The previous attempt reported REVIEW_NOT_COMPLETED and did not inspect the code.
Resume the original requested review in this same session, using its original
task context, base, scope limits, and verification limitations. Inspect actual
Git state, staged/unstaged changes, branch diff, and relevant untracked files.
Also include the Windows review launcher correction. Do not approve only the
launcher or treat restored tool access as a completed implementation review.
Remain strictly read-only: do not modify files, run tests, builds, linters,
package managers, application code, or ad hoc probes. Do not use web search,
browser, apps, connectors, or external MCP tools. If access is still blocked,
report REVIEW_NOT_COMPLETED. End with exactly APPROVE or REQUEST_CHANGES.
"@
    }

    if ($TaskContextFile) {
        if (-not (Test-Path -LiteralPath $TaskContextFile -PathType Leaf)) { Die 'resume task-context file missing' }
        $ResumeContext = Get-Content -LiteralPath $TaskContextFile -Raw -Encoding UTF8
        if ($ResumeContext -match '(?m)^[ \t]*(diff --git[ \t]|@@|index [0-9a-f]+\.\.|(?:---|\+\+\+)[ \t]+\S)') {
            Die 'resume task-context must not contain a diff'
        }
        $ResumePrompt += "`nThe user authorized the additional scope below in this same task. " +
            "For that scope, also inspect current staged/unstaged and relevant untracked files; " +
            "the corrections-only restriction above does not exclude these changes. " +
            "All original read-only restrictions and scope limits still apply.`n" + $ResumeContext
    }
    $flags = Build-Flags $ResumeEffort 'resume'
    Write-Host "[codex-review] resume session=$Sid effort=$ResumeEffort (pass $ThisPass)"
    # 必須是「真正 0 位元組」:PS 5.1 的 `'' | Out-File -Encoding utf8` 會寫 BOM+CRLF(5 bytes),
    # 讓下方「啟動失敗(Length -eq 0)不計第二輪」的守門永遠不觸發(Codex review P1)。
    [System.IO.File]::WriteAllText($LastMsg, '')
    $args2 = @('exec', 'resume', $Sid) + $flags + @($ResumePrompt)
    # resume 無 --cd:改在 repo 目錄內執行,讓 Codex 在正確目錄跑 git。
    Push-Location $RepoRoot
    try { & $CodexBin @args2 2>&1 | Tee-Object -FilePath $RawLog } finally { Pop-Location }
    $codexRc = $LASTEXITCODE
    # codex 啟動失敗且完全沒產生 review → 不消耗額度、不計為第二輪。
    if ($codexRc -ne 0 -and -not (Test-Path $LastMsg -PathType Leaf) ) {
        Die "codex exec resume 啟動失敗(exit=$codexRc),未產生任何 review。"
    }
    if ($codexRc -ne 0 -and ((Get-Item $LastMsg).Length -eq 0)) {
        Die "codex exec resume 啟動失敗(exit=$codexRc),未產生任何 review;不計為第二輪(pass 仍為 1)。"
    }
    [string]$ThisPass | Out-File -FilePath $PassFile -Encoding ascii -NoNewline
    $result = Write-Usage 'resume' $ResumeEffort $ResumeBase $ThisPass
    Write-Host "`n[codex-review] result=$result (pass $ThisPass)"
    # 限流只在「沒有取得明確裁決」時才有意義:transcript 內文提到 rate limit 字樣
    # 不可推翻已完成的裁決(2026-07-12 .sh 版實際誤判過,兩版同步修正)。
    if ($result -eq 'APPROVE') { exit 0 }
    elseif ($result -eq 'REQUEST_CHANGES') { exit 2 }
    if (Test-RateLimited) { [Console]::Error.WriteLine('[codex-review] Codex 限流,結果不可信。'); exit 4 }
    exit 5
}

# ================= 第一輪 =================
if (-not $BaseRef) { Die "缺少 base-ref。例:.\tools\codex_review.ps1 $Mode origin/main [task-context-file]" }
& git -C $RepoRoot rev-parse --verify --quiet "$BaseRef^{commit}" | Out-Null
if ($LASTEXITCODE -ne 0) { Die "base-ref '$BaseRef' 不存在或無法解析為 commit。請提供有效的 base(如 origin/main)。" }

if ($TaskContextFile) {
    if (-not (Test-Path $TaskContextFile)) { Die "task-context 檔不存在:$TaskContextFile" }
    $ctx = Get-Content $TaskContextFile -Raw
    if ($ctx -match '(?m)^[ \t]*(diff --git[ \t]|@@|index [0-9a-f]+\.\.|(?:---|\+\+\+)[ \t]+\S)') {
        Die 'task-context 檔看起來含有 diff。task-context 只能放任務摘要/驗收標準/預期行為/non-goals/本機測試結果/已知限制。'
    }
} else { $ctx = '(no task context supplied)' }
if ($env:CODEX_REVIEW_VERIFICATION) {
    # verification 同樣進 prompt → 套用與 task-context 相同的 diff 攔截(理由同 .sh;Codex re-review P1)。
    if ($env:CODEX_REVIEW_VERIFICATION -match '(?m)^[ \t]*(diff --git[ \t]|@@|index [0-9a-f]+\.\.|(?:---|\+\+\+)[ \t]+\S)') {
        Die 'CODEX_REVIEW_VERIFICATION 看起來含有 diff。驗證摘要只放本機 lint/type/test/build 結果,不得貼 diff。'
    }
    $ver = $env:CODEX_REVIEW_VERIFICATION
} else { $ver = '(not supplied by caller)' }

$PromptTemplate = @'
You are an independent senior software engineer performing a read-only code
review of an implementation written by another coding model.

REVIEW MODE:
{{MODE}}

REVIEW BASE:
{{BASE}}

TASK CONTEXT:
{{TASK_CONTEXT}}

LOCAL VERIFICATION:
{{VERIFICATION_RESULTS}}

Operate strictly in read-only mode.

Do not modify, create, delete, rename, format, stage, commit, revert, or patch
any file.

Do not install dependencies.

Do not run tests, builds, linters, formatters, package managers, migrations,
application code, or ad hoc Python/Node probes.

Do not use web search, browser, computer use, apps, connectors, plugins, or
external MCP tools.

Start from the repository's actual Git state:

1. Inspect `git status --short`.
2. Inspect staged and unstaged changes.
3. When a valid base ref is supplied, calculate the merge base and inspect the
   branch diff against it.
4. Include relevant untracked source files explicitly.
5. Identify the exact runtime behavior changed by the implementation.

Start from the diff, but do not limit the review to changed lines when directly
related repository context is required.

Repository exploration must be driven by a concrete concern raised by the
diff.

Prioritize:

1. Direct callers and downstream consumers.
2. Referenced interfaces, schemas, shared types, and contracts.
3. Tests directly related to the changed behavior.
4. One analogous implementation when required.

Do not perform a whole-repository audit.

Unless a concrete P0 or P1 risk requires expansion:

- inspect no more than {{EXTRA_FILE_LIMIT}} additional files outside the diff
- report no more than {{FINDING_LIMIT}} findings
- do not inspect unrelated directories
- do not inspect generated files, vendored code, build output, caches, or
  dependency directories
- stop when no high-confidence actionable failure path remains

Report only concrete defects involving:

- incorrect behavior
- regression
- security or authorization
- data integrity
- compatibility
- concurrency or idempotency
- resource leaks
- material error-handling failures
- realistic performance pathologies

Do not report:

- style preferences
- naming preferences
- formatting
- optional refactors
- generic best practices
- speculative concerns
- pre-existing unrelated problems
- missing comments
- duplicated findings
- issues already prevented by existing validation or contracts

Every finding must include:

- severity: P0, P1, P2, or P3
- confidence: high, medium, or low
- exact file and smallest useful line range
- concrete trigger
- observable failure
- repository evidence
- why existing tests do not detect it
- minimal correction direction

If no qualifying defect is found, output:

NO_ACTIONABLE_FINDINGS

End with exactly one of:

APPROVE
REQUEST_CHANGES
'@

$prompt = $PromptTemplate.
    Replace('{{MODE}}', $Mode).
    Replace('{{BASE}}', $BaseRef).
    Replace('{{EXTRA_FILE_LIMIT}}', [string]$ExtraFileLimit).
    Replace('{{FINDING_LIMIT}}', [string]$FindingLimit).
    Replace('{{TASK_CONTEXT}}', $ctx).
    Replace('{{VERIFICATION_RESULTS}}', $ver)

$flags = Build-Flags $Effort 'exec'
Write-Host "[codex-review] mode=$Mode effort=$Effort base=$BaseRef model=$Model (pass 1, read-only, user-config ignored)"
# 真正 0 位元組初始化(理由同 resume 區塊:Out-File utf8 會寫 BOM+CRLF,啟動失敗守門失效)。
[System.IO.File]::WriteAllText($LastMsg, '')
$args1 = @('exec') + $flags + @($prompt)
& $CodexBin @args1 2>&1 | Tee-Object -FilePath $RawLog
$codexRc = $LASTEXITCODE
# codex 啟動失敗且完全沒產生 review → 不消耗額度、不記為一輪。
if ($codexRc -ne 0 -and (Get-Item $LastMsg).Length -eq 0) {
    Die "codex exec 啟動失敗(exit=$codexRc),未產生任何 review。請檢查 CLI 版本與旗標。"
}

'1' | Out-File -FilePath $PassFile -Encoding ascii -NoNewline
$result = Write-Usage $Mode $Effort $BaseRef 1
Write-Host "`n[codex-review] result=$result (pass 1)  usage -> $UsageTsv"
# 限流只在「沒有取得明確裁決」時才有意義(理由同 resume 區塊;.sh 版曾實際誤判)。
if ($result -eq 'APPROVE') { exit 0 }
elseif ($result -eq 'REQUEST_CHANGES') { exit 2 }
if (Test-RateLimited) { [Console]::Error.WriteLine('[codex-review] Codex 限流,結果不可信,勿據此 push。'); exit 4 }
[Console]::Error.WriteLine("[codex-review] 未取得明確 APPROVE/REQUEST_CHANGES;請人工檢視 $LastMsg"); exit 5
