#Requires -Version 5.1
<#
.SYNOPSIS
    The release check loop: runs the looks, their fixes, and the scripted checks.

.DESCRIPTION
    The release-check skill launches it in the background. Stateless by
    design: every time round, the next step is derived from disk, so a first
    launch, a crash, a closed session, and a usage limit all resume the same
    way. A step that was cut off is simply the next step again.

    The state is current/release-check/plan.md, one line per look
    ("- [x] docs looked - [ ] fixed"), and one findings file per look. For the
    first line that is not finished:

      not looked                        -> look        (Opus, read-only)
      looked, a finding blocked         -> stop for the user
      looked, a finding open            -> fix         (Sonnet, commits)
      looked, nothing open              -> ticked fixed here

    When every look is fixed:

      checks.md Passed for this commit  -> READY (exit 0)
      fewer than 3 failed rounds        -> the scripted checks, run here; a
                                           failure gets a checks-fix (Sonnet)
      3 failed rounds                   -> stop for the user

    The scripted checks use no Claude: gdformat and gdlint on every script,
    leftovers (print, finished TODOs, unreferenced resources, orphaned uid
    files), the full suite at 60, 30, and 144 frames per second, and the full
    suite in a clean clone, with the same test count in all four.

    A hunt gets a fresh clone to break things in, under the temp folder, so
    no break ever touches the repository. The clean-clone check uses the same
    place. The clone is deleted when the loop ends.

    Every run goes through scripts/run-claude.ps1 and prints one marker,
    RELEASE_STEP_DONE <step-id> or NEEDS_INTERVENTION. DONE is a claim: the
    loop checks that the branch is the same, the tree is clean, a look made no
    commit, and the step shows as done on disk. After a fix it pushes the
    milestone branch as a backup; a failed push is a warning.

    The last line printed is "LOOP_RESULT: <ready | intervention>". Exit
    codes: 0 = ready for the user's yes, 1 = the user is needed, with the
    reason in current/release-check/handoff-note.md.

.PARAMETER RepoRoot
    The repository root. Defaults to the current directory.

.PARAMETER DryRun
    Prints the next step and exits. Takes no lock, runs and changes nothing.

.PARAMETER NoWatch
    Does not open the watch window.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = (Get-Location).Path,
    [switch]$DryRun,
    [switch]$NoWatch
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

$StateFile = Join-Path $RepoRoot ".state.md"
$CheckDir = Join-Path $RepoRoot "current\release-check"
$PlanFile = Join-Path $CheckDir "plan.md"
$ChecksFile = Join-Path $CheckDir "checks.md"
$HandoffFile = Join-Path $CheckDir "handoff-note.md"
$LockFile = Join-Path $RepoRoot "current\loop.lock"
$ArtifactsDir = Join-Path $RepoRoot "artifacts"
$GodotExe = Join-Path $RepoRoot "tools\godot\Godot_console.exe"
$Runner = Join-Path $PSScriptRoot "run-claude.ps1"
$Publisher = Join-Path $PSScriptRoot "git-publish.ps1"
$CloneDir = Join-Path ([System.IO.Path]::GetTempPath()) "release-check-copy"
$GameFolders = @("characters", "monsters", "projectiles", "rooms", "ui", "systems", "gear")
$StepMarkerPattern = '(?m)^(RELEASE_STEP_DONE\s+\S+|NEEDS_INTERVENTION)\s*$'
$StepRunMarker = "Release check step run:"
$CardRunMarker = "follow its Per-card process for one card"
$MaxCheckRounds = 3
$SuiteTimeoutSeconds = 600

# This script is ASCII only: Windows PowerShell 5.1 reads a .ps1 without a
# byte order mark as Windows-1252. Every file it writes is UTF-8.
$utf8 = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $utf8 } catch { Write-Verbose "No console to set the output encoding on (a background job)." }
$OutputEncoding = $utf8
$env:PYTHONUTF8 = "1"


function Stop-Loop {
    # Ends the loop and tells the user. Code 0 = ready, 1 = intervention.
    param([Parameter(Mandatory)][int]$Code, [Parameter(Mandatory)][string]$Message)
    Write-Host $Message
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ node = "Release check"; state = "stopped"; needs_user = $Message; step = "" }
    Show-LoopNotification -Title "My Game: the release check needs attention" -Message $Message
    Write-Host "LOOP_RESULT: $(if ($Code -eq 0) { 'ready' } else { 'intervention' })"
    exit $Code
}

