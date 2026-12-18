$root = Split-Path -Parent $PSScriptRoot
$db = Join-Path $root "data\moj_os.db"
$backupDir = Join-Path $root "backups"
$keep = 14

if (-not (Test-Path $db)) {
    Write-Host "Baza nije pronadjena: $db"
    exit 1
}

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp = Get-Date -Format "yyyy-MM-dd_HH-mm"
$target = Join-Path $backupDir "moj_os_$stamp.db"

Copy-Item $db $target -ErrorAction Stop
Write-Host "Backup sacuvan: $target"

Get-ChildItem -Path $backupDir -Filter "moj_os_*.db" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip $keep |
    Remove-Item -Force
