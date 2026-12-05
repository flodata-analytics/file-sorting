# Starts the sorter's two parts hidden in the background, then opens the dashboard.
# Their messages go to logs\backend.log and logs\dashboard.log (handy if something goes wrong).
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$logs = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$url = "http://localhost:5173"

function Test-Port($port) {
    [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

if (-not (Test-Path "$root\backend\.venv\Scripts\python.exe")) {
    Write-Host "Run setup.bat first." -ForegroundColor Red
    exit 1
}
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Host "Note: Claude Code was not found. Claude mode needs it; Keywords mode works without it."
}

if (Test-Port 8000) {
    Write-Host "The sorter is already running."
} else {
    Write-Host "Starting the PDF sorter in the background..."
    Start-Process -FilePath "$root\backend\.venv\Scripts\python.exe" `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000" `
        -WorkingDirectory "$root\backend" -WindowStyle Hidden `
        -RedirectStandardOutput "$logs\backend.log" -RedirectStandardError "$logs\backend-errors.log"
}
if (-not (Test-Port 5173)) {
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" `
        -WorkingDirectory "$root\frontend" -WindowStyle Hidden `
        -RedirectStandardOutput "$logs\dashboard.log" -RedirectStandardError "$logs\dashboard-errors.log"
}

# wait until both answer (up to 40 seconds), then open the browser
$deadline = (Get-Date).AddSeconds(40)
while (-not ((Test-Port 8000) -and (Test-Port 5173))) {
    if ((Get-Date) -gt $deadline) {
        Write-Host "It did not start. The last messages were:" -ForegroundColor Red
        Get-ChildItem "$logs\*.log" | ForEach-Object { Write-Host "--- $($_.Name)"; Get-Content $_ -Tail 8 }
        exit 1
    }
    Start-Sleep -Milliseconds 500
}
Start-Process $url
Write-Host "Running in the background at $url  (to stop it, double-click stop.bat)"
Start-Sleep -Seconds 3  # time to read the message before this window closes
