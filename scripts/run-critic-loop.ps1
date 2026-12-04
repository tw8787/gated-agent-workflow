#Requires -Version 5.1
<#
.SYNOPSIS
    Runs one round of a critic loop: fresh critics in parallel, then a triage.

.DESCRIPTION
    A critic checks work it did not produce. There are three critic loops,
    each with its own skill:

        prd             .claude/skills/post-prd-critic/SKILL.md
        implementation  .claude/skills/post-implementation-critic/SKILL.md
        documentation   .claude/skills/documentation-critic/SKILL.md

    One round, as the workflow's critic-loop rules require:

      1. -Critics fresh critic runs (Opus) in parallel, on the same work. Each
         applies the skill's checklist item by item and writes its own
         findings file. Critics change nothing else; the round checks that.
         Round 1 checks all of the work. A later round checks only what
         changed since the round before, plus the items that failed.
      2. One fresh triage run (Opus) reads every critic's findings and the
         rejected log, merges duplicates, and gives each finding a verdict:
         accept, reject with a reason, or needs the user's call. It applies
         the accepted ones (the PRD loop edits the PRD; the other loops add
         fix cards to the kanban), adds the rejected ones to the rejected
         log, and the open calls to the open-calls file.

    Rounds are counted from the triage files on disk, so a crash, a closed
    session, or a usage limit resumes at the right round. There are at most
    3 rounds; a fourth is never started.

    All files live in current/critic/<loop>/ and are deleted with the PRD
    and the kanban when the scope closes. The Documentation critic's
    per-system log also goes to .loop-logs/doc-critic/, which outlives the
    cycle for the milestone cleanup to compare against.

    The last line printed is "CRITIC_RESULT: <result> open_calls=<n>", where
    <result> is one of:
        clean        the round accepted no blocking finding: the loop is done
        changes <k>  the round accepted k blocking findings and applied them
        max-rounds   3 rounds have run: the loop stops for the user
        failed       a run did not report, or broke a rule; see the output

.PARAMETER Loop
    Which critic loop: prd, implementation, or documentation.

.PARAMETER Critics
    How many critics run in parallel in a round (2 or 3).
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet("prd", "implementation", "documentation")][string]$Loop,
    [string]$RepoRoot = (Get-Location).Path,
    [ValidateRange(2, 3)][int]$Critics = 2
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Import-Module (Join-Path $PSScriptRoot "LoopSupport.psm1") -Force

$MaxRounds = 3
$Runner = Join-Path $PSScriptRoot "run-claude.ps1"
$CriticDir = Join-Path $RepoRoot "current\critic\$Loop"
$Skill = @{
    prd = ".claude/skills/post-prd-critic/SKILL.md"
    implementation = ".claude/skills/post-implementation-critic/SKILL.md"
    documentation = ".claude/skills/documentation-critic/SKILL.md"
}[$Loop]
$RelativeDir = "current/critic/$Loop"

Enable-KeepAwake


function Write-Result {
    # Prints the result line the chain reads, and ends the round.
    param([Parameter(Mandatory)][string]$Result, [int]$OpenCalls = 0, [int]$Code = 0)
    Update-LoopStatus -RepoRoot $RepoRoot -Fields @{ step = "Critic round finished: $Result" }
    Write-Host "CRITIC_RESULT: $Result open_calls=$OpenCalls"
    exit $Code
}

