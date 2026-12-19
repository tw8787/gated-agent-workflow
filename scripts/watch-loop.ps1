#Requires -Version 5.1
<#
.SYNOPSIS
    Shows the unattended work live: what is running, how far along, and what needs the user.

.DESCRIPTION
    Reads .loop-logs/status.json, which the loops and the runner write as the
    work proceeds, and redraws a short summary every few seconds. Read-only:
    it never changes a file, so it can be opened and closed at any time, in
    a second terminal, while a loop runs.

    The chain and the release check open it themselves, in its own window,
    with -OwnerProcessId set to their own process: the window then closes
    itself a few seconds after that process exits.

.PARAMETER RepoRoot
    The repository root. Defaults to the current directory.

.PARAMETER IntervalSeconds
    Seconds between redraws.

.PARAMETER OwnerProcessId
    The process this window watches over. When it exits, the window shows
    the final status for CloseAfterSeconds, then closes. 0 (the default)
    keeps the window open until it is closed by hand.

.PARAMETER CloseAfterSeconds
    Seconds the final status stays on screen once the owner has exited.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/watch-loop.ps1
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = (Get-Location).Path,
    [ValidateRange(1, 60)][int]$IntervalSeconds = 3,
    [int]$OwnerProcessId = 0,
    [ValidateRange(0, 600)][int]$CloseAfterSeconds = 10
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

$StatusFile = Join-Path $RepoRoot ".loop-logs\status.json"
$BarWidth = 30
$Owned = $OwnerProcessId -gt 0


function Get-Field {
    # Reads one field of the status, or "" when it is missing.
    param([pscustomobject]$Status, [string]$Name)
    if ($Status.PSObject.Properties.Name -contains $Name -and $null -ne $Status.$Name) { return [string]$Status.$Name }
    return ""
}

function Format-Elapsed {
    # "2m 10s" since an ISO timestamp, or "" when there is none.
    param([string]$Since)
    if ($Since -eq "") { return "" }
    $span = (Get-Date) - [datetime]$Since
    if ($span.TotalHours -ge 1) { return "{0}h {1}m" -f [int][math]::Floor($span.TotalHours), $span.Minutes }
    return "{0}m {1:D2}s" -f [int][math]::Floor($span.TotalMinutes), $span.Seconds
}

function Show-Status {
    # Draws one frame of the summary.
    Clear-Host
    $text = Read-Utf8File -Path $StatusFile
    if ($text -eq "") {
        Write-Host "No status yet. It appears when a loop starts (.loop-logs/status.json)."
        return
    }
    try { $status = $text | ConvertFrom-Json } catch { Write-Host "The status file is being written; retrying."; return }

    $node = Get-Field $status "node"
    $state = Get-Field $status "state"
    Write-Host ("{0} - {1}" -f $(if ($node) { $node } else { "Unattended work" }), $state) -ForegroundColor Cyan

    $total = Get-Field $status "progress_total"
    if ($total -ne "" -and [int]$total -gt 0) {
        $done = [int](Get-Field $status "progress_done")
        $percent = [int](Get-Field $status "progress_percent")
        $filled = [int]($BarWidth * $percent / 100)
        $bar = ("#" * $filled) + ("." * ($BarWidth - $filled))
        $unit = Get-Field $status "progress_unit"
        $unitText = if ($unit) { " $unit" } else { "" }
        Write-Host ("[{0}] {1}%   {2} of {3}{4}" -f $bar, $percent, $done, $total, $unitText)
        # The estimate counts down from when the loop wrote it, but not below
        # its floor: the card in progress may run past its own estimate.
        $etaSeconds = Get-Field $status "eta_seconds"
        $etaFrom = Get-Field $status "eta_from"
        if ($etaSeconds -ne "" -and $etaFrom -ne "" -and $state -eq "running") {
            $since = ((Get-Date) - [datetime]$etaFrom).TotalSeconds
            $left = [math]::Max([double]$etaSeconds - $since, [double](Get-Field $status "eta_floor_seconds"))
            $note = Get-Field $status "eta_note"
            $noteText = if ($note) { ", $note" } else { "" }
            Write-Host "Left:  $(Format-Estimate -Seconds $left) on a clean run$noteText"
        }
    }

    $current = Get-Field $status "current"
    if ($current -ne "" -and $state -eq "running") {
        $elapsed = Format-Elapsed (Get-Field $status "run_started")
        $attempt = Get-Field $status "run_attempt"
        $attemptText = if ($attempt -and [int]$attempt -gt 1) { "  (attempt $attempt)" } else { "" }
        Write-Host ""
        Write-Host "Now:   $current   $elapsed$attemptText"
        Write-Host "       $(Get-Field $status 'step')"
    }

    $last = Get-Field $status "last_result"
    if ($last -ne "") { Write-Host ""; Write-Host "Last:  $last" }


    $needs = Get-Field $status "needs_user"
    Write-Host ""
    if ($needs -ne "") { Write-Host "Needs attention: $needs" -ForegroundColor Yellow }
    else { Write-Host "Needs attention: nothing" -ForegroundColor Green }
    Write-Host ""
    $closeText = if ($Owned) { "Closes by itself when the loop ends." } else { "Ctrl+C to close; the loop keeps running." }
    Write-Host ("Updated {0} ago. {1}" -f (Format-Elapsed (Get-Field $status "updated")), $closeText) -ForegroundColor DarkGray
}

function Test-OwnerRunning {
    # True while the owner process runs, or when the window has no owner (0).
    param([int]$ProcessId)
    if ($ProcessId -le 0) { return $true }
    return $null -ne (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)
}


$Host.UI.RawUI.WindowTitle = "My Game - loop status"
while (Test-OwnerRunning -ProcessId $OwnerProcessId) {
    Show-Status
    Start-Sleep -Seconds $IntervalSeconds
}
Show-Status
Write-Host ""
Write-Host "The loop has ended. This window closes in $CloseAfterSeconds s." -ForegroundColor Cyan
Start-Sleep -Seconds $CloseAfterSeconds
