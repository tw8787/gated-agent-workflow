#Requires -Version 5.1
<#
.SYNOPSIS
    Shared support for the unattended loops: keep-awake, notifications, the
    status file, the run log, usage-limit parsing, and UTF-8 file access.

.DESCRIPTION
    Imported by scripts/run-claude.ps1 (the runner) and by the loop scripts
    (scripts/run-agentic-loop.ps1, scripts/run-release-check.ps1). Everything
    the automation writes for its own use lives in .loop-logs/ at the
    repository root, gitignored and never committed:

        .loop-logs/status.json   the live status, read by scripts/watch-loop.ps1
        .loop-logs/runs.csv      one row per Claude run: turns, time, outcome

    Every file is read and written as UTF-8 without a byte order mark. Windows
    PowerShell 5.1 otherwise reads such files as Windows-1252 and garbles any
    non-ASCII character (an em dash, a middle dot).
#>

Set-StrictMode -Version Latest

$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

# Windows keeps the computer awake while a thread holds these flags.
$script:EsContinuous = [uint32]2147483648
$script:EsSystemRequired = [uint32]1

# The usage-limit message the CLI prints, for example
# "You've hit your 5-hour limit - resets 5:50pm".
$script:UsageLimitPattern = "(?i)hit your .{0,40}limit|usage limit|limit reached|rate limit"


function Read-Utf8File {
    <#
    .SYNOPSIS
        Reads a whole text file as UTF-8. Returns "" when the file is missing.
    #>
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return "" }
    return [System.IO.File]::ReadAllText($Path, $script:Utf8NoBom)
}


function Write-Utf8File {
    <#
    .SYNOPSIS
        Writes text as UTF-8 without a byte order mark, exactly as given.
    #>
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][AllowEmptyString()][string]$Text
    )
    $directory = Split-Path -Parent $Path
    if ($directory -and -not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    [System.IO.File]::WriteAllText($Path, $Text, $script:Utf8NoBom)
}