function Get-WorkFingerprint {
    # What the critics must not change: the PRD for the PRD loop, the
    # working tree and HEAD for the others.
    if ($Loop -eq "prd") { return (Get-FileHash -Path (Join-Path $RepoRoot "current\prd.md")).Hash }
    $status = & { $ErrorActionPreference = "Continue"; git -C $RepoRoot status --porcelain 2>&1 | ForEach-Object { "$_" } }
    $head = & { $ErrorActionPreference = "Continue"; git -C $RepoRoot rev-parse HEAD 2>&1 }
    return "$head`n$($status -join "`n")"
}

function Get-OpenCallCount {
    # Counts the "- " items in the open-calls file.
    $text = Read-Utf8File -Path (Join-Path $CriticDir "open-calls.md")
    return @([regex]::Matches($text, '(?m)^- ')).Count
}


# --- Which round ---

if (-not (Test-Path (Join-Path $RepoRoot $Skill))) { Write-Host "$Skill is missing."; Write-Result -Result "failed" -Code 1 }
New-Item -ItemType Directory -Path $CriticDir -Force | Out-Null
$round = @(Get-ChildItem -Path $CriticDir -Filter "triage-*.md" -ErrorAction SilentlyContinue).Count + 1
if ($round -gt $MaxRounds) { Write-Result -Result "max-rounds" -OpenCalls (Get-OpenCallCount) -Code 3 }

# What a later round checks: the change since the round before.
if ($Loop -eq "prd") {
    Copy-Item -Path (Join-Path $RepoRoot "current\prd.md") -Destination (Join-Path $CriticDir "prd-round-$round.md") -Force
} else {
    $head = (& git -C $RepoRoot rev-parse HEAD).Trim()
    Write-Utf8File -Path (Join-Path $CriticDir "base-round-$round.txt") -Text $head
}
$scopeNote = "Round 1: check all of the work, every checklist item."
# A pass the Planning Session started after the user changed the PRD checks
# only the changed sections, against the PRD as it was before the change.
if ($Loop -eq "prd" -and $round -eq 1 -and (Test-Path (Join-Path $CriticDir "recheck-base.md"))) {
    $scopeNote = "Round 1 of a recheck after the user changed the PRD: check only the sections that changed - compare current/prd.md with $RelativeDir/recheck-base.md - and the sections that depend on them."
}
# A pass User Review started after the user's feedback checks only the code
# the feedback changed, from the commit the pass started at.
if ($Loop -ne "prd" -and $round -eq 1 -and (Test-Path (Join-Path $CriticDir "recheck-base.txt"))) {
    $recheckBase = (Read-Utf8File -Path (Join-Path $CriticDir "recheck-base.txt")).Trim()
    $scopeNote = "Round 1 of a recheck after the user's feedback: check only what changed since the feedback - git diff $recheckBase..HEAD - and what depends on it."
}
if ($round -gt 1) {
    $previous = $round - 1
    if ($Loop -eq "prd") {
        $scopeNote = "Round ${round}: check only what changed since round $previous - compare current/prd.md with $RelativeDir/prd-round-$previous.md - plus every item that failed in $RelativeDir/triage-$previous.md."
    } else {
        $base = (Read-Utf8File -Path (Join-Path $CriticDir "base-round-$previous.txt")).Trim()
        $scopeNote = "Round ${round}: check only what changed since round $previous - git diff $base..HEAD - plus every item that failed in $RelativeDir/triage-$previous.md."
    }
}


# --- The critics, in parallel ---

$fingerprint = Get-WorkFingerprint
Update-LoopStatus -RepoRoot $RepoRoot -Reset -Fields @{ node = "Critic loop: $Loop"; state = "running"; current = "round $round of $MaxRounds"; needs_user = "" }
$jobs = @()
for ($critic = 1; $critic -le $Critics; $critic++) {
    $findingsFile = "$RelativeDir/round-$round-critic-$critic.md"
    $prompt = @"
Read $Skill and do one critic run, as its section 'Critic run' describes.

Loop: $Loop
Round: $round of $MaxRounds. Critic $critic of $Critics.
$scopeNote
Rejected log (do not raise a finding listed there again unless the finding brings new evidence): $RelativeDir/rejected.md

Change nothing but the findings file: write the findings to $findingsFile, in the skill's findings format.
When it is written, print exactly one marker on its own line: CRITIC_DONE
If the run cannot be done, print exactly one marker on its own line: NEEDS_INTERVENTION
"@
    $jobs += Start-Job -ScriptBlock {
        param($RunnerPath, $Arguments)
        # A job starts in another working directory; Claude takes its
        # project from the working directory.
        Set-Location -LiteralPath $Arguments.RepoRoot
        & $RunnerPath @Arguments
    } -ArgumentList $Runner, @{
        RepoRoot = $RepoRoot; Prompt = $prompt; Model = "opus"; Label = "$Loop-critic-r$round-c$critic"; Kind = "critic"
        MarkerPattern = '(?m)^(CRITIC_DONE|NEEDS_INTERVENTION)\s*$'; AllowedTools = "Read,Glob,Grep,Bash,Write"
    }
}
$results = @($jobs | Wait-Job | Receive-Job)
$jobs | Remove-Job

foreach ($result in $results) {
    if ($null -eq $result -or $result.Outcome -ne "Reported" -or $result.Output -notmatch '(?m)^CRITIC_DONE\s*$') {
        Write-Host "A critic run did not report CRITIC_DONE. Its last output:`n$($result.Output)"
        Write-Result -Result "failed" -Code 1
    }
}
if ((Get-WorkFingerprint) -ne $fingerprint) {
    Write-Host "A critic changed the work it was checking. Critics change nothing but their findings file."
    Write-Result -Result "failed" -Code 1
}
for ($critic = 1; $critic -le $Critics; $critic++) {
    if (-not (Test-Path (Join-Path $CriticDir "round-$round-critic-$critic.md"))) {
        Write-Host "Critic $critic reported done but wrote no findings file."
        Write-Result -Result "failed" -Code 1
    }
}


