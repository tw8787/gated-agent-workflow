#Requires -Version 5.1
<#
.SYNOPSIS
    The Agentic loop: builds the kanban's cards one at a time, unattended.

.DESCRIPTION
    Launched in the background by the implement-cards skill (never in the
    foreground: a foreground Bash call in Claude Code is killed after at most
    10 minutes), or by scripts/run-chain.ps1. The session is notified when it
    exits and reads the outcome from the kanban.

    For each card, in Build order, the loop:

      1. picks the next unblocked card (Status To do, every Depends on Done)
         and sets it In progress;
      2. runs it through scripts/run-claude.ps1, a fresh Sonnet process that
         follows the implement-cards skill's Per-card process. The run writes
         the code, the tests, the Documentation, and a commit plan
         (current/commit-plan.json), and prints one marker: CARD_DONE <id>,
         CARD_ALREADY_DONE <id>, or NEEDS_INTERVENTION. It never commits and
         never writes a Status line;
      3. treats CARD_DONE as a claim and checks the card itself: still on the
         scope branch; no protected path changed; no protected test changed;
         lint and format clean; the full suite green with tests counted; the
         commit plan well formed and covering the diff exactly;
      4. makes the commits from the plan, marks the card Done, updates the
         Kanban list in .state.md, and moves to the next card.

    CARD_ALREADY_DONE is a run's report that a resumed or feedback card has
    nothing left to commit: an earlier card or round already did its work.
    The loop checks that claim too (a resume or feedback pass, still on the
    scope branch, a clean working tree, no commit plan, the full suite
    green) and closes the card Done with no commit, instead of stopping for
    the user.

    Any failed check, a NEEDS_INTERVENTION, a run that reached the turn cap,
    or a run that stayed interrupted after the runner's retries marks the card
    Blocked, makes sure current/handoff-note.md states the reason, notifies
    the user, and exits 1. All cards Done exits 0.

    The loop holds current/loop.lock for its whole run. It recovers from a
    shutdown, an update restart, or a closed session on its own: a lock left
    by a loop that is provably dead (no process with its ID, and no Claude
    process it started) is cleared and logged; a card left In progress goes
    back to To do, with its partial work kept in the working tree and named
    in the handoff note.

    The loop never writes Current node or Last completed in .state.md. When
    every card is Done, the chain moves the state; when the loop was launched
    on its own, the implement-cards skill does, through update-state.

.PARAMETER RepoRoot
    The repository root. Defaults to the current directory.

.PARAMETER FixCards
    Builds the fix cards a critic loop added, while the state is at User
    Review or Verify Documentation (the chain passes it). Without it, the
    loop runs only at Implement Cards.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = (Get-Location).Path,
    [switch]$FixCards
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

$StateFile = Join-Path $RepoRoot ".state.md"
$KanbanFile = Join-Path $RepoRoot "current\kanban.md"
$PrdFile = Join-Path $RepoRoot "current\prd.md"
$HandoffFile = Join-Path $RepoRoot "current\handoff-note.md"
$CommitPlanFile = Join-Path $RepoRoot "current\commit-plan.json"
$SkillFile = Join-Path $RepoRoot ".claude\skills\implement-cards\SKILL.md"
$GodotExe = Join-Path $RepoRoot "tools\godot\Godot_console.exe"
$ArtifactsDir = Join-Path $RepoRoot "artifacts"
$JunitFile = Join-Path $ArtifactsDir "gut-junit.xml"
$LockFile = Join-Path $RepoRoot "current\loop.lock"
$Runner = Join-Path $PSScriptRoot "run-claude.ps1"

# The markers a card run prints when it reports.
$CardMarkerPattern = '(?m)^(CARD_DONE\s+card-\S+|CARD_ALREADY_DONE\s+card-\S+|NEEDS_INTERVENTION)\s*$'
# Paths no card may change. The protection hook blocks them during the run;
# this second check, on the diff, catches anything the hook's text match missed.
$ProtectedPathPattern = '^(\.local-docs/|\.state\.md$|scripts/|\.claude/|CLAUDE\.md$)'
# Commit subjects follow the commit skill: <type>(<system>): <summary>.
$CommitSubjectPattern = '^(feat|fix|test|docs|refactor|chore)\([a-z0-9-]+\): \S.*$'
# The full suite is fast at a fixed frame rate; ten minutes means it hung.
$SuiteTimeoutSeconds = 600

$utf8 = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $utf8 } catch { Write-Verbose "No console to set the output encoding on (a background job)." }
$OutputEncoding = $utf8
$env:PYTHONUTF8 = "1"

Enable-KeepAwake


# --- Small helpers ---

function Invoke-Git {
    <#
    .SYNOPSIS
        Runs git with the given arguments and returns its output lines; throws on failure.
    #>
    param([Parameter(Mandatory)][string[]]$Arguments)
    $lines = & {
        $ErrorActionPreference = "Continue"
        & git -C $RepoRoot @Arguments 2>&1 | ForEach-Object { "$_" }
    }
    if ($LASTEXITCODE -ne 0) {
        throw "git $($Arguments -join ' ') failed: $($lines -join ' ')"
    }
    return @($lines)
}

function Get-ShortCardId {
    # "card-19" from "card-19-gold-widening-recentres-group", for short progress lines.
    param([Parameter(Mandatory)][string]$CardId)
    if ($CardId -match '^(card-[0-9]+)') { return $Matches[1] }
    return $CardId
}

function Stop-Loop {
    <#
    .SYNOPSIS
        Ends the loop: updates the status, notifies the user, and exits.
    #>
    param([Parameter(Mandatory)][string]$Message, [int]$Code = 1)
    Write-LoopLine $Message
    $needsUser = if ($Code -eq 0) { "User Review: playtest and review the scope." } else { $Message }
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ state = $(if ($Code -eq 0) { "finished" } else { "stopped" }); needs_user = $needsUser; step = "" }
    $title = if ($Code -eq 0) { "My Game: all cards done" } else { "My Game: the loop needs attention" }
    Show-LoopNotification -Title $title -Message $Message
    exit $Code
}


