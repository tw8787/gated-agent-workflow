# PSScriptAnalyzer settings for the workflow scripts.
#   Invoke-ScriptAnalyzer -Path scripts -Recurse -Settings scripts/PSScriptAnalyzerSettings.psd1
# Every rule runs except these, which do not fit console scripts run by a
# person or by the chain:
#   - PSAvoidUsingWriteHost: the scripts print for the console on purpose;
#     Write-Output would mix their messages into function return values.
#   - PSUseShouldProcessForStateChangingFunctions: the functions are private
#     helpers of one script, never called with -WhatIf or -Confirm.
#   - PSUseSingularNouns: names such as Get-OpenCalls return a list, and say so.
#   - PSUseUsingScopeModifierInNewRunspaces: a false positive for a job's
#     script block that takes its values through param() and -ArgumentList.
@{
    ExcludeRules = @(
        'PSAvoidUsingWriteHost',
        'PSUseShouldProcessForStateChangingFunctions',
        'PSUseSingularNouns',
        'PSUseUsingScopeModifierInNewRunspaces'
    )
}
