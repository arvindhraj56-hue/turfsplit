# Start TurfSplit backend (port 8000) and frontend (port 5173) on Windows PowerShell
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Error "Backend venv not found. Run: python -m venv backend\.venv && backend\.venv\Scripts\pip install -r backend\requirements-dev.txt"
    exit 1
}

Write-Host "Starting TurfSplit API on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process -FilePath $python -ArgumentList "-m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000" -WorkingDirectory $backend

Write-Host "Starting TurfSplit frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory $frontend

Write-Host ""
Write-Host "Open http://localhost:5173" -ForegroundColor Yellow
Write-Host "Demo Manager:    manager@turfsplit.local / turf-manager-demo"
Write-Host "Demo Groundsman: grounds@turfsplit.local / turf-grounds-demo"
