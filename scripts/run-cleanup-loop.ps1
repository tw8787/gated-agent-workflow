# Cleanup loop script - runs the milestone cleanup, one step at a time.
# Location: scripts/run-cleanup-loop.ps1 in the repo root, committed.
# The cleanup-milestone skill launches it in the background (never in the
# foreground: a foreground Bash call in Claude Code is killed after at most
# 10 minutes). The user runs scripts/keep-awake.ps1 in their own terminal.
#
# Stateless by design. Every time round, the next step is derived from disk:
# current/cleanup/plan.md, the four findings files (code.md, docs.md,
# tests.md, sync.md), and git. Nothing is carried in memory between steps, so
# a first launch, a relaunch after a crash, and a relaunch after a user gate
# are all the same case: work out the next step and run it. A step that was
# cut off is simply the next step again; its run finds the partial work
# (uncommitted files, findings statuses) and finishes or redoes it.
#
# How it works, in order:
#   1. Check .state.md (Current node is Implementation Done), the cleanup
#      branch, current/cleanup/plan.md, tools/godot/Godot_console.exe, the
#      claude CLI, and artifacts/ (created if missing).
#   2. Take current/loop.lock (one loop at a time, shared with the agentic
#      loop). A lock held by a live loop is a stop. A lock left by a dead loop
#      is cleared: the state lives on disk, so nothing is lost. A step run left
#      alive by a dead loop is waited for, then the loop carries on.
#   3. Derive the next step:
#        <pass> file missing, or Status: Auditing with a batch unaudited -> audit
#        docs pass, every batch audited, cross-document not audited      -> crossdoc
#        Status: Auditing, everything audited                            -> wrap
#        Status: Draft                                                   -> GATE (exit 2)
#        Status: Approved, a batch unfixed                               -> fix
#        docs pass, every batch fixed, cross-document not fixed          -> crossdocfix
#        sync pass, every batch fixed, docs sync check not added         -> synccheck
#        Status: Approved, everything fixed                              -> close (done here;
#          stops on any open or blocked finding, its status read from the
#          last "Status:" in the finding, which may span several lines)
#        Status: Closed                                                  -> next pass
#        all four Closed                                                 -> REVIEW (exit 0)
#   4. Run one fresh headless Claude Code process for the step. Audit, crossdoc
#      and wrap runs use Opus (judgment); fix, crossdocfix, and synccheck runs
#      use Sonnet.
#      The run prints exactly one marker:
#        CLEANUP_STEP_DONE <step-id>   - the step is done and written to disk
#        NEEDS_INTERVENTION            - a real failure; the run wrote
#                                        current/cleanup/handoff-note.md
#   5. After the run:
#        - Usage limit: wait until the limit resets (read from the run's
#          output, otherwise 30 minutes), then run the same step again.
#        - No marker, no note (cut off): run the same step again, at most 2
#          times in a row, then stop with a handoff note.
#        - NEEDS_INTERVENTION: stop (exit 1). The user gives a fix direction.
#        - CLEANUP_STEP_DONE: verify the tree is clean, an audit made no
#          commit, and the next step differs from this one (progress). After a
#          fix step, push the cleanup branch (a backup; a failed push is a
#          warning, not a stop). Then go to 3.
#
# Exit codes: 0 = every pass closed (Review is next), 2 = a pass audit waits
# for the user's approval, 1 = user intervention needed. The last line printed
# is always "LOOP_RESULT: <review | approval <pass> | intervention>".

param(
    [string]$RepoRoot = (Get-Location).Path,
    # Prints the step the loop would run next, then exits. Takes no lock,
    # runs nothing, changes nothing.
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$StateFile = Join-Path $RepoRoot ".state.md"
$CleanupDir = Join-Path $RepoRoot "current\cleanup"
$PlanFile = Join-Path $CleanupDir "plan.md"
$HandoffFile = Join-Path $CleanupDir "handoff-note.md"
$SkillFile = Join-Path $RepoRoot ".claude\skills\cleanup-milestone\SKILL.md"
$GodotExe = Join-Path $RepoRoot "tools\godot\Godot_console.exe"
$ArtifactsDir = Join-Path $RepoRoot "artifacts"
$LockFile = Join-Path $RepoRoot "current\loop.lock"

$Passes = @("code", "docs", "tests", "sync")
$MaxNoReportRetries = 2
$MaxUsageLimitWaits = 8
$DefaultUsageWaitMinutes = 30
$MaxUsageWaitHours = 6

# Encoding: see run-agentic-loop.ps1. Every file is UTF-8 without a BOM.
# This script itself is ASCII only, because Windows PowerShell 5.1 reads a
# .ps1 without a BOM as Windows-1252.
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $Utf8NoBom } catch { }
$OutputEncoding = $Utf8NoBom
$env:PYTHONUTF8 = "1"