function Invoke-Native {
    <#
    .SYNOPSIS
        Runs a native command and returns its exit code and output lines.

    .DESCRIPTION
        Windows PowerShell 5.1 turns a native command's stderr into a
        terminating error under "Stop", so the preference is relaxed here.
    #>
    param([Parameter(Mandatory)][scriptblock]$Command)
    $ErrorActionPreference = "Continue"
    $lines = @(& $Command 2>&1 | ForEach-Object { "$_" })
    return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Lines = $lines }
}

function Get-TreeStatus {
    return ((Invoke-Native { git status --porcelain }).Lines -join "`n").Trim()
}

function Get-Head {
    return ((Invoke-Native { git rev-parse HEAD }).Lines -join "").Trim()
}


# --- The lock ---

function Get-LockProcessId {
    if ((Read-Utf8File -Path $LockFile) -match '(?m)^pid=(\d+)') { return [int]$Matches[1] }
    return 0
}

function Test-LoopProcessAlive {
    param([int]$ProcessId)
    if ($ProcessId -le 0) { return $false }
    $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    return ($null -ne $process -and $process.ProcessName -in @("powershell", "pwsh"))
}

function Get-OrphanedRuns {
    # Runs still alive after their loop died: killing a loop does not kill
    # its claude process, which keeps working on its own. The prompt goes in
    # on stdin, so the process is known by the runner's own arguments.
    return @(Get-CimInstance -ClassName Win32_Process -ErrorAction SilentlyContinue |
        Where-Object {
            $null -ne $_.CommandLine -and $_.ProcessId -ne $PID -and (
                $_.CommandLine.Contains($StepRunMarker) -or $_.CommandLine.Contains($CardRunMarker) -or
                ($_.Name -eq "claude.exe" -and $_.CommandLine -match '\s-p\s' -and $_.CommandLine -match '--max-turns'))
        })
}

