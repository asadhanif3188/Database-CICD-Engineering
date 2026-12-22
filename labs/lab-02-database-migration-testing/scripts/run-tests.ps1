
# Lab 02 - Database Migration Testing
# Execute the complete pytest integration test suite.

$ErrorActionPreference = "Stop"

$LabRoot = Split-Path -Parent $PSScriptRoot
$PytestConfig = Join-Path $LabRoot "pytest.ini"
$TestDirectory = Join-Path $LabRoot "tests"

Write-Host "========================================"
Write-Host " Lab 02 - Database Migration Test Suite"
Write-Host "========================================"

Write-Host "Lab directory: $LabRoot"
Write-Host "Test directory: $TestDirectory"

python -m pytest -c $PytestConfig $TestDirectory

if ($LASTEXITCODE -ne 0) {
    Write-Error "Lab 02 test suite failed."
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "All Lab 02 tests passed successfully." -ForegroundColor Green
