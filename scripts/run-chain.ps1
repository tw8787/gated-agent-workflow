#Requires -Version 5.1
<#
.SYNOPSIS
    The chain: runs the cycle's nodes one after another, stopping only at a user gate.

.DESCRIPTION
    From the PRD to the end of Verify Documentation, the chain runs each node
    itself and stops only where the user is needed. Stateless by design: every
    time round it derives the next node from .state.md and the files on disk,
    never from memory, so a first launch, a crash, a closed session, a
    shutdown, and a usage limit all resume the same way.

    Node (Current node)    What the chain does
    -------------------    ----------------------------------------------------
    Planning Session       With a PRD on disk: the PRD critic loop, round by
                           round, until a round is clean or 3 rounds have run.
                           Then GATE prd: the user reads the PRD.
    Kanban                 Runs create-kanban (it moves the state to Implement Cards).
    Implement Cards        Runs the agentic loop. All cards Done: moves the
                           state to User Review. A Blocked card: STOP.
    User Review            The Post-Implementation critic loop, with the agentic
                           loop building its fix cards between rounds. Then
                           GATE review: the user playtests and reviews.
    Verify Documentation   Runs verify-documentation, then the Documentation
                           critic loop with its fix cards. Then moves the state
                           to Delete PRD + Kanban: DONE, the user invokes
                           finish-scope.
    anything else          Nothing to run: STOP.

    The gates, and only these: the user reads the PRD (and approves it, or
    changes it, which gets one more critic round); User Review; a critic
    finding that needs the user's call; a Blocked card; the end of Verify
    Documentation. The user's answer at a gate is recorded by the skill the
    user is in, which moves the state and launches the chain again.

    A critic loop's progress lives in current/critic/<loop>/: the triage
    files count the rounds, and a "done" file marks a finished loop. Every
    Claude process runs through scripts/run-claude.ps1.

    The last line printed is "CHAIN_RESULT: <gate prd | gate review | gate
    calls <loop> | done | intervention>". Exit codes: 0 = done, 2 = a gate,
    1 = intervention.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = (Get-Location).Path
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

$StateFile = Join-Path $RepoRoot ".state.md"
$PrdFile = Join-Path $RepoRoot "current\prd.md"
$KanbanFile = Join-Path $RepoRoot "current\kanban.md"
$CriticRoot = Join-Path $RepoRoot "current\critic"
$Runner = Join-Path $PSScriptRoot "run-claude.ps1"
$NodeMarkerPattern = '(?m)^(NODE_DONE|NEEDS_INTERVENTION)\s*$'

Enable-KeepAwake


function Stop-Chain {
    # Ends the chain at a gate, at the end, or for an intervention, and tells the user.
    param([Parameter(Mandatory)][string]$Result, [Parameter(Mandatory)][string]$Message, [int]$Code = 2)
    Write-Host $Message
    $needsYou = if ($Code -eq 0) { "Scope ready to close: invoke /finish-scope." } else { $Message }
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ state = $(if ($Code -eq 2) { "waiting for you" } else { "stopped" }); needs_you = $needsYou; step = "" }
    Show-LoopNotification -Title "My Game: the chain needs you" -Message $Message
    Write-Host "CHAIN_RESULT: $Result"
    exit $Code
}

function Get-CurrentNode {
    $text = Read-Utf8File -Path $StateFile
    if ($text -match '(?m)^Current node:\s*(.+?)\s*$') { return $Matches[1] }
    return ""
}

function Test-LoopDone {
    # True when a critic loop finished (a clean round, or 3 rounds).
    param([string]$Loop)
    return (Test-Path (Join-Path $CriticRoot "$Loop\done"))
}

function Set-LoopDone {
    param([string]$Loop, [string]$Result)
    Write-Utf8File -Path (Join-Path $CriticRoot "$Loop\done") -Text "$Result`n"
}

function Get-OpenCalls {
    param([string]$Loop)
    return (Read-Utf8File -Path (Join-Path $CriticRoot "$Loop\open-calls.md")).Trim()
}