# --- The lock ---

function Get-LockProcessId {
    # Reads the process ID from current/loop.lock ("pid=<n>" line), or 0.
    $lockText = Read-Utf8File -Path $LockFile
    if ($lockText -match '(?m)^pid=(\d+)') { return [int]$Matches[1] }
    return 0
}

function Test-LoopProcessAlive {
    # True when the process is running and is a PowerShell process, so a
    # reused process ID from an unrelated program does not count.
    param([int]$ProcessId)
    if ($ProcessId -le 0) { return $false }
    $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    return ($null -ne $process -and $process.ProcessName -in @("powershell", "pwsh"))
}

function Get-ChildProcesses {
    # Processes still running whose parent was the given process: the Claude
    # runs a dead loop started. Killing a loop does not kill its children.
    param([int]$ParentId)
    return @(Get-CimInstance -ClassName Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.ParentProcessId -eq $ParentId })
}

function Enter-LoopLock {
    <#
    .SYNOPSIS
        Takes current/loop.lock: one loop at a time, never beside an orphaned run.

    .DESCRIPTION
        Creates the lock atomically (CreateNew fails if it exists), so two
        loops started together cannot both get it. A lock held by a live loop
        is a stop. A lock left by a dead loop is cleared, and the clearing
        logged, only when the loop is provably dead: no process with its ID,
        and no process it started still running. Anything less is reported
        to the user and never cleared.
    #>
    for ($attempt = 0; $attempt -lt 2; $attempt++) {
        try {
            $stream = [System.IO.File]::Open($LockFile, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
            $writer = New-Object System.IO.StreamWriter($stream)
            $writer.Write("pid=$PID`nstarted=$(Get-Date -Format s)`n")
            $writer.Close()
            return
        } catch {
            if (-not (Test-Path $LockFile)) { throw }
        }
        # A loop that just created the lock may not have written its PID yet.
        $lockPid = 0
        for ($wait = 0; $wait -lt 20 -and $lockPid -eq 0; $wait++) {
            $lockPid = Get-LockProcessId
            if ($lockPid -eq 0) { Start-Sleep -Milliseconds 100 }
        }
        if ($lockPid -eq 0) {
            Stop-Loop "Loop not started: current/loop.lock exists but names no process. Check that no loop is running, then delete current/loop.lock and start again."
        }
        if (Test-LoopProcessAlive -ProcessId $lockPid) {
            Stop-Loop "Loop not started: another loop is running (PID $lockPid). Only one loop runs at a time."
        }
        $children = @(Get-ChildProcesses -ParentId $lockPid)
        if ($children.Count -gt 0) {
            $childIds = ($children | ForEach-Object { $_.ProcessId }) -join ", "
            Stop-Loop "Loop not started: a run started by a dead loop is still running (PID $childIds). Wait for it to finish, check the kanban, then start again."
        }
        Remove-Item -Path $LockFile
        Add-RunLogEntry -RepoRoot $RepoRoot -Label "stale-lock" -Kind card -Model "none" -Outcome "ClearedLockOfDeadLoop$lockPid"
        Write-LoopLine "Cleared the lock of a loop that is no longer running (PID $lockPid)."
    }
    Stop-Loop "Loop not started: could not take current/loop.lock."
}

function Exit-LoopLock {
    # Removes current/loop.lock only if this process owns it.
    if ((Test-Path $LockFile) -and (Get-LockProcessId) -eq $PID) {
        Remove-Item -Path $LockFile
    }
}


# --- The kanban ---

function Get-AcceptanceText {
    # Reads a card's Acceptance in either form create-kanban writes: on the
    # same line, or as indented sub-bullets. Criteria come back one per line,
    # so markers such as (no-change) reach the card run intact.
    param([string]$Body)
    $collected = @()
    $inAcceptance = $false
    foreach ($line in ($Body -split "\r?\n")) {
        if ($line -match '^- Acceptance:\s*(.*)$') {
            $inAcceptance = $true
            $sameLine = $Matches[1].Trim()
            if ($sameLine -ne "") { $collected += $sameLine }
            continue
        }
        if ($inAcceptance) {
            if ($line -match '^\s+\S') { $collected += $line.Trim(); continue }
            break
        }
    }
    return ($collected -join "`n")
}

function Get-FeedbackText {
    # Reads a card's "- Feedback (n): <item>" lines, one per line, as written.
    param([string]$Body)
    $collected = @()
    foreach ($line in ($Body -split "\r?\n")) {
        if ($line -match '^- Feedback\b') { $collected += $line.Trim() }
    }
    return ($collected -join "`n")
}

function Get-KanbanCards {
    # Parses current/kanban.md into one object per card, in file (Build) order.
    $text = Read-Utf8File -Path $KanbanFile
    $cards = @()
    $found = [regex]::Matches($text, '(?ms)^### (card-\d+-[a-z0-9-]+): (.+?)$\r?\n(.*?)(?=^### |\z)')
    foreach ($m in $found) {
        $body = $m.Groups[3].Value
        $card = [pscustomobject]@{
            Id = $m.Groups[1].Value; Goal = $m.Groups[2].Value.Trim()
            Acceptance = (Get-AcceptanceText -Body $body); Feedback = (Get-FeedbackText -Body $body)
            PrdSection = ""; Tests = ""; Docs = ""; Status = ""; DependsOn = @(); CodeFiles = ""
        }
        if ($body -match '(?m)^- PRD section: (.+)$') { $card.PrdSection = $Matches[1].Trim() }
        if ($body -match '(?m)^- Tests: (.+)$') { $card.Tests = $Matches[1].Trim() }
        if ($body -match '(?m)^- Documentation to update: (.+)$') { $card.Docs = $Matches[1].Trim() }
        if ($body -match '(?m)^- Status: (.+)$') { $card.Status = $Matches[1].Trim() }
        if ($body -match '(?m)^- Depends on: (.+)$') {
            $deps = $Matches[1].Trim()
            if ($deps -ne "none") {
                $card.DependsOn = @($deps -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
            }
        }
        if ($body -match '(?m)^- Code files: (.+)$') { $card.CodeFiles = $Matches[1].Trim() }
        $cards += $card
    }
    return $cards
}

function Get-CardStatus {
    param([pscustomobject]$Card)
    switch -Wildcard ($Card.Status) {
        "Done" { return "Done" }
        "To do" { return "To do" }
        "In progress" { return "In progress" }
        "Blocked*" { return "Blocked" }
    }
    return "Unknown"
}

function Set-CardStatus {
    # Sets one card's Status line in current/kanban.md. No other line changes.
    param([string]$CardId, [string]$NewStatus)
    $text = Read-Utf8File -Path $KanbanFile
    $newline = if ($text -match "`r`n") { "`r`n" } else { "`n" }
    $lines = $text -split '\r?\n'
    $headerIndex = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^### $CardId`:") { $headerIndex = $i; break }
    }
    if ($headerIndex -lt 0) { Stop-Loop "Kanban has no card $CardId. Stop." }
    for ($i = $headerIndex + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^### ") { break }
        if ($lines[$i] -match "^- Status: ") {
            $lines[$i] = "- Status: $NewStatus"
            Write-Utf8File -Path $KanbanFile -Text ($lines -join $newline)
            return
        }
    }
    Stop-Loop "Kanban card $CardId has no Status line. Stop."
}

function Update-StateKanbanList {
    # Sets one card to Done in the Kanban list of .state.md. Only that card's
    # line changes; Current node and Last completed are update-state's.
    param([string]$CardId)
    $text = Read-Utf8File -Path $StateFile
    $escapedId = [regex]::Escape($CardId)
    $pattern = "(?m)(^\s*-\s*$escapedId)(?::[ \t]*|[ \t]+|(?=\r?$))[^;\r\n]*"
    $hasLine = $text -match "(?m)^\s*-\s*$escapedId(?::|[ \t]|\r?$)"
    $updated = [regex]::Replace($text, $pattern, '${1}: Done')
    if ($hasLine -and $updated -eq $text) { return }
    if (-not $hasLine) {
        $updated = [regex]::Replace($text, "(?m)^(Kanban:.*)$", "`$1`n  - ${CardId}: Done", 1)
    }
    if ($updated -eq $text) {
        Write-LoopLine "Warning: could not update the Kanban list in .state.md for $CardId. The kanban is the source of truth for card status."
        return
    }
    Write-Utf8File -Path $StateFile -Text $updated
}

function Test-DependenciesDone {
    param([pscustomobject]$Card, [object[]]$Cards)
    foreach ($depId in $Card.DependsOn) {
        $dep = $Cards | Where-Object { $_.Id -eq $depId } | Select-Object -First 1
        if ($null -eq $dep -or (Get-CardStatus $dep) -ne "Done") { return $false }
    }
    return $true
}


# --- Handoff notes ---

function Write-LoopHandoffNote {
    <#
    .SYNOPSIS
        Writes the handoff note for a card the run could not report on itself.

    .DESCRIPTION
        Every stop states its reason. When the run crashed, reached the turn
        cap, stayed interrupted, or failed the loop's own check, the loop
        writes the note from what it saw. A note the run wrote is kept, and
        the loop's reason is appended to it.
    #>
    param(
        [Parameter(Mandatory)][pscustomobject]$Card,
        [Parameter(Mandatory)][string]$Reason,
        [Parameter(Mandatory)][string]$Detail,
        [string]$Output = ""
    )
    $tail = ($Output -split "`n" | Select-Object -Last 40) -join "`n"
    $tree = (Invoke-Git -Arguments @("status", "--short")) -join "`n"
    if ($tree -eq "") { $tree = "None." }
    $section = "## Stopped by the loop: $Reason`n`n$Detail`n`n" +
        "### Uncommitted changes in the working tree`n`n```````n$tree`n```````n`n" +
        "### Run output (last 40 lines)`n`n```````n$tail`n```````n"
    $existing = Read-Utf8File -Path $HandoffFile
    if ($existing -match [regex]::Escape($Card.Id)) {
        Write-Utf8File -Path $HandoffFile -Text "$existing`n$section"
        return
    }
    $note = "# Handoff note - $($Card.Id)`n`n" +
        "Card: $($Card.Id) - $($Card.Goal)`n" +
        "Status: Blocked (failure-blocked) - $Reason`n" +
        "PRD section: $($Card.PrdSection)`n`n" +
        "## Needed from the user`n`n" +
        "A fix direction for this card, or 'retry as is'.`n`n" + $section
    Write-Utf8File -Path $HandoffFile -Text $note
}

function Stop-Card {
    # Blocks the card with its reason in the handoff note, then ends the loop.
    param(
        [Parameter(Mandatory)][pscustomobject]$Card,
        [Parameter(Mandatory)][string]$Reason,
        [Parameter(Mandatory)][string]$Detail,
        [string]$Output = ""
    )
    Write-LoopHandoffNote -Card $Card -Reason $Reason -Detail $Detail -Output $Output
    Set-CardStatus -CardId $Card.Id -NewStatus "Blocked (failure-blocked) - $Reason - see current/handoff-note.md"
    Stop-Loop "Card $($Card.Id) is Blocked: $Reason. The reason is in current/handoff-note.md. Next: invoke /implement-cards and give a fix direction."
}


# --- The loop's own check of a finished card ---

function Get-ChangedPaths {
    # Every path the working tree changes against HEAD, tracked or new, with
    # forward slashes. Gitignored files (current/, artifacts/) are not listed.
    $paths = @()
    foreach ($line in (Invoke-Git -Arguments @("status", "--porcelain", "--untracked-files=all"))) {
        if ($line.Length -lt 4) { continue }
        $path = $line.Substring(3)
        if ($path -match ' -> (.+)$') { $path = $Matches[1] }
        $paths += $path.Trim('"').Replace("\", "/")
    }
    return @($paths)
}

function Get-TestFunctionBodies {
    # Splits GDScript text into a map of function name -> body text. A body is
    # the func line and the indented lines under it: the blank and column-0
    # lines after it (the next function's ## doc comment, a top-level
    # declaration) belong to what follows. Without that trim, adding a
    # function after a protected one would count as a change to it.
    param([string]$Text)
    $bodies = @{}
    $found = [regex]::Matches($Text, '(?ms)^func\s+([A-Za-z0-9_]+)\s*\(.*?(?=^func\s|^class\s|\z)')
    foreach ($m in $found) {
        $lines = @(($m.Value -replace '\r', '') -split "`n")
        $end = $lines.Count - 1
        while ($end -gt 0 -and ($lines[$end].Trim() -eq '' -or $lines[$end] -notmatch '^\s')) { $end-- }
        $bodies[$m.Groups[1].Value] = ($lines[0..$end] -join "`n")
    }
    return $bodies
}

function Find-ProtectedTestChanges {
    <#
    .SYNOPSIS
        Lists the test functions a card changed that its Tests field does not list.

    .DESCRIPTION
        A card adds or changes only the tests it lists. For every test file
        that existed at HEAD and changed, it compares each function with its
        HEAD version. A changed or deleted test_ function the card does not
        list is a violation. A changed helper (a _ function) is a violation
        when an unlisted test calls it. A deleted test file is a violation
        unless the card lists every test in it.
    #>
    param([Parameter(Mandatory)][pscustomobject]$Card, [Parameter(Mandatory)][string[]]$ChangedPaths)
    $listed = @([regex]::Matches($Card.Tests, 'test_[A-Za-z0-9_]+') | ForEach-Object { $_.Value })
    $violations = @()
    foreach ($path in $ChangedPaths) {
        if ($path -notmatch '^tests/.+\.gd$') { continue }
        $headText = & { $ErrorActionPreference = "Continue"; git -C $RepoRoot show "HEAD:$path" 2>$null }
        if ($LASTEXITCODE -ne 0) { continue }  # a new file: nothing to protect
        $before = Get-TestFunctionBodies -Text ($headText -join "`n")
        $fullPath = Join-Path $RepoRoot $path
        $after = @{}
        if (Test-Path -LiteralPath $fullPath) { $after = Get-TestFunctionBodies -Text (Read-Utf8File -Path $fullPath) }
        foreach ($name in $before.Keys) {
            $changed = (-not $after.ContainsKey($name)) -or ($after[$name] -replace '\r', '') -ne ($before[$name] -replace '\r', '')
            if (-not $changed) { continue }
            if ($name.StartsWith("test_")) {
                if ($listed -notcontains $name) { $violations += "$path`: $name (not on the card)" }
                continue
            }
            $callers = @($before.Keys | Where-Object { $_.StartsWith("test_") -and $listed -notcontains $_ -and $before[$_] -match "\b$name\(" })
            if ($callers.Count -gt 0) { $violations += "$path`: helper $name, used by unlisted $($callers -join ', ')" }
        }
    }
    return @($violations)
}

function Invoke-FullSuite {
    <#
    .SYNOPSIS
        Runs the full GUT suite headless at the fixed frame rate.

    .OUTPUTS
        A PSCustomObject: Passed (bool), Tests (int), Failures (int), Detail (string).
    #>
    if (Test-Path $JunitFile) { Remove-Item $JunitFile }
    $arguments = @("--headless", "--fixed-fps", "60", "--path", $RepoRoot, "-s", "addons/gut/gut_cmdln.gd",
        "-gconfig=", "-gdir=res://tests", "-ginclude_subdirs", "-gjunit_xml_file=$JunitFile", "-gexit")
    $logFile = Join-Path $ArtifactsDir "loop-suite.log"
    $process = Start-Process -FilePath $GodotExe -ArgumentList $arguments -NoNewWindow -PassThru `
        -RedirectStandardOutput $logFile -RedirectStandardError "$logFile.err"
    if (-not $process.WaitForExit($SuiteTimeoutSeconds * 1000)) {
        $process.Kill()
        return [pscustomobject]@{ Passed = $false; Tests = 0; Failures = 0; Detail = "The full suite did not finish in $SuiteTimeoutSeconds s; it was stopped." }
    }
    if (-not (Test-Path $JunitFile)) {
        return [pscustomobject]@{ Passed = $false; Tests = 0; Failures = 0; Detail = "The full suite wrote no JUnit file; see artifacts/loop-suite.log." }
    }
    [xml]$junit = Read-Utf8File -Path $JunitFile
    $tests = 0
    $failures = 0
    $failed = @()
    foreach ($suite in $junit.SelectNodes("//testsuite")) {
        $tests += [int]$suite.tests
        foreach ($case in $suite.SelectNodes("testcase[failure]")) {
            $failures++
            $failed += "$($suite.name) :: $($case.name)"
        }
    }
    if ($tests -eq 0) {
        return [pscustomobject]@{ Passed = $false; Tests = 0; Failures = 0; Detail = "Zero tests ran: a setup failure, not a pass." }
    }
    $detail = if ($failures -gt 0) { "Failing: " + ($failed -join "; ") } else { "$tests tests, all green." }
    return [pscustomobject]@{ Passed = ($failures -eq 0); Tests = $tests; Failures = $failures; Detail = $detail }
}

function Test-LintClean {
    # Runs gdformat --check and gdlint on the changed GDScript files.
    param([string[]]$ChangedPaths)
    $scripts = @($ChangedPaths | Where-Object { $_ -match '\.gd$' -and (Test-Path -LiteralPath (Join-Path $RepoRoot $_)) })
    if ($scripts.Count -eq 0) { return "" }
    $problems = @()
    Push-Location $RepoRoot
    try {
        $format = & { $ErrorActionPreference = "Continue"; gdformat --check @scripts 2>&1 | ForEach-Object { "$_" } }
        if ($LASTEXITCODE -ne 0) { $problems += ($format -join "`n") }
        $lint = & { $ErrorActionPreference = "Continue"; gdlint @scripts 2>&1 | ForEach-Object { "$_" } }
        if ($LASTEXITCODE -ne 0) { $problems += ($lint -join "`n") }
    } finally {
        Pop-Location
    }
    return ($problems -join "`n")
}

function Get-CommitPlan {
    <#
    .SYNOPSIS
        Reads and validates current/commit-plan.json against the diff.

    .DESCRIPTION
        The plan is {"commits": [{"message": "...", "files": ["..."]}]}, in the
        order the commits are made. Each subject follows the commit skill's
        format; a docs commit holds only docs/ files and a code commit none;
        every changed path is in exactly one commit, and no commit names a
        path that did not change. Before the coverage check, each changed
        Godot sidecar the plan left out (a .uid or .import file) joins the
        commit that holds its source file, so a forgotten sidecar never
        blocks a card; a sidecar whose source is in no commit is still left
        out. Returns the plan, or throws with the reason.
    #>
    param([Parameter(Mandatory)][string[]]$ChangedPaths)
    if (-not (Test-Path $CommitPlanFile)) { throw "The run wrote no current/commit-plan.json." }
    try { $plan = (Read-Utf8File -Path $CommitPlanFile) | ConvertFrom-Json } catch { throw "current/commit-plan.json is not valid JSON: $($_.Exception.Message)" }
    $commits = @($plan.commits)
    if ($commits.Count -eq 0) { throw "The commit plan has no commits." }
    $planned = @{}
    # Source path -> the commit that holds it, for attaching sidecars below.
    $commitOf = @{}
    foreach ($commit in $commits) {
        $subject = ([string]$commit.message -split "\r?\n")[0]
        if ($subject -notmatch $CommitSubjectPattern) { throw "Commit subject '$subject' is not <type>(<system>): <summary> with an allowed type." }
        $type = $subject.Substring(0, $subject.IndexOf("("))
        foreach ($file in @($commit.files)) {
            $path = ([string]$file).Replace("\", "/")
            if ($planned.ContainsKey($path)) { throw "$path is in more than one commit." }
            $planned[$path] = $true
            $commitOf[$path] = $commit
            $isDocs = $path.StartsWith("docs/")
            if ($type -eq "docs" -and -not $isDocs) { throw "Docs commit '$subject' includes $path, which is not Documentation." }
            if ($type -in @("feat", "fix", "test", "refactor") -and $isDocs) { throw "Code commit '$subject' includes Documentation $path; docs commits are separate." }
        }
    }
    # Godot writes a .uid beside every new script and a .import beside every
    # new asset, and a run often plans the source but forgets the sidecar.
    # Each sidecar travels with its source, in the same commit.
    foreach ($path in $ChangedPaths) {
        if ($planned.ContainsKey($path) -or $path -notmatch '\.(uid|import)$') { continue }
        $source = $path.Substring(0, $path.LastIndexOf("."))
        if (-not $commitOf.ContainsKey($source)) { continue }
        $owner = $commitOf[$source]
        $owner.files = @($owner.files) + $path
        $planned[$path] = $true
    }
    $missing = @($ChangedPaths | Where-Object { -not $planned.ContainsKey($_) })
    $extra = @($planned.Keys | Where-Object { $ChangedPaths -notcontains $_ })
    if ($missing.Count -gt 0) { throw "The commit plan leaves out changed files: $($missing -join ', ')." }
    if ($extra.Count -gt 0) { throw "The commit plan names files that did not change: $($extra -join ', ')." }
    return $commits
}

function Test-CardDone {
    <#
    .SYNOPSIS
        The loop's own check of a card the run reported done.

    .OUTPUTS
        "" when the card passes, otherwise the reason it does not; plus the
        validated commit plan in $script:checkedPlan.
    #>
    param([Parameter(Mandatory)][pscustomobject]$Card, [Parameter(Mandatory)][string]$ExpectedBranch)
    $branch = @(Invoke-Git -Arguments @("branch", "--show-current"))[0].Trim()
    if ($branch -ne $ExpectedBranch) { return "the run left the scope branch: on $branch, expected $ExpectedBranch" }
    $changed = @(Get-ChangedPaths)
    if ($changed.Count -eq 0) { return "the run reported done but changed nothing" }
    $protected = @($changed | Where-Object { $_ -match $ProtectedPathPattern })
    if ($protected.Count -gt 0) { return "the run changed protected paths: $($protected -join ', ')" }
    $testChanges = @(Find-ProtectedTestChanges -Card $Card -ChangedPaths $changed)
    if ($testChanges.Count -gt 0) { return "the run changed tests the card does not list: $($testChanges -join '; ')" }
    $lint = Test-LintClean -ChangedPaths $changed
    if ($lint -ne "") { return "lint or format is not clean:`n$lint" }
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Loop check: running the full suite" }
    $suite = Invoke-FullSuite
    if (-not $suite.Passed) { return "the full suite is not green: $($suite.Detail)" }
    try { $script:checkedPlan = Get-CommitPlan -ChangedPaths $changed } catch { return "the commit plan is wrong: $($_.Exception.Message)" }
    $script:lastSuite = $suite
    return ""
}

function Test-CardAlreadyDone {
    <#
    .SYNOPSIS
        The loop's own check of a card the run reported already done.

    .DESCRIPTION
        Only a resumed card (its handoff note was in the prompt) or a
        feedback pass may close with no commit: a first pass with nothing to
        build means the kanban is wrong, and that is the user's call. The
        tree must be clean, so the run left no half-made work behind, and the
        full suite must be green, so the work the run found is really there.

    .OUTPUTS
        "" when the card passes, otherwise the reason it does not.
    #>
    param(
        [Parameter(Mandatory)][string]$ExpectedBranch,
        [Parameter(Mandatory)][bool]$IsResumeOrFeedback
    )
    if (-not $IsResumeOrFeedback) { return "a first pass with nothing to commit; the card may not belong in the kanban" }
    $branch = @(Invoke-Git -Arguments @("branch", "--show-current"))[0].Trim()
    if ($branch -ne $ExpectedBranch) { return "the run left the scope branch: on $branch, expected $ExpectedBranch" }
    $changed = @(Get-ChangedPaths)
    if ($changed.Count -gt 0) { return "the run said nothing is left to commit, but the working tree changed: $($changed -join ', ')" }
    if (Test-Path $CommitPlanFile) { return "the run said nothing is left to commit, but wrote current/commit-plan.json" }
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Loop check: running the full suite" }
    $suite = Invoke-FullSuite
    if (-not $suite.Passed) { return "the full suite is not green: $($suite.Detail)" }
    $script:lastSuite = $suite
    return ""
}

function Invoke-CommitPlan {
    # Makes the plan's commits in order, with the local hooks running.
    param([Parameter(Mandatory)][object[]]$Commits)
    $messageFile = Join-Path $RepoRoot "current\commit-message.txt"
    # Start from an empty index. A run may have staged changes itself (a
    # `git rm` stages a deletion): `git add` then finds no such path, and
    # `git commit` would put whatever is staged into the plan's first commit.
    # A mixed reset keeps the working tree, so each commit stages exactly its
    # own paths, deletions included.
    Invoke-Git -Arguments @("reset", "--quiet") | Out-Null
    foreach ($commit in $Commits) {
        $files = @($commit.files | ForEach-Object { ([string]$_).Replace("\", "/") })
        Invoke-Git -Arguments (@("add", "--all", "--") + $files) | Out-Null
        Write-Utf8File -Path $messageFile -Text ([string]$commit.message).Trim()
        Invoke-Git -Arguments @("commit", "--quiet", "--file", $messageFile) | Out-Null
    }
    Remove-Item -Path $messageFile -ErrorAction SilentlyContinue
    Remove-Item -Path $CommitPlanFile -ErrorAction SilentlyContinue
}


# --- Status ---

function Get-LoopEstimate {
    # The clean-run time left in the cards not done, from their sizes and the
    # learned rate (see Get-CardsEstimate in LoopSupport.psm1).
    param([object[]]$Cards, [pscustomobject]$Current)
    $left = @($Cards | Where-Object { (Get-CardStatus $_) -ne "Done" })
    $unitsLeft = [int[]]@($left | ForEach-Object { Get-CardUnits -Tests $_.Tests -CodeFiles $_.CodeFiles })
    $currentUnits = 0
    if ($null -ne $Current) { $currentUnits = Get-CardUnits -Tests $Current.Tests -CodeFiles $Current.CodeFiles }
    return Get-CardsEstimate -SecondsPerUnit (Get-SecondsPerUnit -RepoRoot $RepoRoot) -UnitsLeft $unitsLeft -CurrentUnits $currentUnits
}


function Update-Progress {
    # Writes the overall progress fields of the status file.
    param([object[]]$Cards, [pscustomobject]$Current, [string]$LastResult)
    $done = @($Cards | Where-Object { (Get-CardStatus $_) -eq "Done" }).Count
    $total = $Cards.Count
    $estimate = Get-LoopEstimate -Cards $Cards -Current $Current
    $fields = @{
        node = "Implement Cards"; state = "running"; needs_user = ""
        progress_done = $done; progress_total = $total; progress_unit = "cards"
        progress_percent = $(if ($total -gt 0) { [int](100 * $done / $total) } else { 0 })
        eta_seconds = [int]$estimate.Seconds; eta_floor_seconds = [int]$estimate.FloorSeconds
        eta_from = (Get-Date).ToString("s"); eta_note = "then the Post-Implementation critic loop"
        loop_started = $script:loopStarted.ToString("s")
    }
    if ($null -ne $Current) { $fields["current"] = "$($Current.Id) - $($Current.Goal)" }
    if ($LastResult -ne "") { $fields["last_result"] = $LastResult }
    Update-LoopStatus -RepoRoot $RepoRoot -Fields $fields
}


# --- Preconditions ---

foreach ($required in @(
        @{ Path = $StateFile; Message = ".state.md is missing. Stop. Tell the user; offer to recreate it with approval." },
        @{ Path = $KanbanFile; Message = "current/kanban.md is missing. Stop. The state guard should have caught this." },
        @{ Path = $PrdFile; Message = "current/prd.md is missing. Stop. The state guard should have caught this." },
        @{ Path = $SkillFile; Message = ".claude/skills/implement-cards/SKILL.md is missing. Stop. A card run cannot follow it." },
        @{ Path = $GodotExe; Message = "tools/godot/Godot_console.exe is missing. Stop. Tests cannot run without it." },
        @{ Path = $Runner; Message = "scripts/run-claude.ps1 is missing. Stop." })) {
    if (-not (Test-Path $required.Path)) { Stop-Loop $required.Message }
}
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) { Stop-Loop "The claude CLI is not on PATH. Stop. Card runs need it." }

$stateText = Read-Utf8File -Path $StateFile
# Where the loop may run is in the state rules, never here.
try { $allowedNodes = @(Get-LoopNode -RepoRoot $RepoRoot -Loop $(if ($FixCards) { "agentic-fix-cards" } else { "agentic" })) }
catch { Stop-Loop "$($_.Exception.Message) Stop." }
$currentNode = if ($stateText -match '(?m)^Current node:\s*(.+?)\s*$') { $Matches[1] } else { "" }
if (-not ($allowedNodes -contains $currentNode)) {
    Stop-Loop ".state.md says Current node: '$currentNode'. The state rules let this loop run only at: $($allowedNodes -join ', '). Stop."
}
$scopeFile = ""
$milestoneFile = ""
if ($stateText -match '(?m)^Scope:\s*(.+?)\s*$') { $scopeFile = $Matches[1].Trim() }
if ($stateText -match '(?m)^Milestone:\s*(.+?)\s*$') { $milestoneFile = $Matches[1].Trim() }
if ($scopeFile -in @("", "not yet picked") -or $milestoneFile -in @("", "not yet picked")) {
    Stop-Loop ".state.md has no scope or milestone picked. Stop."
}
foreach ($doc in @("docs\scopes\$scopeFile", "docs\milestones\$milestoneFile")) {
    if (-not (Test-Path (Join-Path $RepoRoot $doc))) { Stop-Loop "$doc is missing. Stop. Files on disk win." }
}
$expectedBranch = $scopeFile -replace "\.md$", ""
$actualBranch = @(Invoke-Git -Arguments @("branch", "--show-current"))[0].Trim()
if ($actualBranch -ne $expectedBranch) { Stop-Loop "Not on the scope branch. Expected $expectedBranch, on $actualBranch. Stop." }
if (-not (Test-Path $ArtifactsDir)) { New-Item -ItemType Directory -Path $ArtifactsDir | Out-Null }


# --- Main loop ---

$script:checkedPlan = $null
$script:lastSuite = $null
$script:loopStarted = Get-Date

Enter-LoopLock
Update-LoopStatus -RepoRoot $RepoRoot -Reset -Fields @{ node = "Implement Cards"; state = "running"; needs_user = "" }
try {
    # Recovery: a card left In progress by a loop that stopped (a shutdown, a
    # closed session) goes back to To do; its partial work stays in the tree.
    foreach ($card in @(Get-KanbanCards)) {
        if ((Get-CardStatus $card) -ne "In progress") { continue }
        $tree = (Invoke-Git -Arguments @("status", "--short")) -join "`n"
        Set-CardStatus -CardId $card.Id -NewStatus "To do"
        if ($tree -ne "") {
            $existing = Read-Utf8File -Path $HandoffFile
            $partial = "## Partial attempt in the working tree`n`nA loop stopped while $($card.Id) was In progress (a shutdown, an update restart, or a closed session). Its uncommitted changes are still in the working tree:`n`n``````n$tree`n```````n`nRead git diff first. Keep what is right, finish the rest; nothing was deleted.`n"
            if ($existing -match [regex]::Escape($card.Id)) {
                Write-Utf8File -Path $HandoffFile -Text "$existing`n$partial"
            } else {
                Write-Utf8File -Path $HandoffFile -Text "# Handoff note - $($card.Id)`n`nCard: $($card.Id) - $($card.Goal)`n`n$partial"
            }
        }
        Write-LoopLine "Recovered $($card.Id): it was left In progress; set back to To do."
    }

    while ($true) {
        $cards = @(Get-KanbanCards)
        if ($cards.Count -eq 0) { Stop-Loop "current/kanban.md has no cards. Stop. The kanban is malformed or empty." }
        $unknown = @($cards | Where-Object { (Get-CardStatus $_) -eq "Unknown" })
        if ($unknown.Count -gt 0) {
            $unknownIds = ($unknown | ForEach-Object { "$($_.Id) (Status: $($_.Status))" }) -join ", "
            Stop-Loop "Loop stopped: card(s) with an unknown Status: $unknownIds. Status must be To do, In progress, Done, or Blocked."
        }

        $nextCard = $null
        foreach ($card in $cards) {
            if ((Get-CardStatus $card) -eq "To do" -and (Test-DependenciesDone -Card $card -Cards $cards)) { $nextCard = $card; break }
        }
        if ($null -eq $nextCard) {
            if (@($cards | Where-Object { (Get-CardStatus $_) -eq "Done" }).Count -eq $cards.Count) {
                Update-Progress -Cards $cards -Current $null -LastResult "All $($cards.Count) cards done."
                Stop-Loop "Loop ended: all $($cards.Count) cards done." -Code 0
            }
            $blockedIds = (@($cards | Where-Object { (Get-CardStatus $_) -eq "Blocked" }) | ForEach-Object { $_.Id }) -join ", "
            Stop-Loop "Loop stopped: no unblocked cards left, but not all cards are done. Blocked: $blockedIds. Next: read current/handoff-note.md, then invoke /implement-cards and give a fix direction."
        }

        # The card-run prompt: the card's fields, its Feedback on a feedback
        # pass, and its handoff note if an earlier run stopped on it.
        $handoffSection = ""
        $noteText = Read-Utf8File -Path $HandoffFile
        if ($noteText -match [regex]::Escape($nextCard.Id)) {
            $handoffSection = "`nHandoff note for this card (an earlier run stopped on it - read it first, follow the user's fix direction, do not redo what it says was tried):`n$noteText`n"
        }
        $feedbackSection = ""
        if ($nextCard.Feedback -ne "") {
            $feedbackSection = "`nFeedback for this round (this is work; do not assume the Acceptance above is met - a Major update may have changed it, so check each criterion and each listed test against the code and build what is missing, test-first):`n$($nextCard.Feedback)`n"
        }
        $prompt = @"
Read .claude/skills/implement-cards/SKILL.md and follow its Per-card process for one card.

Card: $($nextCard.Id) - $($nextCard.Goal)
PRD section: $($nextCard.PrdSection)
Acceptance: $($nextCard.Acceptance)
Tests: $($nextCard.Tests)
Documentation to update: $($nextCard.Docs)
Code files: $($nextCard.CodeFiles)
$feedbackSection$handoffSection
Work the card. Do not commit and do not change any Status line: write current/commit-plan.json as the skill describes, and the loop checks the card and makes the commits.
When the card is done, print exactly one marker on its own line: CARD_DONE $($nextCard.Id).
If an earlier card or round already did all of this card's work, so there is nothing to commit, print exactly one marker on its own line: CARD_ALREADY_DONE $($nextCard.Id).
If it cannot be done, write current/handoff-note.md as the skill describes and print exactly one marker on its own line: NEEDS_INTERVENTION.
"@

        Set-CardStatus -CardId $nextCard.Id -NewStatus "In progress"
        Update-Progress -Cards $cards -Current $nextCard -LastResult ""
        $doneCount = @($cards | Where-Object { $_.Status -eq "Done" }).Count
        $left = Format-Estimate -Seconds (Get-LoopEstimate -Cards $cards -Current $nextCard).Seconds
        Write-LoopLine "$(Get-ShortCardId $nextCard.Id) started ($($doneCount + 1) of $($cards.Count), $left left): $($nextCard.Goal)"
        Remove-Item -Path $CommitPlanFile -ErrorAction SilentlyContinue
        $cardStarted = Get-Date

        $run = & $Runner -RepoRoot $RepoRoot -Prompt $prompt -Model sonnet -Label $nextCard.Id -Kind card -MarkerPattern $CardMarkerPattern

        switch ($run.Outcome) {
            "TurnCap" {
                Stop-Card -Card $nextCard -Reason "reached the turn cap" -Output $run.RawOutput `
                    -Detail "The run used its 100 turns without finishing. A run that long is stuck: it is not retried."
            }
            "Interrupted" {
                Stop-Card -Card $nextCard -Reason "ended without reporting" -Output $run.RawOutput `
                    -Detail "The run ended with no marker $($run.Attempts) times in a row (the runner retried it). It was not a usage limit and not the turn cap."
            }
            "UsageLimit" {
                Stop-Card -Card $nextCard -Reason "usage limit, retry as is" -Output $run.RawOutput `
                    -Detail "The Claude usage limit stopped the run again and again; the runner's waits are spent. Nothing in the card failed."
            }
        }

        if ($run.Output -match '(?m)^NEEDS_INTERVENTION\s*$') {
            $note = Read-Utf8File -Path $HandoffFile
            if ($note -notmatch [regex]::Escape($nextCard.Id)) {
                Stop-Card -Card $nextCard -Reason "asked for intervention without a handoff note" -Output $run.RawOutput `
                    -Detail "The run printed NEEDS_INTERVENTION but wrote no handoff note for this card. Its last output is below."
            }
            Set-CardStatus -CardId $nextCard.Id -NewStatus "Blocked (failure-blocked) - see current/handoff-note.md"
            Stop-Loop "Card $($nextCard.Id) is Blocked: the run asked for intervention. The reason is in current/handoff-note.md. Next: invoke /implement-cards and give a fix direction."
        }

        if ($run.Output -match ('(?m)^CARD_ALREADY_DONE\s+' + [regex]::Escape($nextCard.Id) + '\s*$')) {
            Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Loop check: verifying the card" }
            $isResumeOrFeedback = ($handoffSection -ne "" -or $feedbackSection -ne "")
            $problem = Test-CardAlreadyDone -ExpectedBranch $expectedBranch -IsResumeOrFeedback $isResumeOrFeedback
            if ($problem -ne "") {
                Stop-Card -Card $nextCard -Reason "failed the loop's check" -Output $run.Output `
                    -Detail "The run reported CARD_ALREADY_DONE, but the loop's own check found: $problem"
            }
            Set-CardStatus -CardId $nextCard.Id -NewStatus "Done"
            Update-StateKanbanList -CardId $nextCard.Id
            if ((Read-Utf8File -Path $HandoffFile) -match [regex]::Escape($nextCard.Id)) { Remove-Item -Path $HandoffFile }
            $result = "$(Get-ShortCardId $nextCard.Id) closed with nothing to commit (already done), suite $($script:lastSuite.Tests)/$($script:lastSuite.Tests) green"
            Update-Progress -Cards @(Get-KanbanCards) -Current $null -LastResult $result
            Write-LoopLine $result
            continue
        }

        if ($run.Output -notmatch ('(?m)^CARD_DONE\s+' + [regex]::Escape($nextCard.Id) + '\s*$')) {
            Stop-Card -Card $nextCard -Reason "reported the wrong card" -Output $run.RawOutput `
                -Detail "The run's marker does not name $($nextCard.Id)."
        }

        Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Loop check: verifying the card" }
        $problem = Test-CardDone -Card $nextCard -ExpectedBranch $expectedBranch
        if ($problem -ne "") {
            Stop-Card -Card $nextCard -Reason "failed the loop's check" -Output $run.Output `
                -Detail "The run reported CARD_DONE, but the loop's own check found: $problem"
        }
        try {
            Invoke-CommitPlan -Commits $script:checkedPlan
        } catch {
            Stop-Card -Card $nextCard -Reason "a commit failed" -Output $run.Output `
                -Detail "The card passed every check, but making its commits failed: $($_.Exception.Message). A commit hook may have refused it; it is never bypassed."
        }

        Set-CardStatus -CardId $nextCard.Id -NewStatus "Done"
        Update-StateKanbanList -CardId $nextCard.Id
        if ((Read-Utf8File -Path $HandoffFile) -match [regex]::Escape($nextCard.Id)) { Remove-Item -Path $HandoffFile }
        $minutes = ((Get-Date) - $cardStarted).TotalMinutes
        # Only a card built from scratch in one run times the rate: a resume
        # after a Blocked card or a feedback pass is part of a card. Its time
        # leaves out the runner's usage-limit waits.
        if ($handoffSection -eq "" -and $feedbackSection -eq "") {
            $units = Get-CardUnits -Tests $nextCard.Tests -CodeFiles $nextCard.CodeFiles
            Add-CardTimeEntry -RepoRoot $RepoRoot -CardId $nextCard.Id -Units $units -WorkSeconds ($minutes * 60 - $run.WaitSeconds)
        }
        $result = "$(Get-ShortCardId $nextCard.Id) done in {0:N0} min, suite $($script:lastSuite.Tests)/$($script:lastSuite.Tests) green" -f $minutes
        Update-Progress -Cards @(Get-KanbanCards) -Current $null -LastResult $result
        Write-LoopLine $result
    }
} finally {
    Exit-LoopLock
}
