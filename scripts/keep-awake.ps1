# Keep the PC awake while Claude Code runs. System stays awake, screen may turn off.
# Run: powershell -ExecutionPolicy Bypass -File .\keep-awake.ps1
# Stop: Ctrl+C (releases the request, sleep returns to normal).
# Verify: powercfg /requests (PowerShell should appear under SYSTEM).

$sig = '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$power = Add-Type -MemberDefinition $sig -Name 'Power' -Namespace 'Win32' -PassThru
$ES_CONTINUOUS = [uint32]2147483648
$ES_SYSTEM = [uint32]1

Write-Host "Keeping the PC awake. Press Ctrl+C to stop."

try {
    while ($true) {
        $null = $power::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM)
        Start-Sleep -Seconds 60
    }
} finally {
    $null = $power::SetThreadExecutionState($ES_CONTINUOUS)
}
