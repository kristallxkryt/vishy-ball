#requires -Version 5.1
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Parent = Split-Path -Parent $ProjectRoot
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$BackupRoot = Join-Path $Parent "vishy-ball-backups"
$BackupDir = Join-Path $BackupRoot $Stamp

# Stop backend/frontend before running this script so SQLite WAL files are stable.
$Patterns = @("*.db", "*.db-wal", "*.db-shm", "*.db-journal", "*.sqlite", "*.sqlite-wal", "*.sqlite-shm", "*.sqlite3")
$Files = foreach ($Pattern in $Patterns) {
    Get-ChildItem -LiteralPath $ProjectRoot -File -Filter $Pattern -ErrorAction SilentlyContinue
}
$Files = $Files | Sort-Object FullName -Unique

if (-not $Files) {
    Write-Host "В корне проекта не найдено файлов SQLite. Резервная копия не создавалась."
    exit 0
}

New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
foreach ($File in $Files) {
    Copy-Item -LiteralPath $File.FullName -Destination (Join-Path $BackupDir $File.Name)
}

Write-Host "Резервная копия SQLite создана:" -ForegroundColor Green
Write-Host $BackupDir
Write-Host "Исходные базы не изменялись и не удалялись."