function Write-Utf8File {
    param([string]$Path, [string]$Text)
    [System.IO.File]::WriteAllText($Path, $Text, $Utf8NoBom)
}

function Read-Utf8File {
    param([string]$Path)
    if (-not (Test-Path $Path)) { return "" }
    return [System.IO.File]::ReadAllText($Path, $Utf8NoBom)
}

function Stop-Loop {
    # Ends the loop. Code 1 = intervention, 2 = approval gate, 0 = review.
    param([int]$Code, [string]$Message, [string]$Result)
    Write-Host $Message
    Write-Host "LOOP_RESULT: $Result"
    exit $Code
}

function Stop-Intervention {
    param([string]$Message)
    Stop-Loop -Code 1 -Message $Message -Result "intervention"
}

# --- Lock and orphaned runs ---

$StepRunMarker = "Cleanup step run:"
$CardRunMarker = "follow its Per-card process for one card"

function Get-LockProcessId {
    $lockText = Read-Utf8File -Path $LockFile
    if ($lockText -match '(?m)^pid=(\d+)') { return [int]$Matches[1] }
    return 0
}

function Test-LoopProcessAlive {
    param([int]$ProcessId)
    if ($ProcessId -le 0) { return $false }
    $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    return ($null -ne $process -and $process.ProcessName -in @("powershell", "pwsh"))
}

function Get-OrphanedRuns {
    # Step runs (or card runs) still alive. Killing a loop does not kill its
    # claude -p child, which keeps working and committing on its own.
    @(Get-CimInstance -ClassName Win32_Process -ErrorAction SilentlyContinue |
        Where-Object {
            $null -ne $_.CommandLine -and
            ($_.CommandLine.Contains($StepRunMarker) -or $_.CommandLine.Contains($CardRunMarker))
        })
}

function Enter-LoopLock {
    # A live loop is a stop. A dead loop's lock is cleared: every step is
    # derived from disk, so the dead loop left nothing that needs the lock.
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        try {
            $stream = [System.IO.File]::Open($LockFile, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
            $writer = New-Object System.IO.StreamWriter($stream)
            $writer.Write("pid=$PID`nstarted=$(Get-Date -Format s)`nloop=cleanup`n")
            $writer.Close()
            break
        } catch {
            if (-not (Test-Path $LockFile)) { throw }
            $lockPid = 0
            for ($wait = 0; $wait -lt 20 -and $lockPid -eq 0; $wait++) {
                $lockPid = Get-LockProcessId
                if ($lockPid -eq 0) { Start-Sleep -Milliseconds 100 }
            }
            if (Test-LoopProcessAlive -ProcessId $lockPid) {
                Stop-Intervention "Loop not started: another loop is running (PID $lockPid, current/loop.lock). Only one loop runs at a time."
            }
            Write-Host "Clearing a stale lock (PID $lockPid is not running). The state is on disk; the loop resumes from it."
            Remove-Item -Path $LockFile -Force
        }
    }
    if ((Get-LockProcessId) -ne $PID) {
        Stop-Intervention "Loop not started: could not take current/loop.lock."
    }
    # No loop holds the lock but this one, so any run still alive was left by
    # a dead loop. Wait for it to finish, then derive the step from disk.
    $waited = 0
    while (@(Get-OrphanedRuns).Count -gt 0) {
        if ($waited -eq 0) {
            $ids = (@(Get-OrphanedRuns) | ForEach-Object { $_.ProcessId }) -join ", "
            Write-Host "A run left by a dead loop is still working (PID $ids). Waiting for it to finish."
        }
        Start-Sleep -Seconds 30
        $waited++
        if ($waited -gt 240) {
            Exit-LoopLock
            Stop-Intervention "Loop stopped: a run left by a dead loop has been working for over 2 hours. Check it, end it, then relaunch."
        }
    }
}

