# Agentic loop script - iterates the kanban, one card at a time.
# Location: scripts/run-agentic-loop.ps1 in the repo root, committed.
# The implement-cards skill checks the preconditions and launches this script
# in the background (never in the foreground: a foreground Bash call in Claude
# Code is killed after at most 10 minutes). The user runs
# scripts/keep-awake.ps1 in their own terminal. The script iterates the
# cards, one at a time, and the skill reads the outcome when it exits.
# A card run never writes .state.md. This script updates only the Kanban list
# in it, after a card is done. Current node and Last completed are untouched
# here; update-state writes those, at the end of the loop.
# NO_CARDS is determined by this script (a card run never prints it), and a
# failed run must write a handoff note that says why it failed.
#
# How it works, in order:
#   1. Check .state.md (Current node is Implement Cards), current/kanban.md,
#      current/prd.md, the scope branch, tools/godot/Godot_console.exe, the claude CLI,
#      and artifacts/ (created if missing, for the JUnit export). If any check
#      fails, stop and warn the user.
#   1b. Take current/loop.lock (one loop at a time). A live lock is a stop;
#      a stale lock (its process is gone) is reported, never cleared here.
#      The lock is released on every exit except a killed process.
#   2. Find the next unblocked card in the kanban (Status To do, Depends on
#      all Done, in Build order). If none remain and all are Done, the loop
#      ends (all cards done). If none are unblocked but some are Blocked, the
#      loop ends (user intervention - the Blocked cards need direction).
#   3. Run one fresh headless Claude Code run for that card:
#        "<card prompt>" | claude -p --model sonnet --permission-mode acceptEdits --allowedTools "Read,Write,Edit,Glob,Grep,Bash,Skill" --output-format text
#      Each run is a fresh process, fresh context, and exits when the card
#      is done. The run prints exactly one marker to stdout:
#        CARD_DONE <card-id>   - card committed, tests green, lint/format clean, Documentation updated
#        NEEDS_INTERVENTION    - 3 failed fix attempts, invention, scope creep, docs drift, or a failed commit
#      NO_CARDS is not a run marker: this script determines it in step 2.
#   4. On CARD_DONE, verify the kanban shows the card Done and git log shows
#      a new commit, update the Kanban list in .state.md, delete the handoff
#      note if it names that card, and loop to the next card.
#      On NEEDS_INTERVENTION, a non-zero exit, or no marker, stop:
#      verify current/handoff-note.md exists (write a minimal one from the
#      run's output if it does not), make sure the card is marked Blocked in
#      the kanban, and exit 1. The state is unchanged.
#   5. When the loop ends with all cards done, exit 0. Either way, the
#      implement-cards session is notified of the exit and reads the outcome
#      from the kanban: all Done -> update-state to User Review; a Blocked
#      card -> report the handoff note and wait for the user.
#
# Model: implementation runs on Sonnet. Each card run passes --model sonnet
# explicitly, so a card run is Sonnet regardless of the parent session's model.
# A fresh claude -p process takes its model from the --model flag.

param(
    [string]$RepoRoot = (Get-Location).Path
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$StateFile = Join-Path $RepoRoot ".state.md"
$KanbanFile = Join-Path $RepoRoot "current\kanban.md"
$PrdFile = Join-Path $RepoRoot "current\prd.md"
$HandoffFile = Join-Path $RepoRoot "current\handoff-note.md"
$SkillFile = Join-Path $RepoRoot ".claude\skills\implement-cards\SKILL.md"
$GodotExe = Join-Path $RepoRoot "tools\godot\Godot_console.exe"
$ArtifactsDir = Join-Path $RepoRoot "artifacts"
$LockFile = Join-Path $RepoRoot "current\loop.lock"

# Encoding. Windows PowerShell 5.1 reads files without a byte order mark as
# Windows-1252, writes Set-Content in Windows-1252, and decodes a native
# command's output with the console code page (437). Every file here is UTF-8
# without a BOM, and claude prints UTF-8, so all three are set to UTF-8 below.
# Without this, a character such as an em dash or a middle dot is garbled in
# the kanban, the state file, the handoff note, and the card prompt.
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $Utf8NoBom } catch { }
$OutputEncoding = $Utf8NoBom
# Card runs inherit this. Python on Windows otherwise opens files in the
# locale code page (Windows-1252): an inline script that rewrites a UTF-8
# file then saves non-ASCII characters as Windows-1252 bytes.
$env:PYTHONUTF8 = "1"

