#Requires -Version 5.1
<#
.SYNOPSIS
    Makes the merges and pushes the workflow defines, and refuses any other.

.DESCRIPTION
    The one way the workflow skills merge and push. The project settings ask
    before any direct `git merge` or `git push`; this script is allowed
    instead, so the skills whose invocation (finish-scope, add-milestone,
    add-scope) or confirmation (the release) is the approval do not ask
    again. Because the script, not the permission, decides what is allowed,
    the permission covers exactly these operations:

        merge <source> [-NoFastForward] [-Message <m>]
            Merges <source> into the current branch. Allowed pairs:
              scope-*                -> milestone-*      (finish-scope)
              milestone-*-cleanup    -> milestone-*      (the cleanup close)
              milestone-*            -> main             (the release)
              main                   -> milestone-*      (a workflow change)
              milestone-*            -> scope-*          (a workflow change)
        push <branch> [-SetUpstream]
            Pushes main, a milestone branch, or a cleanup branch. A scope
            branch only with -SetUpstream: its one branch-creation push.
        push-tag <vX.Y.Z>
            Pushes an annotated release tag that exists locally.
        delete-remote <branch>
            Deletes a scope, cleanup, or milestone branch on the remote, only
            when it is already merged into the current branch.

    Never forces, never moves a tag, never skips a hook. A refused or failed
    operation prints the reason and exits 1.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1 merge scope-09-interface
    powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1 push milestone-02-art-and-readability
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)][ValidateSet("merge", "push", "push-tag", "delete-remote")][string]$Operation,
    [Parameter(Mandatory, Position = 1)][string]$Name,
    [switch]$NoFastForward,
    [switch]$SetUpstream,
    [string]$Message = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$MilestonePattern = '^milestone-\d+-[a-z0-9-]+$'
$CleanupPattern = '^milestone-\d+-[a-z0-9-]+-cleanup$'
$ScopePattern = '^scope-\d+-[a-z0-9-]+$'
$TagPattern = '^v\d+\.\d+\.\d+$'


function Stop-Refused {
    param([Parameter(Mandatory)][string]$Reason)
    Write-Host "git-publish refused: $Reason"
    exit 1
}

function Invoke-GitChecked {
    # Runs git, prints its output, and stops on failure.
    param([Parameter(Mandatory)][string[]]$Arguments)
    $output = & { $ErrorActionPreference = "Continue"; git @Arguments 2>&1 | ForEach-Object { "$_" } }
    $output | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "git-publish: git $($Arguments -join ' ') failed."
        exit 1
    }
}

function Invoke-GitQuiet {
    # Runs git for a check: returns its exit code, prints nothing. Windows
    # PowerShell 5.1 turns a native command's stderr into a terminating error
    # under "Stop", so the preference is relaxed in this child scope only.
    # $Arguments is used in the child scope, which the analyzer does not follow.
    [Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', 'Arguments')]
    param([Parameter(Mandatory)][string[]]$Arguments)
    & { $ErrorActionPreference = "Continue"; git @Arguments 2>&1 | Out-Null }
    return $LASTEXITCODE
}

function Test-MilestoneBranch {
    # True for a milestone branch (not its cleanup branch).
    param([string]$Branch)
    return ($Branch -match $MilestonePattern -and $Branch -notmatch $CleanupPattern)
}


# A detached HEAD has no branch: git prints nothing, and $current is "".
# A push names its branch and works from anywhere; a merge or a remote
# delete acts on the current branch, so it needs one.
$current = "$(& git branch --show-current)".Trim()
if ($current -eq "" -and $Operation -in @("merge", "delete-remote")) {
    Stop-Refused "HEAD is detached: check out the branch to $(if ($Operation -eq 'merge') { 'merge into' } else { 'delete from' }) first."
}

switch ($Operation) {
    "merge" {
        $allowed = (($Name -match $ScopePattern) -and (Test-MilestoneBranch $current)) -or
            (($Name -match $CleanupPattern) -and ($Name -eq "$current-cleanup")) -or
            ((Test-MilestoneBranch $Name) -and $current -eq "main") -or
            ($Name -eq "main" -and (Test-MilestoneBranch $current)) -or
            ((Test-MilestoneBranch $Name) -and ($current -match $ScopePattern))
        if (-not $allowed) { Stop-Refused "merging $Name into $current is not a merge the workflow defines." }
        $arguments = @("merge")
        if ($NoFastForward) { $arguments += "--no-ff" }
        if ($Message -ne "") { $arguments += @("-m", $Message) }
        $arguments += $Name
        Invoke-GitChecked -Arguments $arguments
    }
    "push" {
        $allowed = $Name -eq "main" -or (Test-MilestoneBranch $Name) -or ($Name -match $CleanupPattern) -or
            (($Name -match $ScopePattern) -and $SetUpstream)
        if (-not $allowed) { Stop-Refused "pushing $Name is not a push the workflow defines (a scope branch is pushed only once, at creation, with -SetUpstream)." }
        $arguments = @("push")
        if ($SetUpstream) { $arguments += "-u" }
        Invoke-GitChecked -Arguments ($arguments + @("origin", $Name))
    }
    "push-tag" {
        if ($Name -notmatch $TagPattern) { Stop-Refused "$Name is not a release tag (vX.Y.Z)." }
        $type = & { $ErrorActionPreference = "Continue"; git cat-file -t $Name 2>&1 | ForEach-Object { "$_" } }
        if ("$type".Trim() -ne "tag") { Stop-Refused "$Name is not an annotated tag that exists locally." }
        Invoke-GitChecked -Arguments @("push", "origin", $Name)
    }
    "delete-remote" {
        if (-not (($Name -match $ScopePattern) -or ($Name -match $CleanupPattern) -or (Test-MilestoneBranch $Name))) {
            Stop-Refused "$Name is not a scope, cleanup, or milestone branch."
        }
        $remoteMerged = (Invoke-GitQuiet -Arguments @("merge-base", "--is-ancestor", "origin/$Name", "HEAD")) -eq 0
        $localMerged = (Invoke-GitQuiet -Arguments @("merge-base", "--is-ancestor", $Name, "HEAD")) -eq 0
        if (-not ($remoteMerged -or $localMerged)) { Stop-Refused "$Name is not merged into $current; it is not deleted." }
        Invoke-GitChecked -Arguments @("push", "origin", "--delete", $Name)
    }
}
