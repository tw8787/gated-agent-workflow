#Requires -Version 5.1
<#
.SYNOPSIS
    Runs one unattended Claude Code process and reports what happened.

.DESCRIPTION
    The one runner every unattended process goes through: a card run, a
    critic, a chain node, a release check step. The loop scripts call it; none of
    them starts a Claude process of its own. For every run it:

      - starts a fresh `claude -p` process (fresh context), with the prompt on
        stdin, the model, the allowed tools, and a turn cap;
      - marks the run unattended (CLAUDE_UNATTENDED=1), so the protection
        hooks block edits to the paths a run must never change;
      - keeps the computer awake while it runs;
      - streams the run's events and writes the step it is on to
        .loop-logs/status.json, for scripts/watch-loop.ps1;
      - waits out a usage limit and runs the same work again;
      - relaunches a run that was cut off (no marker, no usage limit, no turn
        cap) at most -MaxInterruptRetries times in a row;
      - records the run's turns, time, and outcome in .loop-logs/runs.csv.

    A run that reaches the turn cap is stuck, not interrupted: it is not
    relaunched, and the caller sends its work to the user.

    The caller decides what a finished run means. It passes -MarkerPattern,
    the regex of the markers a run prints when it reports (for example
    CARD_DONE <id> or NEEDS_INTERVENTION); a run whose output matches it
    reported, and the caller reads the marker.

.OUTPUTS
    A PSCustomObject:
      Outcome     Reported | TurnCap | Interrupted | UsageLimit
                  (Interrupted and UsageLimit only once the retries are spent)
      Output      the run's final text (the result, or the raw output on failure)
      RawOutput   the run's whole streamed output, for a handoff note
      Turns       turns used by the last attempt
      Attempts    how many processes were started
      WaitSeconds time spent waiting on usage limits and between retries,
                  which a caller timing the work leaves out

.EXAMPLE
    $run = & "$PSScriptRoot\run-claude.ps1" -RepoRoot $root -Prompt $prompt -Model sonnet `
        -Label "card-05-hp-bar" -Kind card -MarkerPattern '(?m)^(CARD_DONE \S+|NEEDS_INTERVENTION)\s*$'
#>
# AllowedTools and MaxTurns are read inside Invoke-ClaudeProcess's child
# scope, which the analyzer does not follow.
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', 'AllowedTools')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', 'MaxTurns')]
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$RepoRoot,
    [Parameter(Mandatory)][string]$Prompt,
    [Parameter(Mandatory)][ValidateSet("sonnet", "opus", "haiku")][string]$Model,
    [Parameter(Mandatory)][string]$Label,
    [Parameter(Mandatory)][ValidateSet("card", "critic", "chain", "release-check")][string]$Kind,
    [Parameter(Mandatory)][string]$MarkerPattern,
    [string]$AllowedTools = "Read,Write,Edit,Glob,Grep,Bash,Skill",
    [int]$MaxTurns = 100,
    [int]$MaxInterruptRetries = 2,
    [int]$MaxUsageLimitWaits = 6,
    [string]$RetryNotice = "An earlier run of this same work was cut off before it reported. Read git status and git diff first: the working tree may hold its partial work. Keep what is right, finish the rest, and report as asked."
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

# Claude prints UTF-8, and the prompt is sent as UTF-8 on stdin.
$utf8 = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $utf8 } catch { Write-Verbose "No console to set the output encoding on (a background job)." }
$OutputEncoding = $utf8
# Inherited by the run: Python on Windows otherwise writes files in the locale
# code page, and the protection hooks recognise an unattended run by this flag.
$env:PYTHONUTF8 = "1"
$env:CLAUDE_UNATTENDED = "1"

Enable-KeepAwake


function Get-StepDescription {
    <#
    .SYNOPSIS
        Turns a tool call into a short, human-readable step for the status view.
    #>
    param([Parameter(Mandatory)][pscustomobject]$ToolUse)
    $toolInput = $ToolUse.input
    $path = ""
    if ($toolInput.PSObject.Properties.Name -contains "file_path") {
        $path = ([string]$toolInput.file_path).Replace("\", "/") -replace "^.*?/my-game/", ""
    }
    switch ($ToolUse.name) {
        "Edit" { return "Editing $path" }
        "Write" { return "Writing $path" }
        "Read" { return "Reading $path" }
        "Grep" { return "Searching the code" }
        "Glob" { return "Finding files" }
        "Skill" { return "Following the $($toolInput.skill) skill" }
        "Bash" {
            $command = [string]$toolInput.command
            if ($command -match "gut_cmdln") {
                if ($command -match "-gtest=|-gunit_test_name=") { return "Running the card's tests" }
                return "Running the full suite"
            }
            if ($command -match "gdlint|gdformat") { return "Checking lint and format" }
            if ($command -match "\bgit\b") { return "Reading git" }
            return "Running a command"
        }
    }
    return "Using $($ToolUse.name)"
}


function Invoke-ClaudeProcess {
    <#
    .SYNOPSIS
        Starts one claude -p process and returns its result event and raw output.
    #>
    # $Text is used in the child scope below, which the analyzer does not follow.
    [Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', 'Text')]
    param([Parameter(Mandatory)][string]$Text)
    $result = $null
    $raw = New-Object System.Collections.Generic.List[string]
    # Claude takes its project, its settings, and its hooks from the working
    # directory, so every run starts in the repository root.
    Push-Location -LiteralPath $RepoRoot
    # Windows PowerShell 5.1 turns each stderr line of a native command into a
    # terminating error under "Stop" when stderr is redirected; relax it in
    # this child scope only, so a CLI warning cannot kill the loop.
    & {
        $ErrorActionPreference = "Continue"
        $Text | claude -p --model $Model --permission-mode acceptEdits --allowedTools $AllowedTools `
            --max-turns $MaxTurns --output-format stream-json --verbose 2>&1 |
            ForEach-Object {
                $line = "$_"
                $raw.Add($line)
                if (-not $line.StartsWith("{")) { return }
                try { $streamEvent = $line | ConvertFrom-Json } catch { return }
                if ($streamEvent.type -eq "result") {
                    $script:lastResult = $streamEvent
                } elseif ($streamEvent.type -eq "assistant") {
                    foreach ($block in @($streamEvent.message.content)) {
                        if ($block.type -eq "tool_use") {
                            Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = (Get-StepDescription -ToolUse $block) }
                        }
                    }
                }
            }
    }
    Pop-Location
    $result = $script:lastResult
    $script:lastResult = $null
    return [pscustomobject]@{ Result = $result; Raw = ($raw -join "`n"); ExitCode = $LASTEXITCODE }
}