function Write-Utf8File {
    # Writes text as UTF-8 without a BOM, exactly as given (no added newline).
    param([string]$Path, [string]$Text)
    [System.IO.File]::WriteAllText($Path, $Text, $Utf8NoBom)
}

function Stop-WithMessage {
    param([string]$Message)
    Write-Host $Message
    exit 1
}

function Get-LockProcessId {
    # Reads the process ID from current/loop.lock ("pid=<n>" line), or 0.
    $lockText = Get-Content -Encoding UTF8 -Path $LockFile -Raw -ErrorAction SilentlyContinue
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

$CardRunMarker = "follow its Per-card process for one card"

function Get-RunningCardRuns {
    # Card runs still alive from an earlier loop. Killing a loop does not kill
    # its claude -p child: the run keeps working and committing on its own.
    # A card run is recognised by the first line of the prompt this script
    # builds, which appears on its process command line.
    @(Get-CimInstance -ClassName Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $null -ne $_.CommandLine -and $_.CommandLine.Contains($CardRunMarker) })
}

function Enter-LoopLock {
    # One loop at a time, and never alongside an orphaned card run.
    # Creates current/loop.lock atomically (CreateNew fails if the file
    # exists), so two loops started together cannot both get it. A lock held
    # by a live loop is a stop. A lock left by a dead loop is reported, never
    # cleared silently: that loop may have left a card In progress.
    try {
        $stream = [System.IO.File]::Open($LockFile, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    } catch {
        if (-not (Test-Path $LockFile)) { throw }
        # A loop that just created the lock may not have written its PID yet.
        $lockPid = 0
        for ($attempt = 0; $attempt -lt 20 -and $lockPid -eq 0; $attempt++) {
            $lockPid = Get-LockProcessId
            if ($lockPid -eq 0) { Start-Sleep -Milliseconds 100 }
        }
        if ($lockPid -eq 0) {
            Stop-WithMessage "Loop not started: current/loop.lock exists but names no process. Check that no loop is running, then delete current/loop.lock and start again."
        }
        if (Test-LoopProcessAlive -ProcessId $lockPid) {
            Stop-WithMessage "Loop not started: another loop is running (PID $lockPid, current/loop.lock). Only one loop runs at a time."
        }
        Stop-WithMessage "Loop not started: stale lock current/loop.lock (PID $lockPid is not running). A previous loop died without cleaning up. Check the kanban for a card left In progress, then delete current/loop.lock and start again."
    }
    $writer = New-Object System.IO.StreamWriter($stream)
    $writer.Write("pid=$PID`nstarted=$(Get-Date -Format s)`n")
    $writer.Close()
    # Checked after taking the lock, so a live loop is reported as a live
    # loop, not as an orphan. No loop holds the lock here, so any card run
    # still alive was left by a loop that died.
    $orphans = @(Get-RunningCardRuns)
    if ($orphans.Count -gt 0) {
        Exit-LoopLock
        $orphanIds = ($orphans | ForEach-Object { $_.ProcessId }) -join ", "
        Stop-WithMessage "Loop not started: a card run is still running (PID $orphanIds), left by a loop that died. Wait for it to finish, check the kanban, then start again."
    }
}

function Exit-LoopLock {
    # Removes current/loop.lock only if this process owns it.
    if ((Test-Path $LockFile) -and (Get-LockProcessId) -eq $PID) {
        Remove-Item -Path $LockFile
    }
}

function Get-AcceptanceText {
    # Reads a card's Acceptance field in either form create-kanban may write:
    #   - Acceptance: <criteria on the same line>
    #   - Acceptance:
    #     - <criterion>        (indented sub-bullets, one criterion each)
    # Collects the same-line text plus every indented line after it, up to the
    # next unindented line (the next "- Field:" bullet). Criteria are returned
    # one per line, so markers such as (no-change) reach the card run intact.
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
    # Reads a card's "- Feedback (n): <item>" lines, added by user-review on a
    # feedback pass, one per line, as written. Returns "" when the card has
    # none. On a feedback pass these items are work for the round. The
    # Acceptance may or may not still be met: a Major update can change it
    # after the Feedback lines were written, so the prompt never claims it is.
    param([string]$Body)
    $collected = @()
    foreach ($line in ($Body -split "\r?\n")) {
        if ($line -match '^- Feedback\b') { $collected += $line.Trim() }
    }
    return ($collected -join "`n")
}

function Get-KanbanCards {
    # Parses current/kanban.md into one object per card, in file (Build) order.
    # Card format: "### card-nn-slug: Goal" followed by "- Field: value" bullets.
    $text = Get-Content -Encoding UTF8 -Path $KanbanFile -Raw
    $cards = @()
    $matches = [regex]::Matches($text, '(?ms)^### (card-\d+-[a-z0-9-]+): (.+?)$\r?\n(.*?)(?=^### |\z)')
    foreach ($m in $matches) {
        $body = $m.Groups[3].Value
        $card = [pscustomobject]@{
            Id = $m.Groups[1].Value
            Goal = $m.Groups[2].Value.Trim()
            Acceptance = ""
            Feedback = ""
            PrdSection = ""
            Tests = ""
            Docs = ""
            Status = ""
            DependsOn = @()
            CodeFiles = ""
        }
        $card.Acceptance = Get-AcceptanceText -Body $body
        $card.Feedback = Get-FeedbackText -Body $body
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
    if ($Card.Status -eq "Done") { return "Done" }
    if ($Card.Status -eq "To do") { return "To do" }
    if ($Card.Status -eq "In progress") { return "In progress" }
    if ($Card.Status -like "Blocked*") { return "Blocked" }
    return "Unknown"
}

function Set-CardStatus {
    # Sets one card's Status line in current/kanban.md, by line edit. No other lines change.
    param([string]$CardId, [string]$NewStatus)
    $text = Get-Content -Encoding UTF8 -Path $KanbanFile -Raw
    $newline = "`n"
    if ($text -match "`r`n") { $newline = "`r`n" }
    $lines = $text -split '\r?\n'
    $headerIndex = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^### $CardId`:") { $headerIndex = $i; break }
    }
    if ($headerIndex -lt 0) { Stop-WithMessage "Kanban has no card $CardId. Stop." }
    for ($i = $headerIndex + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^### ") { break }
        if ($lines[$i] -match "^- Status: ") {
            $lines[$i] = "- Status: $NewStatus"
            Write-Utf8File -Path $KanbanFile -Text ($lines -join $newline)
            return
        }
    }
    Stop-WithMessage "Kanban card $CardId has no Status line. Stop."
}

function Update-StateKanbanList {
    # Updates the Kanban list in .state.md for one finished card. Only that
    # card's segment changes; Current node and Last completed are untouched.
    # The state file is otherwise written only by the update-state skill.
    param([string]$CardId)
    $text = Get-Content -Encoding UTF8 -Path $StateFile -Raw
    # update-state writes each card as "- <card-id>: <Status>". Match the id
    # followed by a colon, whitespace, or the line end (never a longer id that shares the
    # prefix) and rewrite the status in that same form, so the line is
    # replaced in place instead of a second line being added for the card.
    $escapedId = [regex]::Escape($CardId)
    $pattern = "(?m)(^\s*-\s*$escapedId)(?::[ \t]*|[ \t]+|(?=\r?$))[^;\r\n]*"
    $hasLine = $text -match "(?m)^\s*-\s*$escapedId(?::|[ \t]|\r?$)"
    $updated = [regex]::Replace($text, $pattern, '${1}: Done')
    if ($hasLine -and $updated -eq $text) {
        # The card's line already reads Done: nothing to write.
        return
    }
    if (-not $hasLine) {
        # No line for this card yet: add one after the Kanban: line.
        $updated = [regex]::Replace($text, "(?m)^(Kanban:.*)$", "`$1`n  - ${CardId}: Done", 1)
    }
    if ($updated -eq $text) {
        Write-Host "Warning: could not update the Kanban list in .state.md for $CardId. The kanban is the source of truth for card status."
        return
    }
    Write-Utf8File -Path $StateFile -Text $updated
}

function Test-DependenciesDone {
    # True when every card this card depends on is Done.
    param([pscustomobject]$Card, [object[]]$Cards)
    foreach ($depId in $Card.DependsOn) {
        $dep = $Cards | Where-Object { $_.Id -eq $depId } | Select-Object -First 1
        if ($null -eq $dep -or (Get-CardStatus $dep) -ne "Done") { return $false }
    }
    return $true
}

function Write-MinimalHandoffNote {
    # A run that fails without writing a handoff note leaves no reason behind.
    # Write a minimal one from what this script observed, so the user still
    # has the card, the exit code, and the run's last output.
    param([pscustomobject]$Card, [int]$ExitCode, [string]$Output)
    $tail = ($Output -split "`n" | Select-Object -Last 40) -join "`n"
    if (Test-UsageLimitOutput -Output $Output) {
        Write-UsageLimitHandoffNote -Card $Card -ExitCode $ExitCode -Tail $tail
        return
    }
    $note = "# Handoff note - $($Card.Id)`n`n" +
        "Card: $($Card.Id) - $($Card.Goal)`n" +
        "Status: Blocked (failure-blocked) - run ended without a handoff note`n" +
        "PRD section: $($Card.PrdSection)`n`n" +
        "## What failed, and why`n`n" +
        "The card run ended without writing a handoff note (exit code $ExitCode). " +
        "The reason below is what this script observed, not what the run reported.`n`n" +
        "## Attempts`n`n" +
        "1. The card run ended without reporting. See the output tail below.`n`n" +
        "## What was already tried - do not redo`n`n" +
        "- Unknown: the run did not report what it tried.`n`n" +
        "## Files changed (uncommitted)`n`n" +
        "- Unknown: check git status for the working tree.`n`n" +
        "## Decisions made`n`n" +
        "- None recorded.`n`n" +
        "## Suspected cause`n`n" +
        "Unknown: the run ended without a marker or a note.`n`n" +
        "## Needed from the user`n`n" +
        "Direction on how to proceed with this card.`n`n" +
        "## Next step`n`n" +
        "Decide the fix direction, then re-run the loop for this card.`n`n" +
        "## Run output (last 40 lines)`n`n" +
        "```````n$tail`n```````n"
    Write-Utf8File -Path $HandoffFile -Text $note
}

function Write-NoCommitHandoffNote {
    # The run printed CARD_DONE but made no commit. Most often a feedback pass
    # where the run judged the card finished from its Acceptance and skipped
    # the Feedback items. Its Status line differs from the interrupted-run
    # notes, so implement-cards treats it as a failure, not an automatic retry.
    param([pscustomobject]$Card, [string]$Output)
    $tail = ($Output -split "`n" | Select-Object -Last 40) -join "`n"
    $feedback = "None on the card."
    if ($Card.Feedback -ne "") { $feedback = $Card.Feedback }
    $note = "# Handoff note - $($Card.Id)`n`n" +
        "Card: $($Card.Id) - $($Card.Goal)`n" +
        "Status: Blocked (failure-blocked) - reported done with no commit`n" +
        "PRD section: $($Card.PrdSection)`n`n" +
        "## What failed, and why`n`n" +
        "The card run printed CARD_DONE $($Card.Id) and marked the card Done, but git log shows no new commit. " +
        "A card is done only after at least one commit for the run.`n`n" +
        "## Attempts`n`n" +
        "1. The run reported done without committing. See the output tail below.`n`n" +
        "## What was already tried - do not redo`n`n" +
        "- Reporting the card done from its Acceptance alone. On a feedback pass the Feedback items below are work, and the Acceptance must be checked against the code, not assumed met.`n`n" +
        "## Files changed (uncommitted)`n`n" +
        "- Check git status: the run may have left uncommitted work.`n`n" +
        "## Decisions made`n`n" +
        "- None recorded.`n`n" +
        "## Suspected cause`n`n" +
        "The run judged the card finished without applying its Feedback items, or every item was kanban only.`n`n" +
        "## Feedback on the card`n`n" +
        "$feedback`n`n" +
        "## Needed from the user`n`n" +
        "Direction: apply the Feedback items above (name them), or confirm the card needs no work this round.`n`n" +
        "## Next step`n`n" +
        "Give the fix direction, then re-run the loop for this card.`n`n" +
        "## Run output (last 40 lines)`n`n" +
        "```````n$tail`n```````n"
    Write-Utf8File -Path $HandoffFile -Text $note
}

function Test-UsageLimitOutput {
    # True when the run's output says it stopped on a Claude usage limit, for
    # example "You've hit your 5-hour limit - resets 5:50pm". Checked only on
    # a run that ended without a note and without CARD_DONE.
    param([string]$Output)
    return ($Output -match "(?i)hit your .{0,40}limit|usage limit|limit reached|rate limit")
}

function Write-UsageLimitHandoffNote {
    # The card did not fail: the run was cut off by the Claude usage limit.
    # Say so, so the user does not debug a card that has nothing wrong with it.
    param([pscustomobject]$Card, [int]$ExitCode, [string]$Tail)
    $note = "# Handoff note - $($Card.Id)`n`n" +
        "Card: $($Card.Id) - $($Card.Goal)`n" +
        "Status: Blocked (failure-blocked) - usage limit, retry as is`n" +
        "PRD section: $($Card.PrdSection)`n`n" +
        "## What failed, and why`n`n" +
        "Nothing in the card failed. The card run stopped because the Claude usage limit was reached (exit code $ExitCode). " +
        "The run's own output says so; see the output tail below.`n`n" +
        "## Attempts`n`n" +
        "1. The run was cut off by the usage limit before it finished.`n`n" +
        "## What was already tried - do not redo`n`n" +
        "- Nothing to avoid: the run did not reach a failure. Check git status and git log for any partial work it left.`n`n" +
        "## Files changed (uncommitted)`n`n" +
        "- Check git status: the run may have left partial, uncommitted work.`n`n" +
        "## Decisions made`n`n" +
        "- None recorded.`n`n" +
        "## Suspected cause`n`n" +
        "Usage limit. Not a card problem.`n`n" +
        "## Needed from the user`n`n" +
        "Wait until the limit resets (the output tail says when), then give the fix direction: retry as is.`n`n" +
        "## Next step`n`n" +
        "Retry as is: set the card to To do and re-run the loop after the limit resets.`n`n" +
        "## Run output (last 40 lines)`n`n" +
        "```````n$Tail`n```````n"
    Write-Utf8File -Path $HandoffFile -Text $note
}

# --- Preconditions: stop before any card if the setup is wrong. ---

if (-not (Test-Path $StateFile)) {
    Stop-WithMessage ".state.md is missing. Stop. Tell the user, offer to recreate it with approval, otherwise assume Waiting for scope."
}
if (-not (Test-Path $KanbanFile)) {
    Stop-WithMessage "current/kanban.md is missing. Stop. The state guard should have caught this."
}
if (-not (Test-Path $PrdFile)) {
    Stop-WithMessage "current/prd.md is missing. Stop. The state guard should have caught this."
}
if (-not (Test-Path $SkillFile)) {
    Stop-WithMessage ".claude/skills/implement-cards/SKILL.md is missing. Stop. A card run cannot read the skill it must follow."
}
if (-not (Test-Path $GodotExe)) {
    Stop-WithMessage "tools/godot/Godot_console.exe is missing. Stop. Tests cannot run without the Godot executable."
}
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Stop-WithMessage "The claude CLI is not on PATH. Stop. Card runs need it."
}