function Enter-LoopLock {
    # A live loop is a stop. A dead loop's lock is cleared: the state is on disk.
    if (Test-Path $LockFile) {
        $lockPid = Get-LockProcessId
        if (Test-LoopProcessAlive -ProcessId $lockPid) {
            Stop-Loop -Code 1 -Message "Loop not started: another loop is running (PID $lockPid, current/loop.lock)."
        }
        Write-Host "Clearing a stale lock (PID $lockPid is not running)."
        Remove-Item -Path $LockFile -Force
    }
    try {
        $stream = [System.IO.File]::Open($LockFile, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
        $writer = New-Object System.IO.StreamWriter($stream)
        $writer.Write("pid=$PID`nstarted=$(Get-Date -Format s)`nloop=release-check`n")
        $writer.Close()
    } catch {
        Stop-Loop -Code 1 -Message "Loop not started: another loop took current/loop.lock first."
    }
    for ($waited = 0; @(Get-OrphanedRuns).Count -gt 0; $waited++) {
        if ($waited -eq 0) { Write-Host "A run left by a dead loop is still working. Waiting for it to finish." }
        if ($waited -ge 240) {
            Exit-LoopLock
            Stop-Loop -Code 1 -Message "A run left by a dead loop has been working for over 2 hours. End it, then invoke /release-check."
        }
        Start-Sleep -Seconds 30
    }
}

function Exit-LoopLock {
    if ((Test-Path $LockFile) -and (Get-LockProcessId) -eq $PID) { Remove-Item -Path $LockFile }
}


# --- The state on disk ---

function Get-Looks {
    # The look lines of plan.md, in order.
    $text = Read-Utf8File -Path $PlanFile
    return @([regex]::Matches($text, '(?m)^- \[([ xX])\] ([a-z0-9-]+) looked[^\[\r\n]*\[([ xX])\] fixed[ \t]*(?:\S+[ \t]+(.*?))?[ \t]*\r?$') | ForEach-Object {
        [pscustomobject]@{
            Name = $_.Groups[2].Value
            Looked = ($_.Groups[1].Value -ne " ")
            Fixed = ($_.Groups[3].Value -ne " ")
            Systems = $_.Groups[4].Value
        }
    })
}

function Get-FindingStatuses {
    # The last "Status:" word of every finding in a look's file.
    param([Parameter(Mandatory)][string]$Look)
    $text = Read-Utf8File -Path (Join-Path $CheckDir "$Look.md")
    return @([regex]::Matches($text, '(?ms)^- F\d+ .*?(?=^- |^#|\z)') | ForEach-Object {
        $statuses = @([regex]::Matches($_.Value, 'Status:[ \t]*([a-z]+)'))
        if ($statuses.Count -gt 0) { $statuses[-1].Groups[1].Value } else { "open" }
    })
}

function Get-ChecksState {
    # checks.md as an object: Missing, Passed, Failed, or Retry (a fix ran).
    # Rounds counts the failed rounds in a row.
    $text = Read-Utf8File -Path $ChecksFile
    $state = [pscustomobject]@{ Status = "Missing"; Commit = ""; Rounds = 0 }
    if ($text -match '(?m)^Status:\s*(\w+)') { $state.Status = $Matches[1] }
    if ($text -match '(?m)^Commit:\s*([0-9a-f]+)') { $state.Commit = $Matches[1] }
    if ($text -match '(?m)^Failed rounds:\s*(\d+)') { $state.Rounds = [int]$Matches[1] }
    return $state
}

function Get-NextStep {
    # Kind: look, fix, tick, checks, checks-fix, ready, broken.
    $looks = @(Get-Looks)
    if ($looks.Count -eq 0) {
        return [pscustomobject]@{ Kind = "broken"; Look = ""; Id = "broken"; Systems = ""; Detail = "plan.md lists no looks in the template's shape." }
    }
    foreach ($look in $looks) {
        if ($look.Looked -and $look.Fixed) { continue }
        $step = [pscustomobject]@{ Kind = "look"; Look = $look.Name; Id = "$($look.Name)-look"; Systems = $look.Systems; Detail = "" }
        if (-not $look.Looked) { return $step }
        $statuses = @(Get-FindingStatuses -Look $look.Name)
        if ($statuses -contains "blocked") {
            $step.Kind = "broken"; $step.Id = "$($look.Name)-fix"
            $step.Detail = "a finding in $($look.Name).md is blocked."
        } elseif ($statuses -contains "open") {
            $step.Kind = "fix"; $step.Id = "$($look.Name)-fix"
        } else {
            $step.Kind = "tick"; $step.Id = "$($look.Name)-tick"
        }
        return $step
    }
    $checks = Get-ChecksState
    $sameCommit = ($checks.Commit -eq (Get-Head))
    $kind = "checks"
    if ($checks.Status -eq "Passed" -and $sameCommit) { $kind = "ready" }
    elseif ($checks.Status -eq "Failed" -and $sameCommit -and $checks.Rounds -ge $MaxCheckRounds -and (Get-Handoff -StepId "checks-fix") -notmatch '(?ms)^## Fix direction from the user\s*\S') { $kind = "broken" }
    elseif ($checks.Status -eq "Failed" -and $sameCommit) { $kind = "checks-fix" }
    return [pscustomobject]@{ Kind = $kind; Look = ""; Id = $kind; Systems = ""; Detail = "the scripted checks failed $($checks.Rounds) times; see current/release-check/checks.md." }
}

function Set-LookFixed {
    # Ticks a look's fix: it has no open finding left.
    param([Parameter(Mandatory)][string]$Look)
    $text = Read-Utf8File -Path $PlanFile
    $pattern = '(?m)^(- \[[xX]\] ' + [regex]::Escape($Look) + ' looked[^\[\r\n]*\[) (\] fixed)'
    Write-Utf8File -Path $PlanFile -Text ([regex]$pattern).Replace($text, '${1}x${2}', 1)
}

function Get-Handoff {
    # The handoff note, when it belongs to the step.
    param([Parameter(Mandatory)][string]$StepId)
    $note = Read-Utf8File -Path $HandoffFile
    if ($note -match ("(?m)^# Handoff note \S+ " + [regex]::Escape($StepId) + "\s*$")) { return $note }
    return ""
}

function Write-Handoff {
    # The loop's own note, when a run did not write one.
    param([Parameter(Mandatory)][string]$StepId, [Parameter(Mandatory)][string]$Reason, [string]$Detail = "")
    Write-Utf8File -Path $HandoffFile -Text ("# Handoff note - $StepId`n`nStatus: Blocked - $Reason`n`n" +
        "## What failed, and what was tried`n`n$Reason. Written by the loop, from what it saw.`n`n$Detail`n`n" +
        "## Needed from the user`n`nA fix direction for this step, or 'retry as is'.`n`n## Fix direction from the user`n")
}


# --- The scripted checks ---

function Remove-Clone {
    # Deletes the loop's own clone. Git marks its object files read-only.
    if (Test-Path -LiteralPath $CloneDir) { Remove-Item -LiteralPath $CloneDir -Recurse -Force }
}

function New-Clone {
    # A fresh clone of this commit, imported and ready to run. Returns "" or the problem.
    Remove-Clone
    $clone = Invoke-Native { git clone --quiet --no-hardlinks $RepoRoot $CloneDir }
    if ($clone.ExitCode -ne 0) { return "git clone failed: $($clone.Lines -join ' ')" }
    New-Item -ItemType Directory -Path (Join-Path $CloneDir "artifacts") -Force | Out-Null
    $import = Invoke-Native { & $GodotExe --headless --import --path $CloneDir }
    if ($import.ExitCode -ne 0) { return "Godot could not import the clean clone (exit code $($import.ExitCode))." }
    return ""
}

function Invoke-Suite {
    # Runs the full suite. Returns Tests and Problem ("" when green).
    param([Parameter(Mandatory)][string]$ProjectPath, [Parameter(Mandatory)][int]$FramesPerSecond, [Parameter(Mandatory)][string]$Name)
    $junit = Join-Path $ArtifactsDir "release-$Name.xml"
    $log = Join-Path $ArtifactsDir "release-$Name.log"
    if (Test-Path $junit) { Remove-Item $junit }
    $arguments = @("--headless", "--fixed-fps", "$FramesPerSecond", "--path", "`"$ProjectPath`"", "-s", "addons/gut/gut_cmdln.gd",
        "-gconfig=", "-gdir=res://tests", "-ginclude_subdirs", "`"-gjunit_xml_file=$junit`"", "-gexit")
    $process = Start-Process -FilePath $GodotExe -ArgumentList $arguments -NoNewWindow -PassThru `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    if (-not $process.WaitForExit($SuiteTimeoutSeconds * 1000)) {
        $process.Kill()
        return [pscustomobject]@{ Tests = 0; Problem = "did not finish in $SuiteTimeoutSeconds s" }
    }
    if (-not (Test-Path $junit)) { return [pscustomobject]@{ Tests = 0; Problem = "wrote no results; see artifacts/release-$Name.log" } }
    [xml]$results = Read-Utf8File -Path $junit
    $tests = 0
    $failed = @()
    foreach ($suite in $results.SelectNodes("//testsuite")) {
        $tests += [int]$suite.tests
        foreach ($case in $suite.SelectNodes("testcase[failure]")) { $failed += "$($suite.name) :: $($case.name)" }
    }
    $problem = ""
    if ($tests -eq 0) { $problem = "ran zero tests" }
    elseif ($failed.Count -gt 0) { $problem = "failed: " + ($failed -join "; ") }
    return [pscustomobject]@{ Tests = $tests; Problem = $problem }
}

function Get-LeftoverProblems {
    # What a finished milestone must not hold.
    $problems = @()
    $prints = (Invoke-Native { git grep -nE '(^|[^A-Za-z0-9_.])print\(|TODO\(scope-' -- $GameFolders tests }).Lines
    if ($prints.Count -gt 0) { $problems += "debug print or finished TODO: $($prints -join '; ')" }
    $files = (Invoke-Native { git ls-files }).Lines
    $known = New-Object 'System.Collections.Generic.HashSet[string]' (, [string[]]$files)
    foreach ($file in $files) {
        if ($file -match '^addons/') { continue }
        if ($file -match '\.uid$' -and -not $known.Contains(($file -replace '\.uid$', ''))) { $problems += "uid file with no source: $file" }
        if ($file -match '\.(tres|tscn)$' -and $file -match ('^(' + ($GameFolders -join '|') + ')/')) {
            $leaf = Split-Path $file -Leaf
            $users = @((Invoke-Native { git grep -lF $leaf -- "*.gd" "*.tscn" "*.tres" project.godot }).Lines | Where-Object { $_ -ne $file })
            if ($users.Count -eq 0) { $problems += "resource nothing uses: $file" }
        }
    }
    return $problems
}

function Invoke-ScriptedChecks {
    # Runs every check, writes checks.md, and returns true when all passed.
    $head = Get-Head
    $problems = @()
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ node = "Release check"; state = "running"; needs_user = ""; current = "scripted checks"; step = "Checking lint and leftovers" }
    Write-LoopLine "scripted checks started"
    $scripts = @((Invoke-Native { git ls-files "*.gd" }).Lines | Where-Object { $_ -notmatch '^addons/' })
    $format = Invoke-Native { gdformat --check $scripts }
    if ($format.ExitCode -ne 0) { $problems += "gdformat: $(($format.Lines | Select-Object -First 10) -join '; ')" }
    $lint = Invoke-Native { gdlint $scripts }
    if ($lint.ExitCode -ne 0) { $problems += "gdlint: $(($lint.Lines | Select-Object -First 10) -join '; ')" }
    $problems += @(Get-LeftoverProblems)

    # A checkout Godot has never opened has no class cache, and no test loads.
    $import = Invoke-Native { & $GodotExe --headless --import --path $RepoRoot }
    if ($import.ExitCode -ne 0) { $problems += "Godot could not import the project (exit code $($import.ExitCode))" }
    $counts = @{}
    foreach ($rate in @(60, 30, 144)) {
        Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Running the full suite at $rate frames per second" }
        $suite = Invoke-Suite -ProjectPath $RepoRoot -FramesPerSecond $rate -Name "fps$rate"
        $counts["$rate frames per second"] = $suite.Tests
        if ($suite.Problem -ne "") { $problems += "the suite at $rate frames per second $($suite.Problem)" }
    }
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Running the full suite in a clean clone" }
    $cloneProblem = New-Clone
    if ($cloneProblem -ne "") { $problems += $cloneProblem }
    else {
        $suite = Invoke-Suite -ProjectPath $CloneDir -FramesPerSecond 60 -Name "clone"
        $counts["clean clone"] = $suite.Tests
        if ($suite.Problem -ne "") { $problems += "the suite in a clean clone $($suite.Problem)" }
    }
    if (@($counts.Values | Select-Object -Unique).Count -gt 1) {
        $problems += "the test counts differ: " + (($counts.Keys | Sort-Object | ForEach-Object { "$_ $($counts[$_])" }) -join ", ")
    }
    if ((Get-TreeStatus) -ne "") { $problems += "the checks left changes in the tree: $(Get-TreeStatus)" }

    $passed = ($problems.Count -eq 0)
    $rounds = if ($passed) { 0 } else { (Get-ChecksState).Rounds + 1 }
    $body = if ($passed) { "Lint, leftovers, the suite at 60, 30, and 144 frames per second, and a clean clone: all clean." }
    else { ($problems | ForEach-Object { "- $_" }) -join "`n" }
    Write-Utf8File -Path $ChecksFile -Text ("# Scripted checks`n`nStatus: $(if ($passed) { 'Passed' } else { 'Failed' })`n" +
        "Commit: $head`nTests: $($counts['60 frames per second'])`nFailed rounds: $rounds`n`n$body`n")
    Write-LoopLine "scripted checks $(if ($passed) { "passed, $($counts['60 frames per second']) tests" } else { "failed: $($problems.Count) problems" })"
}


# --- The step run ---

function Get-StepInstruction {
    param([Parameter(Mandatory)][pscustomobject]$Step)
    if ($Step.Kind -eq "checks-fix") {
        return "Fix what failed in current/release-check/checks.md, following 'checks-fix' in the section 'A fix'. Do not edit checks.md: the loop runs the checks again."
    }
    if ($Step.Kind -eq "fix") {
        return "Fix the open findings in current/release-check/$($Step.Look).md, following the section 'A fix'. When none is open, tick the look fixed in current/release-check/plan.md."
    }
    $text = "Do the look '$($Step.Look)', following the section 'A look'. Write current/release-check/$($Step.Look).md (if it exists, an earlier run was cut off: go on from it), then tick the look looked in current/release-check/plan.md."
    if ($Step.Look -like "hunt-*") {
        $copy = $CloneDir.Replace("\", "/")
        $godot = $GodotExe.Replace("\", "/")
        $text += "`nSystems to hunt in: $($Step.Systems)`nThe copy to experiment in and break: $copy`nIts full suite: `"$godot`" --headless --fixed-fps 60 --path `"$copy`" -s addons/gut/gut_cmdln.gd -gdir=res://tests -gexit"
    }
    return $text
}

function Invoke-Step {
    # Runs one step and checks its claim. Returns only when the step is done.
    param([Parameter(Mandatory)][pscustomobject]$Step)
    $model = if ($Step.Kind -eq "look") { "opus" } else { "sonnet" }
    if ($Step.Look -like "hunt-*" -and $Step.Kind -eq "look") {
        $cloneProblem = New-Clone
        if ($cloneProblem -ne "") {
            Write-Handoff -StepId $Step.Id -Reason $cloneProblem
            Stop-Loop -Code 1 -Message "The release check stopped: $cloneProblem"
        }
    }
    $notice = ""
    $tree = Get-TreeStatus
    if ($tree -ne "") {
        $notice = "`nThe working tree has uncommitted changes, most likely partial work from a cut-off run of this step. Read git status and git diff first, then finish or redo it. If the changes do not belong to this step, stop with NEEDS_INTERVENTION and name them.`n$tree`n"
    }
    $handoff = Get-Handoff -StepId $Step.Id
    if ($handoff -ne "") { $notice += "`nAn earlier run stopped on this step. Follow the fix direction, and do not redo what was tried:`n$handoff`n" }
    $prompt = @"
$StepRunMarker read .claude/skills/release-check/SKILL.md and do exactly one step, as its section 'A step run' describes.

Step: $($Step.Id)
$(Get-StepInstruction -Step $Step)
$notice
When the step is done and written to disk, print exactly one marker on its own line: RELEASE_STEP_DONE $($Step.Id)
If it cannot be done, write current/release-check/handoff-note.md from the skill's template and print exactly one marker on its own line: NEEDS_INTERVENTION
"@
    Write-LoopLine "$($Step.Id) started ($model)"
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ node = "Release check"; state = "running"; needs_user = ""; current = $Step.Id }
    $headBefore = Get-Head
    $run = & $Runner -RepoRoot $RepoRoot -Prompt $prompt -Model $model -Label $Step.Id -Kind "release-check" -MarkerPattern $StepMarkerPattern

    $reason = ""
    if ($run.Output -match '(?m)^NEEDS_INTERVENTION\s*$') { $reason = "the step asked for the user" }
    elseif ($run.Output -notmatch ('(?m)^RELEASE_STEP_DONE\s+' + [regex]::Escape($Step.Id) + '\s*$')) {
        $reason = switch ($run.Outcome) {
            "TurnCap" { "the run reached the turn cap: it is stuck, so it is not run again" }
            "UsageLimit" { "the usage limit stopped the run again and again" }
            default { "the run ended without reporting this step" }
        }
    }
    elseif (((Invoke-Native { git branch --show-current }).Lines -join "").Trim() -ne $MilestoneBranch) { $reason = "the run left the milestone branch" }
    elseif ((Get-TreeStatus) -ne "") { $reason = "the run reported done but left uncommitted changes" }
    elseif ($Step.Kind -eq "look" -and (Get-Head) -ne $headBefore) { $reason = "a look made a commit; looks are read-only" }
    elseif ($Step.Kind -ne "checks-fix" -and (Get-NextStep).Id -eq $Step.Id) { $reason = "the run reported done but the files on disk do not show it" }
    if ($reason -ne "") {
        $handoffNow = Get-Handoff -StepId $Step.Id
        if ($handoffNow -eq "" -or $handoffNow -eq $handoff) {
            Write-Handoff -StepId $Step.Id -Reason $reason -Detail ((($run.RawOutput -split "`n") | Select-Object -Last 5) -join "`n")
        }
        Stop-Loop -Code 1 -Message "The release check stopped at $($Step.Id): $reason. Next: invoke /release-check."
    }

    if ($handoff -ne "" -and (Test-Path $HandoffFile)) { Remove-Item -Path $HandoffFile }
    if ((Get-Head) -ne $headBefore) {
        $push = Invoke-Native { powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Publisher push $MilestoneBranch }
        if ($push.ExitCode -ne 0) { Write-Host "Warning: pushing $MilestoneBranch failed. The commits are safe locally; the next fix pushes again." }
    }
    if ($Step.Kind -eq "checks-fix") {
        # The checks run again even when the fix needed no commit.
        Write-Utf8File -Path $ChecksFile -Text ((Read-Utf8File -Path $ChecksFile) -replace '(?m)^Status: Failed', 'Status: Retry')
    }
    Write-LoopLine "$($Step.Id) done"
}


# --- Preconditions ---

Set-Location -LiteralPath $RepoRoot
if (-not (Test-Path $StateFile)) { Stop-Loop -Code 1 -Message ".state.md is missing." }
if (-not (Test-Path $PlanFile)) { Stop-Loop -Code 1 -Message "current/release-check/plan.md is missing: invoke /release-check, which writes it." }
if (-not (Test-Path $GodotExe)) { Stop-Loop -Code 1 -Message "tools/godot/Godot_console.exe is missing." }
$stateText = Read-Utf8File -Path $StateFile
# Where the release check may run is in the state rules, never here.
try { $allowedNodes = @(Get-LoopNode -RepoRoot $RepoRoot -Loop "release-check") }
catch { Stop-Loop -Code 1 -Message $_.Exception.Message }
$currentNode = if ($stateText -match '(?m)^Current node:\s*(.+?)\s*$') { $Matches[1] } else { "" }
if (-not ($allowedNodes -contains $currentNode)) { Stop-Loop -Code 1 -Message "Current node is '$currentNode'. The state rules let the release check run only at: $($allowedNodes -join ', ')." }
$MilestoneBranch = if ($stateText -match '(?m)^Milestone:\s*(\S+)\.md\s*$') { $Matches[1] } else { "" }
$branch = ((Invoke-Native { git branch --show-current }).Lines -join "").Trim()
if ($MilestoneBranch -eq "" -or $branch -ne $MilestoneBranch) { Stop-Loop -Code 1 -Message "Not on the milestone branch: expected '$MilestoneBranch', on '$branch'." }

if ($DryRun) {
    $next = Get-NextStep
    Write-Host "Next step: $($next.Id)$(if ($next.Kind -eq 'broken') { " - $($next.Detail)" })"
    exit 0
}
foreach ($tool in @("claude", "gdformat", "gdlint")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Stop-Loop -Code 1 -Message "$tool is not on PATH." }
}
if (-not (Test-Path $ArtifactsDir)) { New-Item -ItemType Directory -Path $ArtifactsDir | Out-Null }


# --- Main loop ---

Enable-KeepAwake
if (-not $NoWatch) { Open-LoopWatcher -RepoRoot $RepoRoot }
Enter-LoopLock
Update-LoopStatus -RepoRoot $RepoRoot -Reset -Fields @{ node = "Release check"; state = "running"; needs_user = "" }
try {
    while ($true) {
        $step = Get-NextStep
        # if, not switch: inside a switch, continue applies to the switch.
        if ($step.Kind -eq "ready") { Stop-Loop -Code 0 -Message "The release check is done. Next: the release question, in the session that launched it, or /release-check." }
        if ($step.Kind -eq "broken") {
            if ((Read-Utf8File -Path $HandoffFile) -eq "") {
                $stepId = if ($step.Id -eq "broken") { "checks-fix" } else { $step.Id }
                Write-Handoff -StepId $stepId -Reason $step.Detail
            }
            Stop-Loop -Code 1 -Message "The release check stopped: $($step.Detail) Next: invoke /release-check."
        }
        if ($step.Kind -eq "tick") { Set-LookFixed -Look $step.Look; continue }
        if ($step.Kind -eq "checks") { Invoke-ScriptedChecks; continue }
        Invoke-Step -Step $step
    }
} finally {
    Exit-LoopLock
    try { Remove-Clone } catch { Write-Host "Warning: could not delete the clone at $CloneDir." }
}