function Get-LoopLogDirectory {
    <#
    .SYNOPSIS
        Returns the .loop-logs directory of the repository, creating it if needed.
    #>
    param([Parameter(Mandatory)][string]$RepoRoot)
    $directory = Join-Path $RepoRoot ".loop-logs"
    if (-not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    return $directory
}


function Enable-KeepAwake {
    <#
    .SYNOPSIS
        Keeps the computer awake for as long as the calling process runs.

    .DESCRIPTION
        Calls SetThreadExecutionState with ES_CONTINUOUS | ES_SYSTEM_REQUIRED.
        Windows drops the request when the process exits, however it exits -
        done, stopped at a gate, failed, or killed - so the computer then
        sleeps on its normal schedule. The display may still turn off.
        Keeping the computer awake does not stop a shutdown or an update
        restart; the loops recover from those from disk.
    #>
    if (-not ("LoopSupport.Power" -as [type])) {
        Add-Type -Namespace "LoopSupport" -Name "Power" -MemberDefinition @'
[DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint esFlags);
'@
    }
    $null = [LoopSupport.Power]::SetThreadExecutionState($script:EsContinuous -bor $script:EsSystemRequired)
}


function Show-LoopNotification {
    <#
    .SYNOPSIS
        Shows a Windows notification. Never fails the caller.

    .DESCRIPTION
        Uses the Windows toast API under the PowerShell application ID. A
        notification is a courtesy: if the API is unavailable (an older
        Windows, a locked-down machine), the failure is written to the host
        and the loop carries on.
    #>
    param(
        [Parameter(Mandatory)][string]$Title,
        [Parameter(Mandatory)][string]$Message
    )
    try {
        $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
        $null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
        $escapedTitle = [System.Security.SecurityElement]::Escape($Title)
        $escapedMessage = [System.Security.SecurityElement]::Escape($Message)
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml("<toast><visual><binding template=`"ToastGeneric`"><text>$escapedTitle</text><text>$escapedMessage</text></binding></visual></toast>")
        $appId = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
        $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
    } catch {
        Write-Host "Notification not shown ($($_.Exception.Message)): $Title - $Message"
    }
}


function Update-LoopStatus {
    <#
    .SYNOPSIS
        Merges fields into .loop-logs/status.json and stamps the update time.

    .DESCRIPTION
        The loop scripts write the overall fields (scope, node, progress,
        estimate, needs-user); the runner writes the fields of the run in
        progress (label, step, run start). Each writer sets only its own
        fields, so neither overwrites the other's.

        A loop or chain node that starts passes -Reset: the status then holds
        only the fields given, so nothing an earlier loop wrote (its progress,
        estimate or last result) shows under the new one.
    #>
    param(
        [Parameter(Mandatory)][string]$RepoRoot,
        [Parameter(Mandatory)][hashtable]$Fields,
        [switch]$Reset
    )
    $path = Join-Path (Get-LoopLogDirectory -RepoRoot $RepoRoot) "status.json"
    $status = @{}
    $existing = if ($Reset) { "" } else { Read-Utf8File -Path $path }
    if ($existing -ne "") {
        try {
            $parsed = $existing | ConvertFrom-Json
            foreach ($property in $parsed.PSObject.Properties) { $status[$property.Name] = $property.Value }
        } catch {
            # A half-written or corrupt file is replaced, not trusted.
            $status = @{}
        }
    }
    foreach ($key in $Fields.Keys) { $status[$key] = $Fields[$key] }
    $status["updated"] = (Get-Date).ToString("s")
    Write-Utf8File -Path $path -Text ($status | ConvertTo-Json -Depth 4)
}


# The run log and the card times grow by a row per run or card, and are kept
# across cycles: each keeps only its most recent rows. The run log is for
# diagnosis (a few scopes back is plenty); the card times keep well over the
# RateWindowCards the estimate reads, for tuning it.
$script:RunLogMaxRows = 2000
$script:CardTimesMaxRows = 300


function Add-CsvLogRow {
    <#
    .SYNOPSIS
        Appends one row to a CSV log, then trims it to its most recent rows.
    #>
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][pscustomobject]$Row,
        [Parameter(Mandatory)][int]$MaxRows
    )
    $lines = @($Row | ConvertTo-Csv -NoTypeInformation)
    if (Test-Path -LiteralPath $Path) { $lines = @($lines[1]) }
    [System.IO.File]::AppendAllText($Path, (($lines -join "`r`n") + "`r`n"), $script:Utf8NoBom)
    $all = [System.IO.File]::ReadAllLines($Path, $script:Utf8NoBom)
    # The header line plus MaxRows rows; trimming in a block of 10% more
    # keeps the rewrite rare. A row never spans lines: no field holds one.
    if ($all.Count -gt $MaxRows + 1 + [int]($MaxRows / 10)) {
        $kept = @($all[0]) + @($all[($all.Count - $MaxRows)..($all.Count - 1)])
        Write-Utf8File -Path $Path -Text (($kept -join "`r`n") + "`r`n")
    }
}


function Add-RunLogEntry {
    <#
    .SYNOPSIS
        Appends one Claude run to .loop-logs/runs.csv.
    #>
    param(
        [Parameter(Mandatory)][string]$RepoRoot,
        [Parameter(Mandatory)][string]$Label,
        [Parameter(Mandatory)][string]$Kind,
        [Parameter(Mandatory)][string]$Model,
        [Parameter(Mandatory)][string]$Outcome,
        [int]$Turns = 0,
        [double]$DurationSeconds = 0.0
    )
    $path = Join-Path (Get-LoopLogDirectory -RepoRoot $RepoRoot) "runs.csv"
    $row = [pscustomobject]@{
        started = (Get-Date).AddSeconds(-$DurationSeconds).ToString("s")
        label = $Label
        kind = $Kind
        model = $Model
        outcome = $Outcome
        turns = $Turns
        duration_s = [math]::Round($DurationSeconds, 1)
    }
    Add-CsvLogRow -Path $path -Row $row -MaxRows $script:RunLogMaxRows
}


# --- The agentic loop's time estimate ---
#
# A card's size is counted in units: a fixed share for reading the card and
# the loop's own checks, plus one per test and per code file the card lists.
# The loop learns seconds per unit from the cards it has timed
# (.loop-logs/cards.csv), starting from a default until enough are timed.
$script:CardBaseUnits = 3
# The starting rate, and how many units of evidence it counts as: about two
# cards, so the first timed cards move the rate but cannot swing it alone.
$script:DefaultSecondsPerUnit = 15.0
$script:DefaultRateWeightUnits = 40
# Only the most recent cards set the rate, so it follows the current model
# and machine rather than old history.
$script:RateWindowCards = 30
# The range shown around the estimate. Cards overrun more often than they
# underrun, so the range is wider above than below.
$script:EstimateLowFactor = 0.75
$script:EstimateHighFactor = 1.5


function Get-CardUnits {
    <#
    .SYNOPSIS
        A card's size for the time estimate, from its Tests and Code files lines.
    #>
    param([AllowEmptyString()][string]$Tests = "", [AllowEmptyString()][string]$CodeFiles = "")
    $testNames = @([regex]::Matches($Tests, '\btest_\w+') | ForEach-Object { $_.Value } | Sort-Object -Unique)
    $files = @($CodeFiles -split "," | Where-Object { $_.Trim() -ne "" -and $_.Trim() -ne "none" })
    return $script:CardBaseUnits + $testNames.Count + $files.Count
}


function Add-CardTimeEntry {
    <#
    .SYNOPSIS
        Appends one timed card to .loop-logs/cards.csv, for the rate.
    #>
    param(
        [Parameter(Mandatory)][string]$RepoRoot,
        [Parameter(Mandatory)][string]$CardId,
        [Parameter(Mandatory)][int]$Units,
        [Parameter(Mandatory)][double]$WorkSeconds
    )
    $path = Join-Path (Get-LoopLogDirectory -RepoRoot $RepoRoot) "cards.csv"
    $row = [pscustomobject]@{
        finished = (Get-Date).ToString("s")
        card = $CardId
        units = $Units
        work_s = [math]::Round($WorkSeconds, 1)
    }
    Add-CsvLogRow -Path $path -Row $row -MaxRows $script:CardTimesMaxRows
}


function Get-SecondsPerUnit {
    <#
    .SYNOPSIS
        The rate for the estimate: the default, blended with the timed cards.
    #>
    param([Parameter(Mandatory)][string]$RepoRoot)
    $path = Join-Path (Get-LoopLogDirectory -RepoRoot $RepoRoot) "cards.csv"
    $seconds = $script:DefaultSecondsPerUnit * $script:DefaultRateWeightUnits
    $units = [double]$script:DefaultRateWeightUnits
    if (Test-Path -LiteralPath $path) {
        $timed = @(Import-Csv -LiteralPath $path -Encoding UTF8 | Select-Object -Last $script:RateWindowCards)
        foreach ($card in $timed) {
            $seconds += [double]$card.work_s
            $units += [double]$card.units
        }
    }
    return $seconds / $units
}


function Get-CardsEstimate {
    <#
    .SYNOPSIS
        The work left in the cards not yet done, in seconds.

    .DESCRIPTION
        Each card left counts as its units times the rate; the card in
        progress is one of them. The estimate is for a clean run: usage-limit
        waits and Blocked cards are not in it. FloorSeconds is the least the
        estimate may count down to while the card in progress runs: the other
        cards, plus a quarter of the current card's own estimate, since a card
        past its estimate is still running.
    #>
    param(
        [Parameter(Mandatory)][double]$SecondsPerUnit,
        [Parameter(Mandatory)][AllowEmptyCollection()][int[]]$UnitsLeft,
        [int]$CurrentUnits = 0
    )
    $seconds = 0.0
    foreach ($units in $UnitsLeft) { $seconds += $units * $SecondsPerUnit }
    $currentSeconds = $CurrentUnits * $SecondsPerUnit
    return [pscustomobject]@{ Seconds = $seconds; FloorSeconds = $seconds - $currentSeconds + $currentSeconds / 4 }
}


function Format-Duration {
    <#
    .SYNOPSIS
        A duration for people: "45 min" or "2h 10m", rounded up to the minute.
    #>
    param([Parameter(Mandatory)][double]$Seconds)
    $minutes = [int][math]::Ceiling([math]::Max($Seconds, 0) / 60)
    if ($minutes -ge 60) { return "{0}h {1:D2}m" -f [int][math]::Floor($minutes / 60), ($minutes % 60) }
    return "$minutes min"
}


function Format-Estimate {
    <#
    .SYNOPSIS
        An estimate with its range, for example "about 1h 50m (1h 23m to 2h 45m)".
    #>
    param([Parameter(Mandatory)][double]$Seconds)
    $low = Format-Duration -Seconds ($Seconds * $script:EstimateLowFactor)
    $high = Format-Duration -Seconds ($Seconds * $script:EstimateHighFactor)
    return "about $(Format-Duration -Seconds $Seconds) ($low to $high)"
}


function Test-UsageLimitText {
    <#
    .SYNOPSIS
        True when a run's output says it stopped on the Claude usage limit.
    #>
    param([Parameter(Mandatory)][AllowEmptyString()][string]$Text)
    return ($Text -match $script:UsageLimitPattern)
}


function Get-UsageWaitSeconds {
    <#
    .SYNOPSIS
        Seconds to wait before running again after a usage limit.

    .DESCRIPTION
        Reads the reset time from the message ("resets 5:50pm", "resets 5pm")
        and waits until then plus 2 minutes. When the message names no time,
        or the time is implausibly far away, waits the fallback instead.
    #>
    param(
        [Parameter(Mandatory)][AllowEmptyString()][string]$Text,
        [int]$FallbackMinutes = 30,
        [int]$MaxHours = 6
    )
    $fallback = $FallbackMinutes * 60
    if ($Text -notmatch '(?i)resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)') { return $fallback }
    $hour = [int]$Matches[1] % 12
    if ($Matches[3].ToLower() -eq "pm") { $hour += 12 }
    $minute = 0
    if ($Matches[2]) { $minute = [int]$Matches[2] }
    $now = Get-Date
    $reset = Get-Date -Hour $hour -Minute $minute -Second 0
    if ($reset -le $now) { $reset = $reset.AddDays(1) }
    $seconds = [int]($reset - $now).TotalSeconds + 120
    if ($seconds -gt $MaxHours * 3600) { return $fallback }
    return $seconds
}


function Write-LoopLine {
    <#
    .SYNOPSIS
        Prints one progress line: the time, then the message.

    .DESCRIPTION
        A Claude session shows a background script as its last line, cut to
        the width of one line, so each progress line leads with what matters
        (the card or step, and what happened) and leaves long detail out.
        The full detail is in the status file and the watch window.
    #>
    param([Parameter(Mandatory)][string]$Message)
    Write-Host ("{0}  {1}" -f (Get-Date -Format "HH:mm"), $Message)
}

function Open-LoopWatcher {
    <#
    .SYNOPSIS
        Opens watch-loop.ps1 in its own window, tied to the calling process.

    .DESCRIPTION
        The window shows the live status while the calling process runs, and
        closes itself a few seconds after that process exits, however it
        exits. A window that cannot open (no desktop session) is a printed
        warning, never a stop: the status file and the notifications still
        work.
    #>
    param([Parameter(Mandatory)][string]$RepoRoot)
    $watcher = Join-Path $PSScriptRoot "watch-loop.ps1"
    try {
        $arguments = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$watcher`"",
            "-RepoRoot", "`"$RepoRoot`"", "-OwnerProcessId", $PID)
        Start-Process -FilePath "powershell.exe" -ArgumentList $arguments | Out-Null
    } catch {
        Write-LoopLine "The watch window did not open: $($_.Exception.Message)"
    }
}

Export-ModuleMember -Function Read-Utf8File, Write-Utf8File, Get-LoopLogDirectory, Enable-KeepAwake,
    Show-LoopNotification, Update-LoopStatus, Add-RunLogEntry, Test-UsageLimitText, Get-UsageWaitSeconds,
    Write-LoopLine, Open-LoopWatcher, Get-CardUnits, Add-CardTimeEntry, Get-SecondsPerUnit,
    Get-CardsEstimate, Format-Duration, Format-Estimate
