$ErrorActionPreference = "Stop"

$Container = "db-cicd-lab03-postgres"
$DatabaseUser = "lab03_user"

function Invoke-DatabaseQuery {
    param(
        [string]$Database,
        [string]$Sql
    )

    $Result = docker exec $Container psql `
        -X -A -t `
        -U $DatabaseUser `
        -d $Database `
        -c $Sql

    if ($LASTEXITCODE -ne 0) {
        throw "Database query failed for $Database"
    }

    return ($Result -join "").Trim()
}

function Assert-DatabaseValue {
    param(
        [string]$Description,
        [string]$Actual,
        [string]$Expected
    )

    if ($Actual -ne $Expected) {
        throw "$Description failed. Expected '$Expected', got '$Actual'."
    }

    Write-Host "[PASS] $Description : $Actual" -ForegroundColor Green
}

Write-Host "`n=== Lab 03: Database Verification ===" -ForegroundColor Cyan

# PostgreSQL connectivity and version
$PostgresVersion = Invoke-DatabaseQuery `
    -Database "lab03_db" `
    -Sql "SHOW server_version;"

Write-Host "PostgreSQL version: $PostgresVersion"

# Main database
Write-Host "`n=== Main Database ===" -ForegroundColor Cyan

$Version = Invoke-DatabaseQuery "lab03_db" `
    "SELECT version FROM flyway_schema_history WHERE success ORDER BY installed_rank DESC LIMIT 1;"

$Count = Invoke-DatabaseQuery "lab03_db" `
    "SELECT COUNT(*) FROM customers;"

$InvalidNames = Invoke-DatabaseQuery "lab03_db" `
    "SELECT COUNT(*) FROM customers WHERE first_name IS NULL OR last_name IS NULL;"

$LegacyColumn = Invoke-DatabaseQuery "lab03_db" `
    "SELECT COUNT(*) FROM information_schema.columns WHERE table_name = 'customers' AND column_name = 'full_name';"

Assert-DatabaseValue "Main database version" $Version "6"
Assert-DatabaseValue "Main customer count" $Count "9"
Assert-DatabaseValue "Invalid customer names" $InvalidNames "0"
Assert-DatabaseValue "Legacy full_name column count" $LegacyColumn "0"

# Failure and recovery database
Write-Host "`n=== Failure / Recovery Database ===" -ForegroundColor Cyan

$Version = Invoke-DatabaseQuery "lab03_failure_db" `
    "SELECT version FROM flyway_schema_history WHERE success ORDER BY installed_rank DESC LIMIT 1;"

$Count = Invoke-DatabaseQuery "lab03_failure_db" `
    "SELECT COUNT(*) FROM customers;"

$InvalidDomains = Invoke-DatabaseQuery "lab03_failure_db" `
    "SELECT COUNT(*) FROM customers WHERE email_domain IS NULL OR btrim(email_domain) = '';"

$DuplicateEmails = Invoke-DatabaseQuery "lab03_failure_db" `
    "SELECT COUNT(*) FROM (SELECT lower(email) FROM customers GROUP BY lower(email) HAVING COUNT(*) > 1) AS duplicates;"

$UniqueIndex = Invoke-DatabaseQuery "lab03_failure_db" `
    "SELECT COUNT(*) FROM pg_indexes WHERE indexname = 'uq_customers_email_lower';"

Assert-DatabaseValue "Failure database version" $Version "9"
Assert-DatabaseValue "Failure database customer count" $Count "7"
Assert-DatabaseValue "Invalid email domains" $InvalidDomains "0"
Assert-DatabaseValue "Case-insensitive duplicate groups" $DuplicateEmails "0"
Assert-DatabaseValue "Unique email index count" $UniqueIndex "1"

# Contract database
Write-Host "`n=== Contract Database ===" -ForegroundColor Cyan

$Version = Invoke-DatabaseQuery "lab03_contract_db" `
    "SELECT version FROM flyway_schema_history WHERE success ORDER BY installed_rank DESC LIMIT 1;"

$Count = Invoke-DatabaseQuery "lab03_contract_db" `
    "SELECT COUNT(*) FROM customers;"

$LegacyColumn = Invoke-DatabaseQuery "lab03_contract_db" `
    "SELECT COUNT(*) FROM information_schema.columns WHERE table_name = 'customers' AND column_name = 'full_name';"

Assert-DatabaseValue "Contract database version" $Version "6"
Assert-DatabaseValue "Contract database customer count" $Count "5"
Assert-DatabaseValue "Legacy full_name column count" $LegacyColumn "0"

Write-Host "`nAll Lab 03 database verification checks passed." -ForegroundColor Green
