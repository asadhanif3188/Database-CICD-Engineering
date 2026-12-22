
# Lab 02 - Database Verification
# Assert expected PostgreSQL and Flyway state.

$ErrorActionPreference = "Stop"

$Database = "migration_test_db"
$Container = "db-cicd-lab02-postgres"

function Invoke-DatabaseQuery {
    param([string]$Query)

    $Result = docker exec $Container psql `
        -U lab02_user `
        -d $Database `
        -t `
        -A `
        -c $Query

    if ($LASTEXITCODE -ne 0) {
        throw "Database query failed."
    }

    return ($Result -join "").Trim()
}

Write-Host "========================================"
Write-Host " Lab 02 - Database Verification"
Write-Host "========================================"

Write-Host "`n[1/4] Checking PostgreSQL connectivity..."

docker exec $Container pg_isready -U lab02_user -d $Database

if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL is not ready."
}

Write-Host "`n[2/4] Checking Flyway migration history..."

$MigrationState = Invoke-DatabaseQuery `
    "SELECT COUNT(*) || '|' || COUNT(*) FILTER (WHERE success) || '|' || MAX(version) FROM flyway_schema_history;"

if ($MigrationState -ne "5|5|5") {
    throw "Unexpected Flyway migration state: $MigrationState"
}

Write-Host "PASS: Five migrations applied successfully."

Write-Host "`n[3/4] Checking application tables..."

$TableCount = Invoke-DatabaseQuery `
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN ('customers', 'products', 'orders', 'order_items');"

if ($TableCount -ne "4") {
    throw "Expected four application tables. Found: $TableCount"
}

Write-Host "PASS: All four application tables exist."

Write-Host "`n[4/4] Checking customer email constraints..."

$EmailNullable = Invoke-DatabaseQuery `
    "SELECT is_nullable FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'customers' AND column_name = 'email';"

if ($EmailNullable -ne "NO") {
    throw "Customer email column is not NOT NULL."
}

$UniqueConstraint = Invoke-DatabaseQuery `
    "SELECT COUNT(*) FROM pg_constraint WHERE conrelid = 'customers'::regclass AND conname = 'uq_customers_email' AND contype = 'u';"

if ($UniqueConstraint -ne "1") {
    throw "Customer email unique constraint is missing."
}

Write-Host "PASS: Customer email constraints are correct."

Write-Host "`nAll database verification checks passed." -ForegroundColor Green
