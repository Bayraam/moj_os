$root = Split-Path -Parent $PSScriptRoot
$db = Join-Path $root "data\moj_os.db"
$backupDir = Join-Path $root "backups"

if (-not (Test-Path $db)) {
    Write-Host "Baza nije pronadjena: $db"
    exit 1
}

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp = Get-Date -Format "yyyy-MM-dd_HH-mm"
$target = Join-Path $backupDir "moj_os_$stamp.db"

Copy-Item $db $target
Write-Host "Backup sacuvan: $target"
