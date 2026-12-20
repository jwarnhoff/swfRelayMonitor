# Runs one Claude session in this window, and closes the window when it's finished.
# Started by the Relay Monitor. The -Close file appears when the session says it's
# finished (see stop_hook.py), or when Stop is clicked (then it contains "stop").
# Arguments that aren't listed here go to claude as they are.
param(
    [Parameter(Mandatory)][string]$Title,
    [Parameter(Mandatory)][string]$Session,
    [Parameter(Mandatory)][string]$Mode,
    [Parameter(Mandatory)][string]$Settings,
    [Parameter(Mandatory)][string]$Close,
    [Parameter(Mandatory)][string]$Prompt,
    [Parameter(ValueFromRemainingArguments)][string[]]$ClaudeArgs
)
$Nudges = [IO.Path]::ChangeExtension($Close, '.nudges')  # the count stop_hook.py keeps

# Keep an error readable until a key is pressed or Stop is clicked.
function Wait-BeforeClosing {
    Write-Host 'Press any key to close this window.'
    while (-not [Console]::KeyAvailable -and -not (Test-Path -LiteralPath $Close)) {
        Start-Sleep -Milliseconds 200
    }
}

$Host.UI.RawUI.WindowTitle = $Title
$code = 1
try {
    # The prompt comes last, after --settings: a flag that takes a list would swallow it.
    $arguments = @('--resume', $Session, '--permission-mode', $Mode)
    if ($ClaudeArgs) { $arguments += $ClaudeArgs }
    $arguments += '--settings', "`"$Settings`"", "`"$Prompt`""
    $claude = Start-Process claude -ArgumentList $arguments -NoNewWindow -PassThru -ErrorAction Stop
    $null = $claude.Handle  # without this, ExitCode stays empty
    $closing = $false
    while (-not $claude.WaitForExit(500)) {
        if (Test-Path -LiteralPath $Close) {
            $closing = $true
            # Finished: leave the last message on screen for a moment.
            if ((Get-Content -LiteralPath $Close -Raw) -ne 'stop') { Start-Sleep -Seconds 5 }
            Stop-Process -InputObject $claude -Force -ErrorAction SilentlyContinue
            $claude.WaitForExit()
            break
        }
    }
    $code = if ($closing) { 0 } else { $claude.ExitCode }
    if ($code -ne 0) {
        Write-Host "`nClaude ended with exit code $code." -ForegroundColor Red
        Wait-BeforeClosing
    }
} catch {
    Write-Host "Claude couldn't be started: $_" -ForegroundColor Red
    Wait-BeforeClosing
} finally {
    Remove-Item -LiteralPath $Settings, $Close, $Nudges -ErrorAction SilentlyContinue
}
exit $code
