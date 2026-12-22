$ErrorActionPreference = "Stop"

$LabRoot = Split-Path -Parent $PSScriptRoot
$RepoRoot = Resolve-Path (Join-Path $LabRoot "..\..")

$Python = Join-Path $LabRoot ".venv\Scripts\python.exe"
$Tests = Join-Path $LabRoot "tests"

Write-Host "`n=== Lab 03: Database Migration Tests ===" -ForegroundColor Cyan

if (-not (Test-Path $Python)) {
    throw "Lab 03 virtual environment not found: $Python"
}

if (-not (Test-Path $Tests)) {
    throw "Test directory not found: $Tests"
}

Push-Location $RepoRoot

try {
    & $Python -m pytest $Tests -v

    if ($LASTEXITCODE -ne 0) {
        throw "Lab 03 tests failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}