function Invoke-Node {
    <#
    .SYNOPSIS
        Runs one node's skill unattended, through the runner.
    #>
    param([Parameter(Mandatory)][string]$Label, [Parameter(Mandatory)][string]$Instruction, [string]$Model = "opus")
    $prompt = @"
$Instruction

You run unattended, started by scripts/run-chain.ps1, in a fresh context: there is no user to ask. Where the skill would stop to ask the user, stop instead: write what is needed to current/chain-handoff.md and print exactly one marker on its own line: NEEDS_INTERVENTION
When the node is done and written to disk, print exactly one marker on its own line: NODE_DONE
"@
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ node = $Label; state = "running"; current = $Label; needs_you = "" }
    $run = & $Runner -RepoRoot $RepoRoot -Prompt $prompt -Model $Model -Label $Label -Kind chain -MarkerPattern $NodeMarkerPattern
    if ($run.Outcome -ne "Reported" -or $run.Output -notmatch '(?m)^NODE_DONE\s*$') {
        Stop-Chain -Result "intervention" -Code 1 -Message "The $Label node did not finish ($($run.Outcome)). What it needs is in current/chain-handoff.md, or in its last output: $(($run.Output -split "`n" | Select-Object -Last 5) -join ' ')"
    }
}

function Set-StateNode {
    # Moves the state through the update-state skill, which owns .state.md.
    param([Parameter(Mandatory)][string]$Destination)
    Invoke-Node -Label "update-state $Destination" -Model "sonnet" `
        -Instruction "Invoke the update-state skill with the argument '$Destination', following .claude/skills/update-state/SKILL.md. The node that just finished ran unattended in the chain; read its outcome from disk."
    if ((Get-CurrentNode) -ne $Destination) {
        Stop-Chain -Result "intervention" -Code 1 -Message "update-state did not move the state to $Destination; .state.md says $(Get-CurrentNode)."
    }
}

function Invoke-AgenticLoop {
    # Runs the agentic loop as a child process and waits for it. Returns its exit code.
    param([switch]$FixCards)
    $arguments = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $PSScriptRoot "run-agentic-loop.ps1"), "-RepoRoot", $RepoRoot)
    if ($FixCards) { $arguments += "-FixCards" }
    $process = Start-Process -FilePath "powershell.exe" -ArgumentList $arguments -NoNewWindow -PassThru -Wait
    return $process.ExitCode
}

function Test-ToDoCards {
    # True when the kanban has a card To do (a fix card a triage added).
    return ((Read-Utf8File -Path $KanbanFile) -match '(?m)^- Status: To do\s*$')
}

function Invoke-CriticLoop {
    <#
    .SYNOPSIS
        Runs a critic loop's rounds until it is clean or reaches 3 rounds.

    .DESCRIPTION
        For the implementation and documentation loops, fix cards a round
        adds are built by the agentic loop before the next round checks them.
    #>
    param([Parameter(Mandatory)][ValidateSet("prd", "implementation", "documentation")][string]$Loop)
    while (-not (Test-LoopDone -Loop $Loop)) {
        $output = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run-critic-loop.ps1") -Loop $Loop -RepoRoot $RepoRoot 2>&1 |
            ForEach-Object { "$_" }
        $line = @($output | Where-Object { $_ -match '^CRITIC_RESULT: ' } | Select-Object -Last 1)
        if ($line.Count -eq 0 -or $line[0] -match 'CRITIC_RESULT: failed') {
            Stop-Chain -Result "intervention" -Code 1 -Message "The $Loop critic loop failed: $(($output | Select-Object -Last 6) -join ' ')"
        }
        $result = $line[0]
        if ($Loop -ne "prd" -and (Test-ToDoCards)) {
            $code = Invoke-AgenticLoop -FixCards
            if ($code -ne 0) {
                Stop-Chain -Result "intervention" -Code 1 -Message "A fix card from the $Loop critic is Blocked. Next: invoke /implement-cards and give a fix direction."
            }
        }
        if ($result -match 'CRITIC_RESULT: clean') { Set-LoopDone -Loop $Loop -Result "clean" }
        elseif ($result -match 'CRITIC_RESULT: max-rounds') { Set-LoopDone -Loop $Loop -Result "max-rounds" }
    }
}


# --- The chain ---

if (-not (Test-Path $StateFile)) { Stop-Chain -Result "intervention" -Code 1 -Message ".state.md is missing. Stop." }