# --- The triage ---

$findingsList = (1..$Critics | ForEach-Object { "$RelativeDir/round-$round-critic-$_.md" }) -join ", "
$triagePrompt = @"
Read $Skill and do one triage run, as its section 'Triage run' describes.

Loop: $Loop
Round: $round of $MaxRounds.
Findings files: $findingsList
Rejected log: $RelativeDir/rejected.md
Open calls: $RelativeDir/open-calls.md

Write the triage to $RelativeDir/triage-$round.md, apply the accepted findings as the skill describes, and update the rejected log and the open calls.
When it is done, print exactly one marker on its own line: TRIAGE_DONE accepted_blocking=<k>
If the run cannot be done, print exactly one marker on its own line: NEEDS_INTERVENTION
"@
$triage = & $Runner -RepoRoot $RepoRoot -Prompt $triagePrompt -Model opus -Label "$Loop-triage-r$round" -Kind critic `
    -MarkerPattern '(?m)^(TRIAGE_DONE accepted_blocking=\d+|NEEDS_INTERVENTION)\s*$'
if ($triage.Outcome -ne "Reported" -or $triage.Output -notmatch '(?m)^TRIAGE_DONE accepted_blocking=(\d+)\s*$') {
    Write-Host "The triage run did not report TRIAGE_DONE. Its last output:`n$($triage.Output)"
    Write-Result -Result "failed" -Code 1
}
$accepted = [int]$Matches[1]
if (-not (Test-Path (Join-Path $CriticDir "triage-$round.md"))) {
    Write-Host "The triage reported done but wrote no $RelativeDir/triage-$round.md."
    Write-Result -Result "failed" -Code 1
}

if ($Loop -eq "documentation") {
    # The per-system log outlives the cycle, for the milestone cleanup.
    $logDir = Join-Path (Get-LoopLogDirectory -RepoRoot $RepoRoot) "doc-critic"
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    Copy-Item -Path (Join-Path $CriticDir "triage-$round.md") -Destination (Join-Path $logDir ("{0}-triage-{1}.md" -f (Get-Date -Format "yyyyMMdd-HHmm"), $round))
}

$openCalls = Get-OpenCallCount
if ($accepted -eq 0) { Write-Result -Result "clean" -OpenCalls $openCalls }
if ($round -ge $MaxRounds) { Write-Result -Result "max-rounds" -OpenCalls $openCalls -Code 3 }
Write-Result -Result "changes $accepted" -OpenCalls $openCalls