$stateText = Get-Content -Encoding UTF8 -Path $StateFile -Raw
if ($stateText -notmatch '(?m)^Current node:\s*Implement Cards\s*$') {
    Stop-WithMessage ".state.md does not say Current node: Implement Cards. Stop. The loop runs only in Implement Cards."
}
$scopeFile = ""
$milestoneFile = ""
if ($stateText -match '(?m)^Scope:\s*(.+?)\s*$') { $scopeFile = $Matches[1].Trim() }
if ($stateText -match '(?m)^Milestone:\s*(.+?)\s*$') { $milestoneFile = $Matches[1].Trim() }
if ($scopeFile -eq "" -or $scopeFile -eq "not yet picked" -or $milestoneFile -eq "" -or $milestoneFile -eq "not yet picked") {
    Stop-WithMessage ".state.md has no scope or milestone picked. Stop."
}
if (-not (Test-Path (Join-Path $RepoRoot "docs\scopes\$scopeFile"))) {
    Stop-WithMessage "The scope file docs/scopes/$scopeFile is missing. Stop. Files on disk win."
}
if (-not (Test-Path (Join-Path $RepoRoot "docs\milestones\$milestoneFile"))) {
    Stop-WithMessage "The milestone file docs/milestones/$milestoneFile is missing. Stop. Files on disk win."
}
$expectedBranch = $scopeFile -replace "\.md$", ""
$actualBranch = (git branch --show-current).Trim()
if ($actualBranch -ne $expectedBranch) {
    Stop-WithMessage "Not on the scope branch. Expected $expectedBranch, on $actualBranch. Stop."
}
if (-not (Test-Path $ArtifactsDir)) {
    New-Item -ItemType Directory -Path $ArtifactsDir | Out-Null
}

