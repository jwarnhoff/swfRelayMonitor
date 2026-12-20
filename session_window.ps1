# Runs one Claude session in this window, and closes the window when it's finished.
# Started by the Relay Monitor. The -Close file appears when the session says it's
# finished (see stop_hook.py), or when Stop is clicked (then it contains "stop").
# Arguments: the window's title, the settings file and the close file. All the others go
# to claude as they are. There's no param() block on purpose: PowerShell would otherwise
# take arguments such as -n for itself.
$Title, $Settings, $Close, $ClaudeArgs = $args
$Nudges = [IO.Path]::ChangeExtension($Close, '.nudges')  # the count stop_hook.py keeps
$Inbox = [IO.Path]::ChangeExtension($Close, '.inbox')  # the messages it has pointed to
$SessionGone = 44  # SESSION_GONE in relay_launch.py

# Keep an error readable until a key is pressed or Stop is clicked.
function Wait-BeforeClosing {
    Write-Host 'Press any key to close this window.'
    while (-not [Console]::KeyAvailable -and -not (Test-Path -LiteralPath $Close)) {
        Start-Sleep -Milliseconds 200
    }
}

# True if Claude just said that the conversation it had to resume doesn't exist. Its exit
# code is the same as for other errors, so look for its message on the screen.
function Test-SessionGone {
    if ($ClaudeArgs[0] -ne '--resume') { return $false }
    try {
        $screen = $Host.UI.RawUI
        $bottom = $screen.CursorPosition.Y
        $area = New-Object System.Management.Automation.Host.Rectangle(
            0, [Math]::Max(0, $bottom - 50), ($screen.BufferSize.Width - 1), $bottom)
        $text = -join ($screen.GetBufferContents($area) | ForEach-Object { $_.Character })
        return $text.Contains("No conversation found with session ID: $($ClaudeArgs[1])")
    } catch {
        return $false  # then it's shown as any other error
    }
}

$Host.UI.RawUI.WindowTitle = $Title
$code = 1
try {
    # Start-Process puts the arguments in one line without quotes, so add them here.
    $quoted = $ClaudeArgs | ForEach-Object { "`"$_`"" }
    $claude = Start-Process claude -ArgumentList $quoted -NoNewWindow -PassThru -ErrorAction Stop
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
        if (Test-SessionGone) {
            $code = $SessionGone
            Write-Host "`nThis session no longer exists." -ForegroundColor Red
            Write-Host 'To go on with a new one, close this window and click Start fresh in the Relay Monitor.'
        } else {
            Write-Host "`nClaude ended with exit code $code." -ForegroundColor Red
        }
        Wait-BeforeClosing
    }
} catch {
    Write-Host "Claude couldn't be started: $_" -ForegroundColor Red
    Wait-BeforeClosing
} finally {
    Remove-Item -LiteralPath $Settings, $Close, $Nudges, $Inbox -ErrorAction SilentlyContinue
}
exit $code