$script:lastResult = $null
$attempts = 0
$interruptRetries = 0
$usageWaits = 0
$waitSeconds = 0.0
$text = $Prompt

while ($true) {
    $attempts++
    $started = Get-Date
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{
        run_label = $Label; run_kind = $Kind; run_model = $Model
        run_started = $started.ToString("s"); run_attempt = $attempts; step = "Starting"
    }
    $process = Invoke-ClaudeProcess -Text $text
    $duration = ((Get-Date) - $started).TotalSeconds

    $turns = 0
    $finalText = $process.Raw
    $terminalReason = ""
    if ($null -ne $process.Result) {
        $turns = [int]$process.Result.num_turns
        $terminalReason = [string]$process.Result.terminal_reason
        if ($process.Result.PSObject.Properties.Name -contains "result" -and $process.Result.result) {
            $finalText = [string]$process.Result.result
        }
    }

    if ($finalText -match $MarkerPattern) { $outcome = "Reported" }
    elseif ($terminalReason -eq "max_turns") { $outcome = "TurnCap" }
    elseif (Test-UsageLimitText -Text $process.Raw) { $outcome = "UsageLimit" }
    else { $outcome = "Interrupted" }

    Add-RunLogEntry -RepoRoot $RepoRoot -Label $Label -Kind $Kind -Model $Model -Outcome $outcome `
        -Turns $turns -DurationSeconds $duration

    if ($outcome -eq "UsageLimit") {
        $usageWaits++
        if ($usageWaits -gt $MaxUsageLimitWaits) { break }
        $seconds = Get-UsageWaitSeconds -Text $process.Raw
        $resume = (Get-Date).AddSeconds($seconds).ToString("HH:mm")
        Write-LoopLine "$Label hit the usage limit; waiting until about $resume, then running it again."
        Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Waiting for the usage limit to reset (about $resume)" }
        Start-Sleep -Seconds $seconds
        $waitSeconds += $seconds
        $text = "$Prompt`n`n$RetryNotice"
        continue
    }
    if ($outcome -eq "Interrupted" -and $interruptRetries -lt $MaxInterruptRetries) {
        $interruptRetries++
        Write-LoopLine "$Label ended without reporting (exit code $($process.ExitCode)); running it again ($interruptRetries of $MaxInterruptRetries)."
        Start-Sleep -Seconds 30
        $waitSeconds += 30
        $text = "$Prompt`n`n$RetryNotice"
        continue
    }
    break
}

Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Finished: $outcome" }
return [pscustomobject]@{
    Outcome = $outcome
    Output = $finalText
    RawOutput = $process.Raw
    Turns = $turns
    Attempts = $attempts
    WaitSeconds = $waitSeconds
}
