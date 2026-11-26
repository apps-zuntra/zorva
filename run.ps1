Write-Host "Starting AI Meeting Bot..." -ForegroundColor Cyan
if ($IsMacOS -or $IsLinux) {
    & "$PSScriptRoot/.venv/bin/python" "$PSScriptRoot/run.py"
} else {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\run.py"
}
