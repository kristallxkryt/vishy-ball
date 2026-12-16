#requires -Version 5.1
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "== Vysshiy Ball: Windows environment setup ==" -ForegroundColor Cyan

$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python) {
    throw "Python not found. Install Python 3.11+ and enable Add Python to PATH."
}
$PythonVersion = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$VersionParts = $PythonVersion.Split('.')
if ([int]$VersionParts[0] -lt 3 -or ([int]$VersionParts[0] -eq 3 -and [int]$VersionParts[1] -lt 11)) {
    throw "Python 3.11 or newer is required. Detected: $PythonVersion"
}

$Node = Get-Command node -ErrorAction SilentlyContinue
$Npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $Node -or -not $Npm) {
    throw "Node.js 20.9+ and npm are required. Install Node.js LTS and restart PowerShell."
}
$NodeVersion = (& node -p "process.versions.node").Trim()
$NodeParts = $NodeVersion.Split('.')
if ([int]$NodeParts[0] -lt 20 -or ([int]$NodeParts[0] -eq 20 -and [int]$NodeParts[1] -lt 9)) {
    throw "Node.js 20.9 or newer is required. Detected: $NodeVersion"
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment..."
    & python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create Python virtual environment." }
}
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$VenvPythonVersion = (& $VenvPython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
$VenvVersionParts = $VenvPythonVersion.Split('.')
if ([int]$VenvVersionParts[0] -lt 3 -or ([int]$VenvVersionParts[0] -eq 3 -and [int]$VenvVersionParts[1] -lt 11)) {
    throw "The existing .venv uses Python $VenvPythonVersion. Python 3.11+ is required; recreate .venv only after backing up any local work."
}

Write-Host "Installing backend and local test dependencies..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not upgrade pip." }
& $VenvPython -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "Could not install Python and test dependencies." }

Write-Host "Validating exam structure (read-only)..."
& $VenvPython scripts/validate_exam_structure.py
if ($LASTEXITCODE -ne 0) { throw "Exam structure validation failed." }

Write-Host "Installing frontend dependencies..."
Push-Location (Join-Path $ProjectRoot "frontend")
try {
    & npm install
    if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Setup complete. The SQLite database was not initialized or modified." -ForegroundColor Green
Write-Host "Start backend: .\.venv\Scripts\python.exe -m uvicorn main:app --reload"
Write-Host "In a second window: cd frontend; npm run dev"
Write-Host "Website: http://localhost:3000"
