#Requires -Version 5.1
<#
.SYNOPSIS
    Moves the workflow state (.state.md) to the next node: the only way a skill does.

.DESCRIPTION
    Run by the update-state skill. The move must be listed in
    .claude/workflow/state-rules.json as a move a skill makes, and every check
    the move names must hold on disk (the PRD exists, all cards are Done, the
    scope branch is merged, ...). Otherwise nothing is written and the script
    exits 1 with the reason. Scope and Milestone are set from the checked-out
    branch where the move says so.

    -Manual is a move the user directs: any node the rules list, Last
    completed kept. The project settings ask the user before it runs, every
    time. When .state.md is missing, -Manual recreates it and needs -Scope,
    -Milestone, and -LastCompleted.

    A hook refuses every other write to .state.md, and refuses this script to
    an unattended run: the chain makes its own moves (Set-WorkflowState -By chain).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/set-state.ps1 -To "Implementation Done"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$To,
    [switch]$Manual,
    [string]$Scope = "",
    [string]$Milestone = "",
    [string]$LastCompleted = "",
    [string]$SubLine = "",
    [string]$RepoRoot = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Windows PowerShell 5.1 leaves $PSScriptRoot empty in a parameter default.
if (-not $RepoRoot) { $RepoRoot = Split-Path -Parent $PSScriptRoot }

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

try {
    $before = if (Test-Path (Join-Path $RepoRoot ".state.md")) { (Read-WorkflowState -RepoRoot $RepoRoot).Node } else { "(missing)" }
    if ($Manual) {
        $state = Set-WorkflowStateManual -RepoRoot $RepoRoot -Destination $To -Scope $Scope -Milestone $Milestone -LastCompleted $LastCompleted -SubLine $SubLine
    } else {
        if ($Scope -or $Milestone -or $LastCompleted -or $SubLine) {
            throw "Refused: -Scope, -Milestone, -LastCompleted, and -SubLine are for a -Manual move only. A normal move reads them from the rules and the branch."
        }
        $state = Set-WorkflowState -RepoRoot $RepoRoot -Destination $To -By skill
    }
} catch {
    Write-Host $_.Exception.Message
    Write-Host "STATE_RESULT: refused"
    exit 1
}
Write-Host "State updated: $before -> $($state.Node)"
Write-Host "Current node: $($state.Node)"
Write-Host "Last completed: $($state.LastCompleted) $([char]0x2014) $($state.SubLine)"
Write-Host "Scope: $($state.Scope)"
Write-Host "Milestone: $($state.Milestone)"
Write-Host "STATE_RESULT: moved"
exit 0
