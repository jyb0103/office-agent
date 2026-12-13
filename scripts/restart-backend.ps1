# 重启本地后端（127.0.0.1:8000）
# 用法：在仓库根目录执行  pwsh -File scripts\restart-backend.ps1
# 它做三件事：停掉占着 8000 的进程 → 起一个新的 → 等健康检查通过再报结果。

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host '停止旧进程...'
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 3

Write-Host '启动后端...'
$logs = Join-Path $root 'data\logs'
if (-not (Test-Path $logs)) { New-Item -ItemType Directory -Path $logs -Force | Out-Null }

Start-Process (Join-Path $root '.venv\Scripts\python.exe') `
    -ArgumentList 'scripts\launch.py', '--no-browser' `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logs 'launch.log') `
    -RedirectStandardError (Join-Path $logs 'launch.err.log')

Write-Host '等待服务就绪（约 26 秒）...'
$ok = $false
for ($i = 0; $i -lt 13; $i++) {
    Start-Sleep -Seconds 2
    try {
        $h = Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 5
        if ($h.status -eq 'ok') {
            $ok = $true
            Write-Host ''
            Write-Host "就绪：sha=$($h.git_sha) live=$($h.git_sha_live) mode=$($h.mode)"
            break
        }
    } catch {
        # 还没起来，继续等
    }
}

if (-not $ok) {
    Write-Host ''
    Write-Host '等了 26 秒还没起来，看这个日志：data\logs\launch.err.log' -ForegroundColor Red
    exit 1
}