function Exit-LoopLock {
    if ((Test-Path $LockFile) -and (Get-LockProcessId) -eq $PID) {
        Remove-Item -Path $LockFile
    }
}

# --- Reading the state from disk ---

function Get-BatchCount {
    # Counts the numbered lines under "## Batches" in plan.md.
    $text = Read-Utf8File -Path $PlanFile
    if ($text -notmatch '(?ms)^## Batches\s*$(.*?)(?=^## |\z)') { return 0 }
    return ([regex]::Matches($Matches[1], '(?m)^\d+\. ')).Count
}

function Get-PassFile {
    param([string]$Pass)
    return (Join-Path $CleanupDir "$Pass.md")
}

function Get-PassStatus {
    param([string]$Pass)
    $text = Read-Utf8File -Path (Get-PassFile $Pass)
    if ($text -eq "") { return "Missing" }
    if ($text -match '(?m)^Status:\s*(\w+)') { return $Matches[1] }
    return "Unknown"
}

function Get-BatchRows {
    # Parses "- [x] 3 audited ... [ ] fixed" lines (any text between and after).
    param([string]$Pass)
    $text = Read-Utf8File -Path (Get-PassFile $Pass)
    $rows = @()
    foreach ($m in [regex]::Matches($text, '(?m)^- \[([ xX])\] (\d+) audited[^\[\r\n]*\[([ xX])\] fixed')) {
        $rows += [pscustomobject]@{
            Number = [int]$m.Groups[2].Value
            Audited = ($m.Groups[1].Value -ne " ")
            Fixed = ($m.Groups[3].Value -ne " ")
        }
    }
    return $rows
}

function Test-Ticked {
    # True when the file has "- [x] <label>". A missing line counts as not done.
    param([string]$Pass, [string]$Label)
    $text = Read-Utf8File -Path (Get-PassFile $Pass)
    return ($text -match ("(?m)^- \[[xX]\] " + [regex]::Escape($Label)))
}

function Get-NextStep {
    # Returns an object: Kind (audit, crossdoc, wrap, fix, crossdocfix, synccheck, close,
    # gate, review, broken), Pass, Batch, Id, Detail.
    $batchCount = Get-BatchCount
    if ($batchCount -le 0) {
        return [pscustomobject]@{ Kind = "broken"; Pass = ""; Batch = 0; Id = "broken"; Detail = "plan.md lists no batches under ## Batches." }
    }
    foreach ($pass in $Passes) {
        $status = Get-PassStatus $pass
        $step = [pscustomobject]@{ Kind = ""; Pass = $pass; Batch = 0; Id = ""; Detail = "" }
        if ($status -eq "Closed") { continue }
        if ($status -eq "Missing") {
            $step.Kind = "audit"; $step.Batch = 1
        } elseif ($status -eq "Auditing") {
            $rows = @(Get-BatchRows $pass)
            $unaudited = @(1..$batchCount | Where-Object {
                $n = $_
                -not (@($rows | Where-Object { $_.Number -eq $n -and $_.Audited }).Count -gt 0)
            })
            if ($unaudited.Count -gt 0) {
                $step.Kind = "audit"; $step.Batch = $unaudited[0]
            } elseif ($pass -eq "docs" -and -not (Test-Ticked $pass "cross-document audited")) {
                $step.Kind = "crossdoc"
            } else {
                $step.Kind = "wrap"
            }
        } elseif ($status -eq "Draft") {
            $step.Kind = "gate"
        } elseif ($status -eq "Approved") {
            $rows = @(Get-BatchRows $pass)
            $unfixed = @(1..$batchCount | Where-Object {
                $n = $_
                -not (@($rows | Where-Object { $_.Number -eq $n -and $_.Fixed }).Count -gt 0)
            })
            if ($unfixed.Count -gt 0) {
                $step.Kind = "fix"; $step.Batch = $unfixed[0]
            } elseif ($pass -eq "docs" -and -not (Test-Ticked $pass "cross-document fixed")) {
                $step.Kind = "crossdocfix"
            } elseif ($pass -eq "sync" -and -not (Test-Ticked $pass "docs sync check added")) {
                $step.Kind = "synccheck"
            } else {
                $step.Kind = "close"
            }
        } else {
            $step.Kind = "broken"
            $step.Detail = "current/cleanup/$pass.md has Status '$status'. It must be Auditing, Draft, Approved, or Closed."
        }
        $step.Id = "$pass-$($step.Kind)"
        if ($step.Batch -gt 0) { $step.Id = "$($step.Id)-$($step.Batch)" }
        return $step
    }
    return [pscustomobject]@{ Kind = "review"; Pass = ""; Batch = 0; Id = "review"; Detail = "" }
}

