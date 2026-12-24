# 清理伪装成安全软件的常驻挖矿/后门程序（需要管理员权限）
# 由诊断脚本生成：这些程序随机命名、放在 Program Files (x86)/Public 随机目录、
# 通过计划任务和 HKLM Run 项伪装成 "Tencent/Alibaba/MicrosoftEdgeUpdate" 自启。
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Lenovo\office-agent\_stock_out\clean_rogue.log'
function Log($m) { Add-Content -Path $log -Value ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m) -Encoding utf8 }

Log ("elevated=" + ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))

$badDirs = @(
  'C:\Program Files (x86)\20w3lF5',
  'C:\Program Files (x86)\uKuvdw',
  'C:\Users\Public\L1eXUZ'
)
$badRegex = '20w3lF5|uKuvdw|L1eXUZ|2e46eae9|3WtzurTU|MiePFZ|83830880'

# 1) 计划任务：凡是动作指向这些目录的，全部注销
Get-ScheduledTask -ErrorAction SilentlyContinue | ForEach-Object {
  $t = $_
  $ex = ($t.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '
  if ($ex -match $badRegex) {
    try { Unregister-ScheduledTask -TaskName $t.TaskName -TaskPath $t.TaskPath -Confirm:$false -ErrorAction Stop; Log "unregistered task: $($t.TaskPath)$($t.TaskName) [$ex]" }
    catch { Log "FAIL task $($t.TaskName): $($_.Exception.Message)" }
  }
}

# 2) 注册表自启动项
$runKeys = @(
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run',
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\RunOnce',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce',
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run',
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
)
foreach ($k in $runKeys) {
  if (-not (Test-Path $k)) { continue }
  $props = (Get-ItemProperty $k).PSObject.Properties | Where-Object { $_.Name -notmatch '^PS' }
  foreach ($p in $props) {
    if ("$($p.Value)" -match $badRegex) {
      try { Remove-ItemProperty -Path $k -Name $p.Name -ErrorAction Stop; Log "removed run value: $k :: $($p.Name) = $($p.Value)" }
      catch { Log "FAIL run value $k :: $($p.Name): $($_.Exception.Message)" }
    }
  }
}

# 3) 结束进程
foreach ($n in @('2e46eae9','3WtzurTU','MiePFZ','83830880','uKuvdw')) {
  Get-Process -Name $n -ErrorAction SilentlyContinue | ForEach-Object {
    try { Stop-Process -Id $_.Id -Force -ErrorAction Stop; Log "killed $($_.ProcessName) pid=$($_.Id)" } catch { Log "FAIL kill ${n}: $($_.Exception.Message)" }
  }
}

# 4) 删除安装目录（先清只读属性）
foreach ($d in $badDirs) {
  if (Test-Path -LiteralPath $d) {
    try {
      Get-ChildItem -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object { try { $_.Attributes = 'Normal' } catch {} }
      Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction Stop
      Log "deleted dir: $d"
    } catch { Log "FAIL delete $d : $($_.Exception.Message)" }
  }
}

# 5) 复查
Log "--- verify ---"
Get-ScheduledTask -ErrorAction SilentlyContinue | ForEach-Object { $ex = ($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '; if ($ex -match $badRegex) { Log "LEFT task: $($_.TaskName) -> $ex" } }
Get-Process | Where-Object { $_.ProcessName -match '^(2e46eae9|3WtzurTU|MiePFZ|83830880|uKuvdw)$' } | ForEach-Object { Log "LEFT proc: $($_.ProcessName) pid=$($_.Id)" }
foreach ($d in $badDirs) { if (Test-Path -LiteralPath $d) { Log "LEFT dir: $d" } }
Log "done"