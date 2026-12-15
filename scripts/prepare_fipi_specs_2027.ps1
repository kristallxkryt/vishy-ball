# Run the official FIPI specification preparation pipeline.
# All downloaded files and reports stay in the Windows TEMP directory.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$Output = Join-Path $env:TEMP "vishy-ball-fipi-2027"

if (-not (Test-Path $Python)) {
    Write-Error "Python virtual environment not found. Run scripts\setup_windows.ps1 first."
    exit 1
}

Write-Host "Step 1/3: Download official FIPI 2027 archives..."
& $Python (Join-Path $PSScriptRoot "download_fipi_specs_2027.py") --output $Output
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Step 2/3: Extract searchable text from specification PDFs..."
& $Python (Join-Path $PSScriptRoot "extract_fipi_spec_text.py") --input $Output
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Step 3/3: Build evidence report for official exam positions..."
& $Python (Join-Path $PSScriptRoot "analyze_fipi_spec_positions.py") --input $Output
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Preparation completed."
Write-Host "Report: $Output\position_evidence_report.json"
Write-Host "No SQLite database or task bank was modified."