function Get-GitStatusShort {
    return ((& git status --porcelain) -join "`n").Trim()
}

function Close-Pass {
    # Done here, not by a run: every finding must be done, struck, obsolete,
    # or needs decision. A blocked or open finding is a stop.
    param([string]$Pass)
    $file = Get-PassFile $Pass
    $text = Read-Utf8File -Path $file
    # A finding runs from its "- X12 " line to the next top-level bullet or
    # heading, so a finding with indented sub-bullets is read whole. Its status
    # is the last "Status:" in it.
    $findings = @([regex]::Matches($text, '(?ms)^- [CDTS]\d+ .*?(?=^- |^#|\z)') | ForEach-Object {
        $block = $_.Value
        $statuses = @([regex]::Matches($block, 'Status:[ \t]*(\S+)'))
        [pscustomobject]@{
            First = ($block -split '\r?\n')[0]
            Status = $(if ($statuses.Count -gt 0) { $statuses[-1].Groups[1].Value } else { "" })
        }
    })
    $blocked = @($findings | Where-Object { $_.Status -eq "blocked" } | ForEach-Object { $_.First })
    $open = @($findings | Where-Object { $_.Status -eq "open" -or $_.Status -eq "" } | ForEach-Object { $_.First })
    if ($blocked.Count -gt 0) {
        Stop-Intervention "Loop stopped: the $Pass pass has a blocked finding. Next: read current/cleanup/$Pass.md and current/cleanup/handoff-note.md, give a fix direction, then invoke /cleanup-milestone."
    }
    if ($open.Count -gt 0) {
        $first = $open[0]
        Stop-Intervention "Loop stopped: every $Pass batch is marked fixed, but a finding is still open: $first. Next: invoke /cleanup-milestone to look at it."
    }
    $updated = ([regex]'(?m)^Status:[ \t]*Approved[ \t]*(?=\r?$)').Replace($text, 'Status: Closed', 1)
    Write-Utf8File -Path $file -Text $updated
    Write-Host "The $Pass pass is closed."
}

# --- Usage limit ---

function Test-UsageLimitOutput {
    param([string]$Output)
    return ($Output -match "(?i)hit your .{0,40}limit|usage limit|limit reached|rate limit")
}

function Get-UsageWaitSeconds {
    # Reads "resets 5:50pm" / "resets 5pm" from the output. Waits until then
    # plus 2 minutes. Falls back to 30 minutes; never more than 6 hours.
    param([string]$Output)
    $fallback = $DefaultUsageWaitMinutes * 60
    if ($Output -notmatch '(?i)resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)') { return $fallback }
    $hour = [int]$Matches[1] % 12
    if ($Matches[3].ToLower() -eq "pm") { $hour += 12 }
    $minute = 0
    if ($Matches[2]) { $minute = [int]$Matches[2] }
    $now = Get-Date
    $reset = Get-Date -Hour $hour -Minute $minute -Second 0
    if ($reset -le $now) { $reset = $reset.AddDays(1) }
    $seconds = [int]($reset - $now).TotalSeconds + 120
    if ($seconds -gt $MaxUsageWaitHours * 3600) { return $fallback }
    return $seconds
}

# --- Handoff note ---