# --- Main loop: one fresh Sonnet session per card. ---

# Held for the whole loop; released in the finally block on every exit path
# (exit 0, Stop-WithMessage, an uncaught error). A killed process cannot run
# the finally block, which is what leaves a stale lock to be reported.
Enter-LoopLock
try {
while ($true) {
    # @() keeps a one-card kanban an array; PowerShell unrolls a single-item
    # return, and StrictMode throws on .Count of a bare object.
    $cards = @(Get-KanbanCards)
    if ($cards.Count -eq 0) {
        Stop-WithMessage "current/kanban.md has no cards. Stop. The kanban is malformed or empty."
    }
    $doneCount = @($cards | Where-Object { (Get-CardStatus $_) -eq "Done" }).Count
    $blockedCards = @($cards | Where-Object { (Get-CardStatus $_) -eq "Blocked" })
    $unknownCards = @($cards | Where-Object { (Get-CardStatus $_) -eq "Unknown" })
    if ($unknownCards.Count -gt 0) {
        $unknownIds = ($unknownCards | ForEach-Object { "$($_.Id) (Status: $($_.Status))" }) -join ", "
        Stop-WithMessage "Loop stopped: kanban has card(s) with an unknown Status: $unknownIds. Status must be To do, In progress, Done, or Blocked."
    }

    $nextCard = $null
    foreach ($card in $cards) {
        if ((Get-CardStatus $card) -ne "To do") { continue }
        if (Test-DependenciesDone -Card $card -Cards $cards) { $nextCard = $card; break }
    }

    if ($null -eq $nextCard) {
        if ($doneCount -eq $cards.Count) {
            Write-Host "Loop ended: all $($cards.Count) cards done. implement-cards hands off to User Review."
            exit 0
        }
        $blockedIds = ($blockedCards | ForEach-Object { $_.Id }) -join ", "
        Stop-WithMessage "Loop stopped: no unblocked cards left, but not all cards are done. Blocked: $blockedIds. Next: read current/handoff-note.md, decide the fix, then invoke /implement-cards in Claude Code."
    }

    # Build the card-run prompt: the card's fields, plus its handoff note if
    # a previous run failed on this card. The run reads the skill and follows
    # its Per-card process. The prompt loads only this card's PRD section.
    $handoffSection = ""
    if (Test-Path $HandoffFile) {
        $noteText = Get-Content -Encoding UTF8 -Path $HandoffFile -Raw
        if ($noteText -match [regex]::Escape($nextCard.Id)) {
            $handoffSection = "`nHandoff note for this card (a previous run failed on it - read it first, do not redo what it says was already tried):`n$noteText`n"
        }
    }
    # On a feedback pass, the Feedback lines are work. Left out on a first
    # pass, when the card has none. The prompt must not claim the Acceptance
    # is met: a Major update can rewrite a card's Acceptance and Tests after
    # its Feedback lines were written (card-07, scope-08), and a run told the
    # Acceptance is met would skip the new criteria.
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
Work the card. When it is done, print exactly one marker on its own line: CARD_DONE $($nextCard.Id).
If it fails, write the handoff note, mark the card Blocked in the kanban, and print exactly one marker on its own line: NEEDS_INTERVENTION.
"@

    Write-Host "Starting card $($nextCard.Id) - $($nextCard.Goal)"
    $headBefore = (git rev-parse HEAD).Trim()
    # Windows PowerShell 5.1 turns each stderr line of a native command into a
    # terminating NativeCommandError under the script-wide "Stop" preference
    # when stderr is redirected with 2>&1. Relax it inside this script block
    # only (child scope), so a CLI warning cannot kill the loop. The run's
    # result is still judged by its exit code and its marker below.
    # The prompt goes in on stdin, not as an argument: Windows PowerShell 5.1
    # does not escape a double quote inside a native argument, so a quote in a
    # Feedback line cut the prompt short there. Stdin is passed as is, in
    # UTF-8 ($OutputEncoding above), by every PowerShell version.
    $runLines = & {
        $ErrorActionPreference = "Continue"
        $prompt | claude -p --model sonnet --permission-mode acceptEdits --allowedTools "Read,Write,Edit,Glob,Grep,Bash,Skill" --output-format text 2>&1 |
            ForEach-Object { "$_" }
    }
    $exitCode = $LASTEXITCODE
    $output = $runLines -join "`n"

    if ($output -match '(?m)^NEEDS_INTERVENTION\s*$' -or $exitCode -ne 0) {
        Write-Host "Card $($nextCard.Id) needs intervention (exit code $exitCode)."
        if (-not (Test-Path $HandoffFile)) {
            Write-MinimalHandoffNote -Card $nextCard -ExitCode $exitCode -Output $output
        }
        $currentCards = Get-KanbanCards
        $currentCard = $currentCards | Where-Object { $_.Id -eq $nextCard.Id } | Select-Object -First 1
        $blockedReason = "Blocked (failure-blocked) - see current/handoff-note.md"
        $stopMessage = "Loop stopped: user intervention required. The failed card is Blocked in the kanban and the reason is in current/handoff-note.md. Next: read the note, decide the fix, then invoke /implement-cards in Claude Code."
        if (Test-UsageLimitOutput -Output $output) {
            $blockedReason = "Blocked (failure-blocked) - usage limit, retry as is - see current/handoff-note.md"
            $stopMessage = "Loop stopped: the Claude usage limit was reached during card $($nextCard.Id). The card did not fail. Next: after the limit resets, invoke /implement-cards and give the fix direction: retry as is."
        }
        if ($null -ne $currentCard -and (Get-CardStatus $currentCard) -ne "Blocked") {
            Set-CardStatus -CardId $nextCard.Id -NewStatus $blockedReason
        }
        Stop-WithMessage $stopMessage
    }
    if ($output -match '(?m)^CARD_DONE\s+(card-\S+)\s*$') {
        $doneId = $Matches[1]
        if ($doneId -ne $nextCard.Id) {
            Write-Host "Card run reported CARD_DONE $doneId, but the card attempted was $($nextCard.Id). Treating it as a failed run."
            if (-not (Test-Path $HandoffFile)) {
                Write-MinimalHandoffNote -Card $nextCard -ExitCode $exitCode -Output $output
            }
            Stop-WithMessage "Loop stopped: user intervention required. The run's marker did not match the card it was given."
        }
        $headAfter = (git rev-parse HEAD).Trim()
        $currentCards = Get-KanbanCards
        $currentCard = $currentCards | Where-Object { $_.Id -eq $nextCard.Id } | Select-Object -First 1
        if ($null -eq $currentCard -or (Get-CardStatus $currentCard) -ne "Done") {
            Stop-WithMessage "Loop stopped: user intervention required. The run reported CARD_DONE $($nextCard.Id), but the kanban does not show it Done."
        }
        if ($headAfter -eq $headBefore) {
            # The run marked the card Done without committing anything: the
            # card was not done. Block it with a note, so the kanban does not
            # show a wrong Done and implement-cards handles it like any failure.
            if (-not (Test-Path $HandoffFile)) {
                Write-NoCommitHandoffNote -Card $nextCard -Output $output
            }
            Set-CardStatus -CardId $nextCard.Id -NewStatus "Blocked (failure-blocked) - reported done with no commit - see current/handoff-note.md"
            Stop-WithMessage "Loop stopped: user intervention required. The run reported CARD_DONE $($nextCard.Id), but git log shows no new commit. The card is Blocked. Next: read current/handoff-note.md, decide the fix, then invoke /implement-cards in Claude Code."
        }
        Update-StateKanbanList -CardId $nextCard.Id
        if (Test-Path $HandoffFile) {
            $noteText = Get-Content -Encoding UTF8 -Path $HandoffFile -Raw
            if ($noteText -match [regex]::Escape($nextCard.Id)) {
                Remove-Item -Path $HandoffFile
            }
        }
        Write-Host "Card $($nextCard.Id) done, continuing to the next unblocked card."
        continue
    }

    Write-Host "Card run finished with no marker and exit code $exitCode."
    if (-not (Test-Path $HandoffFile)) {
        Write-MinimalHandoffNote -Card $nextCard -ExitCode $exitCode -Output $output
    }
    $currentCards = Get-KanbanCards
    $currentCard = $currentCards | Where-Object { $_.Id -eq $nextCard.Id } | Select-Object -First 1
    if ($null -ne $currentCard -and (Get-CardStatus $currentCard) -ne "Blocked") {
        Set-CardStatus -CardId $nextCard.Id -NewStatus "Blocked (failure-blocked) - see current/handoff-note.md"
    }
    Stop-WithMessage "Loop stopped: user intervention required. The run ended without reporting. Next: read current/handoff-note.md, decide the fix, then invoke /implement-cards in Claude Code."
}
} finally {
    Exit-LoopLock
}
