$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Lenovo\office-agent\_stock_out\clean_rogue.log'
function Log($m) { Add-Content -Path $log -Value ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m) -Encoding utf8 }

Log ("rm2 elevated=" + ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))

$badDirs = @(
  'C:\Program Files (x86)\20w3lF5',
  'C:\Program Files (x86)\uKuvdw'
)
foreach ($d in $badDirs) {
  if (-not (Test-Path -LiteralPath $d)) { Log "already gone: $d"; continue }
  & takeown.exe /f $d /r /d y 2>&1 | Out-Null
  & icacls.exe $d /reset /t /c /q 2>&1 | Out-Null
  & icacls.exe $d /grant 'Administrators:(OI)(CI)F' /t /c /q 2>&1 | Out-Null
  Get-ChildItem -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object { try { $_.Attributes = 'Normal' } catch {} }
  try {
    Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction Stop
    Log "deleted dir: $d"
  } catch {
    Log "FAIL delete ${d} : $($_.Exception.Message)"
    & icacls.exe $d 2>&1 | ForEach-Object { Log ("  acl: " + $_) }
    Get-ChildItem -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object { Log ("  left item: " + $_.FullName) }
  }
}
Log "--- rm2 verify ---"
foreach ($d in ($badDirs + 'C:\Users\Public\L1eXUZ')) { if (Test-Path -LiteralPath $d) { Log "LEFT dir: $d" } else { Log "clean: $d" } }
Log "rm2 done"