function Write-MinimalHandoffNote {
    param([pscustomobject]$Step, [int]$ExitCode, [string]$Output, [string]$Reason)
    $tail = ($Output -split "`n" | Select-Object -Last 40) -join "`n"
    $tree = Get-GitStatusShort
    if ($tree -eq "") { $tree = "none" }
    $note = "# Handoff note - $($Step.Id)`n`n" +
        "Step: $($Step.Id)`n" +
        "Status: Blocked - $Reason`n`n" +
        "## What failed, and why`n`n" +
        "$Reason (exit code $ExitCode). This is what the loop script observed, not what the run reported.`n`n" +
        "## Files changed (uncommitted)`n`n" +
        "```````n$tree`n```````n`n" +
        "## Needed from the user`n`n" +
        "A fix direction for this step, or 'retry as is'.`n`n" +
        "## Run output (last 40 lines)`n`n" +
        "```````n$tail`n```````n"
    Write-Utf8File -Path $HandoffFile -Text $note
}

function Get-HandoffForStep {
    param([string]$StepId)
    $note = Read-Utf8File -Path $HandoffFile
    if ($note -ne "" -and $note -match [regex]::Escape($StepId)) { return $note }
    return ""
}

# --- The step run ---

function Get-StepModel {
    param([pscustomobject]$Step)
    if ($Step.Kind -in @("audit", "crossdoc", "wrap")) { return "opus" }
    return "sonnet"
}

function Get-StepInstruction {
    param([pscustomobject]$Step)
    $file = "current/cleanup/$($Step.Pass).md"
    switch ($Step.Kind) {
        "audit" {
            if (-not (Test-Path (Get-PassFile $Step.Pass))) {
                return "Audit batch $($Step.Batch) of the $($Step.Pass) pass. $file does not exist yet: create it from the findings-file template with Status: Auditing and one '- [ ] k audited - [ ] fixed' line per batch in plan.md, then audit. Follow 'Audit a batch' and the $($Step.Pass) pass's audit rules. Tick the batch audited only after its findings are written."
            }
            return "Audit batch $($Step.Batch) of the $($Step.Pass) pass, in $file. Follow 'Audit a batch' and the $($Step.Pass) pass's audit rules. Tick the batch audited only after its findings are written."
        }
        "crossdoc" { return "Run the docs pass's cross-document audit, in $file, under ## Cross-document. Then tick the line '- [x] cross-document audited' in the Batches list (add the line if it is missing)." }
        "wrap" { return "Wrap the $($Step.Pass) pass's audit, in $file. Follow 'Wrap the audit': merge duplicates, move non-cleanup to Out of scope, write the Summary, set Status: Draft. Do not ask for approval: the session that launched the loop presents it." }
        "fix" { return "Fix batch $($Step.Batch) of the $($Step.Pass) pass, in $file. Follow 'Fix a batch' and the $($Step.Pass) pass's fix rules. Tick the batch fixed, with the test count, only after its last commit." }
        "crossdocfix" { return "Run the docs pass's cross-document fix, in $file. Follow 'Then, after the last batch is fixed, one cross-document fix' in the Docs pass section: apply every approved finding under ## Cross-document, across every file it names, then rebuild the System Map's Relationships. Then run the full suite and tick the line '- [x] cross-document fixed' in the Batches list (add the line if it is missing). Do not set Status: Closed: the loop does that." }
        "synccheck" { return "Add tests/test_docs_sync.gd, following 'Close the pass - the permanent check' in the Sync pass section, and commit it. Then tick the line '- [x] docs sync check added' in $file (add the line if it is missing). Do not set Status: Closed: the loop does that." }
    }
    return ""
}

function Invoke-StepRun {
    param([pscustomobject]$Step, [string]$RetryNotice)
    $handoff = Get-HandoffForStep -StepId $Step.Id
    $handoffSection = ""
    if ($handoff -ne "") {
        $handoffSection = "`nHandoff note for this step (an earlier run stopped on it - read it first, follow any fix direction from the user, do not redo what it says was tried):`n$handoff`n"
    }
    $instruction = Get-StepInstruction -Step $Step
    $prompt = @"
$StepRunMarker read .claude/skills/cleanup-milestone/SKILL.md and do exactly one step, as described in its section 'A step run'.

Step: $($Step.Id)
$instruction
$RetryNotice$handoffSection
When the step is done and written to disk, print exactly one marker on its own line: CLEANUP_STEP_DONE $($Step.Id)
If it cannot be done, write current/cleanup/handoff-note.md from the skill's handoff template and print exactly one marker on its own line: NEEDS_INTERVENTION
"@
    $model = Get-StepModel -Step $Step
    Write-Host "$(Get-Date -Format s) Starting $($Step.Id) on $model."
    # The prompt goes in on stdin, not as an argument: Windows PowerShell 5.1
    # does not escape a double quote inside a native argument, so a quote in
    # the prompt would cut it short. Stdin is passed as is, in UTF-8
    # ($OutputEncoding above), by every PowerShell version.
    $runLines = & {
        $ErrorActionPreference = "Continue"
        $prompt | claude -p --model $model --permission-mode acceptEdits --allowedTools "Read,Write,Edit,Glob,Grep,Bash,Skill" --output-format text 2>&1 |
            ForEach-Object { "$_" }
    }
    return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = ($runLines -join "`n") }
}

