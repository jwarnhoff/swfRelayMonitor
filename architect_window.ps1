# Runs the architect's Claude session in this window. Started by the Relay Monitor.
# Every argument goes to claude as it is. There's no param() block on purpose:
# PowerShell would otherwise take arguments such as -n for itself.
# Nothing closes this window by itself. It ends when you leave Claude.
$code = 1
try {
    & claude @args
    $code = $LASTEXITCODE
} catch {
    Write-Host "Claude couldn't be started: $_" -ForegroundColor Red
}
if ($code -ne 0) {
    Write-Host "`nClaude ended with exit code $code. Press any key to close this window." -ForegroundColor Red
    $null = [Console]::ReadKey($true)
}
exit $code
