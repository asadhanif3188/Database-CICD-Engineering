$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path

$SourceDir = Join-Path $RepoRoot "labs\lab-03-atomic-granular-changesets\migrations"
$TargetDir = Join-Path $RepoRoot "labs\lab-04-database-ci\fixtures\failure-migrations"

if (-not (Test-Path $SourceDir)) {
    throw "Canonical migration directory not found: $SourceDir"
}

$SourceFiles = Get-ChildItem $SourceDir -Filter "*.sql" -File

if ($SourceFiles.Count -eq 0) {
    throw "No SQL migration files found."
}

New-Item -ItemType Directory -Force $TargetDir | Out-Null

Get-ChildItem $TargetDir -Filter "*.sql" -File | Remove-Item -Force

foreach ($File in $SourceFiles) {
    Copy-Item $File.FullName (Join-Path $TargetDir $File.Name)
}

$TargetFiles = Get-ChildItem $TargetDir -Filter "*.sql" -File

if ($TargetFiles.Count -ne $SourceFiles.Count) {
    throw "Fixture count does not match canonical migration count."
}

foreach ($File in $SourceFiles) {
    $TargetFile = Join-Path $TargetDir $File.Name

    if ((Get-FileHash $File.FullName).Hash -ne (Get-FileHash $TargetFile).Hash) {
        throw "Fixture checksum mismatch: $($File.Name)"
    }
}

Write-Host "Prepared $($TargetFiles.Count) migration fixtures." -ForegroundColor Green
Write-Host "Source: $SourceDir"
Write-Host "Target: $TargetDir"