# --- Preconditions ---

if (-not (Test-Path $StateFile)) { Stop-Intervention ".state.md is missing. Stop." }
if (-not (Test-Path $PlanFile)) { Stop-Intervention "current/cleanup/plan.md is missing. Setup has not run: invoke /cleanup-milestone." }
if (-not (Test-Path $SkillFile)) { Stop-Intervention ".claude/skills/cleanup-milestone/SKILL.md is missing. Stop." }
if (-not (Test-Path $GodotExe)) { Stop-Intervention "tools/godot/Godot_console.exe is missing. Stop." }
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) { Stop-Intervention "The claude CLI is not on PATH. Stop." }

$stateText = Read-Utf8File -Path $StateFile
if ($stateText -notmatch '(?m)^Current node:\s*Implementation Done\s*$') {
    Stop-Intervention ".state.md does not say Current node: Implementation Done. The cleanup runs only there."
}
$milestoneFile = ""
if ($stateText -match '(?m)^Milestone:\s*(.+?)\s*$') { $milestoneFile = $Matches[1].Trim() }
if ($milestoneFile -eq "" -or -not (Test-Path (Join-Path $RepoRoot "docs\milestones\$milestoneFile"))) {
    Stop-Intervention "The milestone file named in .state.md is missing. Stop."
}
$cleanupBranch = ($milestoneFile -replace "\.md$", "") + "-cleanup"
$actualBranch = (git branch --show-current).Trim()
if ($actualBranch -ne $cleanupBranch) {
    Stop-Intervention "Not on the cleanup branch. Expected $cleanupBranch, on $actualBranch. Stop."
}
if ($DryRun) {
    $step = Get-NextStep
    Write-Host "Next step: $($step.Id) (model: $(Get-StepModel -Step $step)) $($step.Detail)"
    exit 0
}
if (-not (Test-Path $ArtifactsDir)) { New-Item -ItemType Directory -Path $ArtifactsDir | Out-Null }

# --- Main loop ---

