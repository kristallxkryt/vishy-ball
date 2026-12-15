#requires -Version 5.1
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "== Высший балл: подготовка Windows-окружения ==" -ForegroundColor Cyan

$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python) {
    throw "Python не найден. Установи Python 3.11+ и включи Add Python to PATH."
}
$PythonVersion = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$VersionParts = $PythonVersion.Split('.')
if ([int]$VersionParts[0] -lt 3 -or ([int]$VersionParts[0] -eq 3 -and [int]$VersionParts[1] -lt 11)) {
    throw "Нужен Python 3.11 или новее. Сейчас: $PythonVersion"
}

$Node = Get-Command node -ErrorAction SilentlyContinue
$Npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $Node -or -not $Npm) {
    throw "Node.js 20.9+ и npm не найдены. Установи Node.js LTS, затем перезапусти PowerShell."
}
$NodeVersion = (& node -p "process.versions.node").Trim()
$NodeParts = $NodeVersion.Split('.')
if ([int]$NodeParts[0] -lt 20 -or ([int]$NodeParts[0] -eq 20 -and [int]$NodeParts[1] -lt 9)) {
    throw "Нужен Node.js 20.9 или новее. Сейчас: $NodeVersion"
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Создаю Python-окружение..."
    & python -m venv .venv
}
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

Write-Host "Устанавливаю backend-зависимости..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Не удалось обновить pip." }
& $VenvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Не удалось установить Python-зависимости." }

Write-Host "Проверяю структуру экзамена (только чтение файлов)..."
& $VenvPython scripts/validate_exam_structure.py
if ($LASTEXITCODE -ne 0) { throw "Проверка структуры ЕГЭ завершилась ошибкой." }

Write-Host "Устанавливаю frontend-зависимости..."
Push-Location (Join-Path $ProjectRoot "frontend")
try {
    & npm install
    if ($LASTEXITCODE -ne 0) { throw "npm install завершился ошибкой." }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Подготовка завершена. База SQLite не инициализировалась и не изменялась." -ForegroundColor Green
Write-Host "Запусти backend: .\.venv\Scripts\python.exe -m uvicorn main:app --reload"
Write-Host "Во втором окне: cd frontend; npm run dev"
Write-Host "Адрес сайта: http://localhost:3000"
