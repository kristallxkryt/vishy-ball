# Run the official FIPI specification preparation pipeline.
# All downloaded files and reports stay in the Windows TEMP directory.
# Partial FIPI outages must not prevent processing documents that downloaded successfully.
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
$DownloadExitCode = $LASTEXITCODE

$Manifest = Join-Path $Output "manifest.json"
if (-not (Test-Path $Manifest)) {
    Write-Error "FIPI manifest was not created. Download stage cannot continue."
    exit 1
}
if ($DownloadExitCode -ne 0) {
    Write-Warning "Some FIPI archives could not be downloaded. Continuing with available archives."
}

Write-Host "Step 2/3: Extract searchable text from available specification PDFs..."
& $Python (Join-Path $PSScriptRoot "extract_fipi_spec_text.py") --input $Output
$ExtractExitCode = $LASTEXITCODE

$TextReport = Join-Path $Output "specification_text_report.json"
if (-not (Test-Path $TextReport)) {
    Write-Error "Specification text report was not created. Cannot build position evidence."
    exit 1
}
if ($ExtractExitCode -ne 0) {
    Write-Warning "Some PDF files could not be extracted. Continuing with successfully processed documents."
}

Write-Host "Step 3/3: Build evidence report for official exam positions..."
& $Python (Join-Path $PSScriptRoot "analyze_fipi_spec_positions.py") --input $Output
$AnalyzeExitCode = $LASTEXITCODE

$PositionReport = Join-Path $Output "position_evidence_report.json"
if (-not (Test-Path $PositionReport)) {
    Write-Error "Position evidence report was not created."
    exit 1
}

Write-Host "Preparation pipeline finished."
Write-Host "Manifest: $Manifest"
Write-Host "Text report: $TextReport"
Write-Host "Position report: $PositionReport"
Write-Host "No SQLite database or task bank was modified."

if ($DownloadExitCode -ne 0 -or $ExtractExitCode -ne 0 -or $AnalyzeExitCode -ne 0) {
    Write-Warning "Pipeline produced partial results. Review manifest.json and specification_text_report.json before using the evidence."
    exit 1
}
exit 0