Enter-LoopLock
try {
    $lastStepId = ""
    $noReportRetries = 0
    $usageWaits = 0
    while ($true) {
        $step = Get-NextStep
        if ($step.Id -ne $lastStepId) {
            $noReportRetries = 0
            $usageWaits = 0
        }
        $lastStepId = $step.Id

        # if, not switch: inside a PowerShell switch, continue applies to the
        # switch, not to this while loop.
        if ($step.Kind -eq "broken") { Stop-Intervention "Loop stopped: $($step.Detail)" }
        if ($step.Kind -eq "review") {
            Stop-Loop -Code 0 -Message "Every pass is closed. Next: the Review, in a fresh session." -Result "review"
        }
        if ($step.Kind -eq "gate") {
            Stop-Loop -Code 2 -Message "The $($step.Pass) pass audit is ready (Status: Draft). Next: the user's approval." -Result "approval $($step.Pass)"
        }
        if ($step.Kind -eq "close") {
            Close-Pass -Pass $step.Pass
            continue
        }

        # A run always starts, whatever the tree holds. Uncommitted files are
        # partial work from an interrupted run of this same step (the step
        # that was running is still the next step, because a run ticks its
        # batch only after its last commit). The run finishes or redoes them.
        $tree = Get-GitStatusShort
        $retryNotice = ""
        if ($tree -ne "") {
            $retryNotice = "`nThe working tree has uncommitted changes, most likely partial work from an interrupted run of this step. Read git status and git diff first. Re-verify every finding of the batch against the code and git log, then finish or redo the work. If the changes do not belong to this step, stop with NEEDS_INTERVENTION and name them.`n$tree`n"
        }
        $headBefore = (git rev-parse HEAD).Trim()
        $run = Invoke-StepRun -Step $step -RetryNotice $retryNotice
        $output = $run.Output

        if ($output -match ('(?m)^CLEANUP_STEP_DONE\s+' + [regex]::Escape($step.Id) + '\s*$')) {
            $treeAfter = Get-GitStatusShort
            if ($treeAfter -ne "") {
                Write-MinimalHandoffNote -Step $step -ExitCode $run.ExitCode -Output $output -Reason "the run reported done but left uncommitted changes"
                Stop-Intervention "Loop stopped: $($step.Id) reported done with uncommitted changes. See current/cleanup/handoff-note.md."
            }
            $headAfter = (git rev-parse HEAD).Trim()
            if ($step.Kind -in @("audit", "crossdoc", "wrap") -and $headAfter -ne $headBefore) {
                Write-MinimalHandoffNote -Step $step -ExitCode $run.ExitCode -Output $output -Reason "an audit step made a commit; audits are read-only"
                Stop-Intervention "Loop stopped: $($step.Id) committed during a read-only step. See current/cleanup/handoff-note.md."
            }
            $nextStep = Get-NextStep
            if ($nextStep.Id -eq $step.Id) {
                Write-MinimalHandoffNote -Step $step -ExitCode $run.ExitCode -Output $output -Reason "the run reported done but the findings file does not show the step done"
                Stop-Intervention "Loop stopped: $($step.Id) reported done, but the findings file still shows it as the next step. See current/cleanup/handoff-note.md."
            }
            if ((Get-HandoffForStep -StepId $step.Id) -ne "") { Remove-Item -Path $HandoffFile }
            if ($step.Kind -in @("fix", "crossdocfix", "synccheck") -and $headAfter -ne $headBefore) {
                & { $ErrorActionPreference = "Continue"; git push origin $cleanupBranch 2>&1 | ForEach-Object { "$_" } } | Out-Null
                if ($LASTEXITCODE -ne 0) {
                    Write-Host "Warning: pushing $cleanupBranch failed. The commits are safe locally; the next fix step pushes again."
                }
            }
            Write-Host "$(Get-Date -Format s) $($step.Id) done."
            continue
        }

        if ($output -match '(?m)^NEEDS_INTERVENTION\s*$') {
            if ((Get-HandoffForStep -StepId $step.Id) -eq "") {
                Write-MinimalHandoffNote -Step $step -ExitCode $run.ExitCode -Output $output -Reason "the run asked for intervention without writing a handoff note"
            }
            Stop-Intervention "Loop stopped: $($step.Id) needs the user. The reason is in current/cleanup/handoff-note.md."
        }

        if (Test-UsageLimitOutput -Output $output) {
            $usageWaits++
            if ($usageWaits -gt $MaxUsageLimitWaits) {
                Write-MinimalHandoffNote -Step $step -ExitCode $run.ExitCode -Output $output -Reason "the usage limit stopped this step $MaxUsageLimitWaits times in a row"
                Stop-Intervention "Loop stopped: the usage limit stopped $($step.Id) $MaxUsageLimitWaits times in a row."
            }
            $seconds = Get-UsageWaitSeconds -Output $output
            $resume = (Get-Date).AddSeconds($seconds).ToString("HH:mm")
            Write-Host "$(Get-Date -Format s) Usage limit during $($step.Id). Waiting until about $resume, then running it again."
            Start-Sleep -Seconds $seconds
            continue
        }

        $noReportRetries++
        if ($noReportRetries -gt $MaxNoReportRetries) {
            Write-MinimalHandoffNote -Step $step -ExitCode $run.ExitCode -Output $output -Reason "the run ended with no marker $($MaxNoReportRetries + 1) times in a row"
            Stop-Intervention "Loop stopped: $($step.Id) ended without reporting $($MaxNoReportRetries + 1) times in a row. See current/cleanup/handoff-note.md."
        }
        Write-Host "$(Get-Date -Format s) $($step.Id) ended with no marker (exit code $($run.ExitCode)). Running it again ($noReportRetries of $MaxNoReportRetries)."
        Start-Sleep -Seconds 60
    }
} finally {
    Exit-LoopLock
}
