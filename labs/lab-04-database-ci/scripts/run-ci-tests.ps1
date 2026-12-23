param(
    [switch]$KeepEnvironment
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$ComposeFile = Join-Path $RepoRoot "labs\lab-04-database-ci\docker-compose.ci.yml"
$TestDirectory = Join-Path $RepoRoot "labs\lab-04-database-ci\tests"

Push-Location $RepoRoot

$ExitCode = 0

try {
    if (-not $env:DB_PASSWORD) {
        throw "DB_PASSWORD environment variable is required."
    }

    Write-Host "`n=== Lab 04: Database CI ===" -ForegroundColor Cyan

    Write-Host "`n[1/5] Removing previous Lab 04 environment..." -ForegroundColor Yellow
    docker compose -f $ComposeFile down

    if ($LASTEXITCODE -ne 0) {
        throw "Failed to stop the previous Lab 04 environment."
    }

    Write-Host "`n[2/5] Starting fresh PostgreSQL database..." -ForegroundColor Yellow
    docker compose -f $ComposeFile up -d --wait db

    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL startup failed."
    }

    Write-Host "`n[3/5] Applying Flyway migrations..." -ForegroundColor Yellow
    docker compose -f $ComposeFile run --rm flyway migrate

    if ($LASTEXITCODE -ne 0) {
        throw "Flyway migration failed."
    }

    Write-Host "`n[4/5] Validating migration integrity..." -ForegroundColor Yellow
    docker compose -f $ComposeFile run --rm flyway validate

    if ($LASTEXITCODE -ne 0) {
        throw "Flyway validation failed."
    }

    Write-Host "`n[5/5] Running automated database tests..." -ForegroundColor Yellow
    python -m pytest $TestDirectory -v

    if ($LASTEXITCODE -ne 0) {
        throw "Database tests failed."
    }

    Write-Host "`nLAB 04 CI RESULT: PASSED" -ForegroundColor Green
}
catch {
    Write-Host "`nLAB 04 CI RESULT: FAILED" -ForegroundColor Red
    Write-Error $_
    $ExitCode = 1
}
finally {
    if (-not $KeepEnvironment) {
        Write-Host "`nCleaning up Lab 04 environment..." -ForegroundColor Yellow

        docker compose -f $ComposeFile down

        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Lab 04 cleanup encountered an error."
            $ExitCode = 1
        }
    }
    else {
        Write-Host "`nKeeping Lab 04 environment for inspection." -ForegroundColor Cyan
    }

    Pop-Location
}

exit $ExitCode
