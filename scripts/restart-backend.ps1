# Restart local backend on http://127.0.0.1:8080
# Stop the old listener on 8080, start scripts\launch.py, then wait for /api/v1/health.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$port = 8080
$healthUrl = "http://127.0.0.1:$port/api/v1/health"

Write-Host "Stopping old backend on port $port ..."
Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2

Write-Host 'Starting backend (HTTP, port 8080) ...'
$logs = Join-Path $root 'data\logs'
if (-not (Test-Path $logs)) { New-Item -ItemType Directory -Path $logs -Force | Out-Null }
$outLog = Join-Path $logs 'launch.log'
$errLog = Join-Path $logs 'launch.err.log'

Start-Process (Join-Path $root '.venv\Scripts\python.exe') `
    -ArgumentList 'scripts\launch.py', '--no-browser', '--port', "$port" `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput $outLog `
    -RedirectStandardError $errLog

Write-Host 'Waiting for health check ...'
$ok = $false
for ($i = 0; $i -lt 25; $i++) {
    Start-Sleep -Seconds 1
    try {
        $h = Invoke-RestMethod $healthUrl -TimeoutSec 2
        if ($h.status -eq 'ok') {
            $ok = $true
            Write-Host ''
            Write-Host "Ready: http://127.0.0.1:$port  status=$($h.status) mode=$($h.mode)"
            break
        }
    } catch {
        # Service is still starting.
    }
}

if (-not $ok) {
    Write-Host ''
    Write-Host "Backend did not become ready. Check logs: data\logs\launch.err.log / launch.log" -ForegroundColor Red
    if (Test-Path $errLog) {
        Get-Content -LiteralPath $errLog -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
    }
    exit 1
}