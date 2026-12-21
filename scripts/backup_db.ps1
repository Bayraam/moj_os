$root = Split-Path -Parent $PSScriptRoot
$backupDir = Join-Path $root "backups"
$keep = 14
$stamp = Get-Date -Format "yyyy-MM-dd_HH-mm"

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

$dbs = @("moj_os.db", "reminders.db")
$backedUp = 0

foreach ($name in $dbs) {
    $src = Join-Path $root "data\$name"
    if (Test-Path $src) {
        $base = [System.IO.Path]::GetFileNameWithoutExtension($name)
        $target = Join-Path $backupDir ($base + "_" + $stamp + ".db")
        Copy-Item $src $target -ErrorAction Stop
        Write-Host "Backup sacuvan: $target"
        $backedUp++
    }
    else {
        Write-Host "Upozorenje - baza nije pronadjena: $src"
    }
}

if ($backedUp -eq 0) {
    exit 1
}

foreach ($name in $dbs) {
    $base = [System.IO.Path]::GetFileNameWithoutExtension($name)
    $pattern = $base + "_*.db"
    Get-ChildItem -Path $backupDir -Filter $pattern |
        Sort-Object LastWriteTime -Descending |
        Select-Object -Skip $keep |
        Remove-Item -Force
}
