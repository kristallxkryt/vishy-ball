# Read-only preparation of the FIPI bank for all supported subjects.
# This script creates local review queues and reports. It never writes to SQLite.
# Compatible with Windows PowerShell 5.1.
param(
    [ValidateRange(1, 5000)]
    [int]$Limit = 100,
    [ValidateRange(1, 60)]
    [int]$DelaySeconds = 2
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    Write-Error "Python virtual environment not found. Run scripts\setup_windows.ps1 first."
    exit 1
}

$RunId = Get-Date -Format "yyyyMMdd-HHmmss"
$RunDir = Join-Path $env:TEMP "vishy-ball-fipi-review-$RunId"
$ReviewDir = Join-Path $RunDir "queues"
$Classifications = Join-Path $RunDir "fipi-auto-classifications.json"
$QualityReport = Join-Path $RunDir "fipi-quality-gate.json"

New-Item -ItemType Directory -Path $RunDir -Force | Out-Null

Write-Host "Step 1/3: Read-only inventory of all 16 FIPI subjects..."
& $Python (Join-Path $PSScriptRoot "import_fipi_bank.py") --subjects all --limit $Limit --delay $DelaySeconds --export-review-dir $ReviewDir --metadata-only
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Step 2/3: Conservative automatic classification..."
& $Python (Join-Path $PSScriptRoot "auto_classify_fipi.py") --input-dir $ReviewDir --oral-classifications (Join-Path $RepoRoot "data\bank\fipi_oral_classifications.json") --output $Classifications
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Step 3/3: Validate official structure, mappings, rubrics and oral exclusions..."
& $Python (Join-Path $PSScriptRoot "validate_fipi_quality.py") --structure (Join-Path $RepoRoot "data\bank\exam_structure_2027.json") --classifications $Classifications --rubrics (Join-Path $RepoRoot "data\bank\fipi_rubrics_2027.json") --oral-classifications (Join-Path $RepoRoot "data\bank\fipi_oral_classifications.json") --queues-dir $ReviewDir --report $QualityReport
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Read-only FIPI preparation completed."
Write-Host "Review queues: $ReviewDir"
Write-Host "Classifications: $Classifications"
Write-Host "Quality report: $QualityReport"
Write-Host "No SQLite database was modified. No tasks were imported."