while ($true) {
    $node = Get-CurrentNode
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ node = $node; state = "running"; needs_you = "" }
    switch ($node) {
        "Planning Session" {
            if (-not (Test-Path $PrdFile)) {
                Stop-Chain -Result "intervention" -Code 1 -Message "No PRD on disk: the Planning Session has not written it. Nothing for the chain to run."
            }
            Invoke-CriticLoop -Loop prd
            $calls = Get-OpenCalls -Loop prd
            $callText = if ($calls) { " Open calls for you are in current/critic/prd/open-calls.md." } else { "" }
            Stop-Chain -Result "gate prd" -Message "The PRD critic loop is done ($((Read-Utf8File -Path (Join-Path $CriticRoot 'prd\done')).Trim())). Read current/prd.md, then approve it or ask for changes in the Planning Session.$callText"
        }
        "Kanban" {
            # A Major update from User Review seeds a PRD recheck: its changed
            # sections get a critic round before the kanban follows them.
            if ((Test-Path (Join-Path $CriticRoot "prdecheck-base.md")) -and -not (Test-LoopDone -Loop prd)) {
                Invoke-CriticLoop -Loop prd
                if (Get-OpenCalls -Loop prd) {
                    Stop-Chain -Result "gate calls prd" -Message "The PRD critic holds findings on the Major update that need your call: current/critic/prd/open-calls.md. Answer them in /user-review."
                }
            }
            Invoke-Node -Label "create-kanban" -Instruction "Read .claude/skills/create-kanban/SKILL.md and follow it for this scope, including its final update-state step."
            if ((Get-CurrentNode) -eq "Kanban") { Stop-Chain -Result "intervention" -Code 1 -Message "create-kanban finished but the state is still Kanban." }
        }
        "Implement Cards" {
            $code = Invoke-AgenticLoop
            if ($code -ne 0) {
                Stop-Chain -Result "intervention" -Code 1 -Message "A card is Blocked. Next: invoke /implement-cards, read current/handoff-note.md, and give a fix direction."
            }
            Set-StateNode -Destination "User Review"
        }
        "User Review" {
            Invoke-CriticLoop -Loop implementation
            $calls = Get-OpenCalls -Loop implementation
            $callText = if ($calls) { " The critic holds findings for your call in current/critic/implementation/open-calls.md." } else { "" }
            Stop-Chain -Result "gate review" -Message "All cards are built and the Post-Implementation critic loop is done. Next: playtest and review the scope, then invoke /user-review.$callText"
        }
        "Verify Documentation" {
            if (-not (Test-Path (Join-Path $CriticRoot "documentation\verified"))) {
                Invoke-Node -Label "verify-documentation" -Instruction "Read .claude/skills/verify-documentation/SKILL.md and follow it for this scope, up to and including committing the verified Documentation. Do not move the state: the chain runs the Documentation critic loop next. When done, write current/critic/documentation/verified."
                if (-not (Test-Path (Join-Path $CriticRoot "documentation\verified"))) {
                    Stop-Chain -Result "intervention" -Code 1 -Message "verify-documentation finished but did not write current/critic/documentation/verified."
                }
            }
            Invoke-CriticLoop -Loop documentation
            $calls = Get-OpenCalls -Loop documentation
            if ($calls) {
                Stop-Chain -Result "gate calls documentation" -Message "The Documentation critic holds findings that need your call: current/critic/documentation/open-calls.md. Answer them in /user-review."
            }
            if (Test-ToDoCards) {
                # Fix cards from the user's answers to the critic's open calls.
                $code = Invoke-AgenticLoop -FixCards
                if ($code -ne 0) {
                    Stop-Chain -Result "intervention" -Code 1 -Message "A Documentation fix card is Blocked. Next: invoke /implement-cards and give a fix direction."
                }
            }
            Set-StateNode -Destination "Delete PRD + Kanban"
            Stop-Chain -Result "done" -Code 0 -Message "The scope is built, reviewed, and documented. Next: invoke /finish-scope to merge it."
        }
        default {
            Stop-Chain -Result "intervention" -Code 1 -Message "Current node is '$node': nothing for the chain to run. The user starts the next step."
        }
    }
}
