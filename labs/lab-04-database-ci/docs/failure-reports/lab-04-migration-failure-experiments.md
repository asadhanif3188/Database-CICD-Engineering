# Lab 04 — Migration Failure Experiments and Recovery

## Summary

**Execution date:** The exact date was not recorded. File timestamps suggest 2026-12-23.
**Database engine:** PostgreSQL 17.12
**Migration tool:** Flyway OSS 11.20.3
**Outcome:** Two failures reproduced and detected, and both recovered without rebuilding the database.

Two faults were introduced deliberately into copies of the Lab 03 migrations and run against an isolated database, `lab04_failure_db`. The first was a migration with invalid SQL. The second was a change to a migration that had already been applied.

| Experiment | Migration | Flyway command | Failure detected | Recovery | Result |
|---|---|---|---|---|---|
| [A — Invalid SQL](#experiment-a--invalid-sql-and-transactional-rollback-v9) | V9, not yet applied | `migrate` | SQLSTATE `42601` | V9 restored and retried; schema at V9 | PASS |
| [B — Checksum mismatch](#experiment-b--migration-checksum-mismatch-v8) | V8, already applied | `validate` | Checksum mismatch for version 8 | V8 restored; nine migrations validated | PASS |

Experiment B uses the database left by Experiment A, so they must be run in order.

### How to read this report

- **Expected** sections describe what the tools should do. They are not evidence.
- **Observed** sections contain results recorded when the lab was run by hand. Complete terminal logs are not stored in the repository.
- **Interpretation** sections contain conclusions drawn from those results.
- **Reproduction** sections contain commands for repeating the experiment. They are not a transcript of the original session.

The evidence tables use these labels:

| Label | Meaning |
|---|---|
| **Terminal output** | Reported directly by Flyway or PostgreSQL |
| **Database check** | Queried directly in PostgreSQL with Psycopg, independently of Flyway |
| **File hash** | SHA-256 calculated with PowerShell's `Get-FileHash` |
| **Not measured** | Expected, but not explicitly checked |

They also show where each command comes from. **Captured** commands were found in the operator's local PowerShell history, which is not stored in the repository. **Reconstructed** commands were written later from the repository files.

## Environment and Preconditions

### Migrations and fixtures

The [Lab 03 migrations](../../../lab-03-atomic-granular-changesets/migrations/) are the canonical source. Lab 04 copies them to [`fixtures/failure-migrations/`](../../fixtures/failure-migrations/), and faults are added only to those copies. The canonical files were not modified.

| Version | File |
|---|---|
| V1 | `V1__create_customers_table.sql` |
| V2 | `V2__add_customer_name_columns.sql` |
| V3 | `V3__backfill_customer_names.sql` |
| V4 | `V4__enforce_customer_name_requirements.sql` |
| V5 | `V5__allow_new_name_only_writes.sql` |
| V6 | `V6__drop_legacy_full_name_column.sql` |
| V7 | `V7__add_customer_account_status.sql` |
| V8 | `V8__enforce_case_insensitive_email_uniqueness.sql` |
| V9 | `V9__backfill_customer_email_domains.sql` |

During the experiments, the original files were backed up as `V8__original.sql` and `V9__original.sql` in `fixtures/`, one level above the fixture directory. Flyway does not see them there, so they could not conflict with the real V8 and V9. The backups were removed afterwards and are not stored in the repository. The reproduction commands create them again, and Git ignores them.

### Isolated database

[`docker-compose.failure.yml`](../../docker-compose.failure.yml) defines a separate Compose project:

| Item | Value |
|---|---|
| Compose project | `lab-04-database-ci-failure` |
| Database | `lab04_failure_db` |
| User | `lab04_user` |
| Host port | `127.0.0.1:5433` |
| Storage | `tmpfs`; the data is lost when the container stops |
| Images | PostgreSQL and Flyway, both pinned by digest |

### Requirements

- Docker with Docker Compose, and a free local port 5433.
- PowerShell, with the repository root as the current directory.
- `DB_PASSWORD`, the only required environment variable. Compose stops with an error if it is not set.
- Python is not needed for the commands below. The original database checks used Psycopg, which is listed in [`requirements.txt`](../../requirements.txt), but the reproduction uses `psql` inside the database container.

### Reproduction setup

Run this once per terminal. Choose any password; the database is disposable.

```powershell
$env:DB_PASSWORD = "<choose-a-local-password>"
```

```powershell
$LabPath     = ".\labs\lab-04-database-ci"
$ComposeFile = "$LabPath\docker-compose.failure.yml"
$FixtureDir  = "$LabPath\fixtures\failure-migrations"

function Invoke-LabFlyway {
    param([string]$Command)
    docker compose -f $ComposeFile run --rm flyway $Command
}

function Invoke-LabSql {
    param([string]$Sql)
    docker compose -f $ComposeFile exec -T db `
        psql -X -v ON_ERROR_STOP=1 -U lab04_user -d lab04_failure_db -c $Sql
}
```

> **Warning:** In an interactive terminal, PowerShell continues with the next pasted command after an error. Run the blocks one at a time and compare each result with the expected one.

## Experiment A — Invalid SQL and Transactional Rollback (V9)

### Objective

Show that when a migration fails, PostgreSQL undoes the statements that had already succeeded, and that the corrected migration can be retried on the same database.

### Preconditions

| Item | State |
|---|---|
| Database | `lab04_failure_db`, new and empty |
| Fixtures | Nine files copied from Lab 03 |
| V9 | Not yet applied; original backed up |

### Expected behaviour

V1–V8 are applied and V9 fails. PostgreSQL discards all the work done by V9, and Flyway records no V9 entry. After V9 is restored, a second `migrate` applies only V9.

### Failure injection

An invalid statement was added after the three valid statements in the V9 fixture:

```sql
ALTER TABLE customers
    ADD COLUMN email_domain VARCHAR(255);

UPDATE customers
SET email_domain = NULLIF(split_part(email, '@', 2), '');

ALTER TABLE customers
    ALTER COLUMN email_domain SET NOT NULL;

THIS IS DELIBERATELY INVALID SQL;
```

### Observed failure

| Item | Result |
|---|---|
| Migrations applied | V1–V8 |
| Migration failed | V9 |
| SQLSTATE | `42601` |
| Error | Syntax error at or near `THIS` |
| Flyway message | `Changes successfully rolled back.` |
| Exit code | Not captured during the original execution. |

### Observed state after the failure

These results come from direct database checks, not from Flyway's message.

| Check | Result |
|---|---|
| History: V1–V8 | All successful |
| History: V9 | No record |
| Schema: `email_domain` column | Absent |
| Data: customers | 5 preserved |

### Recovery

1. V9 was restored from its backup.
2. The SHA-256 hashes of the backup and the restored file were compared, and they matched. The hash values were not recorded.
3. `migrate` was run again on the same database. Flyway recognized version 8 and applied only V9.

V9 had never been applied, so editing and restoring it did not change the migration history. The exit code of the retry was not captured during the original execution.

### Observed state after recovery

These results also come from direct database checks.

| Check | Result |
|---|---|
| History | V1–V9, all successful |
| Schema: `email_domain` | Exists; `NOT NULL` |
| Data: customers | 5 preserved |
| Data: email domains | All five are `example.test` |

### Interpretation

The missing `email_domain` column is the important result. The statement that created it is valid and comes before the invalid one, so without a rollback the column would have remained. Because the history and the schema both stayed at V8, Flyway could continue from there.

The rollback and the recovery are separate. The rollback returned the database to a known state, but did not fix V9. Restoring the file fixed the cause, and the retry completed the deployment. The database did not have to be rebuilt, which matters for a database whose data cannot simply be recreated.

### Evidence

| Step | Evidence | Command |
|---|---|---|
| 1. Prepare the fixtures | Terminal output | Captured |
| 2. Back up V9 | No separate hash check of the backup found | Captured |
| 3. Inject invalid SQL | File content displayed | Captured |
| 4. Run `migrate` | Terminal output | Captured |
| 5. SQLSTATE `42601` | Terminal output | Captured with step 4 |
| 6. History after the failure | Database check | Reconstructed |
| 7. `email_domain` absent | Database check | Reconstructed |
| 8. Five customers remain | Database check | Reconstructed |
| 9. Restore V9 | File hash, with step 10 | Captured |
| 10. Compare SHA-256 hashes | File hash | Captured |
| 11. Retry `migrate` | Terminal output | Captured |
| 12. Final history, column and domains | Database check | Reconstructed |

### Reproduction

Prepare the fixtures and start a new database. The preparation script was added after the original run, which copied the files with `Copy-Item`. The script does the same and also compares the hashes.

> **Warning:** The script deletes the `.sql` files in `fixtures/failure-migrations/` before copying. The `down` command deletes any existing `lab04_failure_db`.

```powershell
& "$LabPath\scripts\prepare-failure-fixtures.ps1"
docker compose -f $ComposeFile down
docker compose -f $ComposeFile up -d --wait db
```

Expected: `Prepared 9 migration fixtures.` and a healthy database.

Back up V9, inject the fault and migrate:

```powershell
$V9       = "$FixtureDir\V9__backfill_customer_email_domains.sql"
$V9Backup = "$LabPath\fixtures\V9__original.sql"

Copy-Item $V9 $V9Backup -Force
Add-Content -Path $V9 -Value "`nTHIS IS DELIBERATELY INVALID SQL;"

Invoke-LabFlyway migrate
```

Expected: V1–V8 are applied and V9 fails with SQLSTATE `42601`.

Check the database directly:

```powershell
Invoke-LabSql "SELECT installed_rank, version, description, success FROM flyway_schema_history ORDER BY installed_rank;"
Invoke-LabSql "SELECT COUNT(*) AS column_count FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'customers' AND column_name = 'email_domain';"
Invoke-LabSql "SELECT COUNT(*) AS customer_count FROM customers;"
```

Expected: a history that ends at V8, a column count of 0 and a customer count of 5.

Restore V9 and compare the hashes:

```powershell
Copy-Item $V9Backup $V9 -Force

$OriginalHash = (Get-FileHash $V9Backup).Hash
$RestoredHash = (Get-FileHash $V9).Hash

if ($OriginalHash -ne $RestoredHash) {
    throw "V9 restoration verification failed."
}

Write-Host "V9 restored and verified."
```

Continue only after `V9 restored and verified.` Then retry on the same database:

```powershell
Invoke-LabFlyway migrate

Invoke-LabSql "SELECT installed_rank, version, description, success FROM flyway_schema_history ORDER BY installed_rank;"
Invoke-LabSql "SELECT column_name, is_nullable FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'customers' AND column_name = 'email_domain';"
Invoke-LabSql "SELECT customer_id, email, email_domain FROM customers ORDER BY customer_id;"
```

Expected: only V9 is applied, the history ends at V9, `email_domain` has `is_nullable` set to `NO`, and all five customers have `example.test`.

### Lesson

After a failed migration, check the actual schema, data and history before retrying. If the migration was rolled back completely and never applied, it can be corrected and run again on the same database.

## Experiment B — Migration Checksum Mismatch (V8)

### Objective

Show that Flyway detects a change to a migration that has already been applied, even if the change has no effect on the SQL.

### Preconditions

| Item | State |
|---|---|
| Database | `lab04_failure_db`, as left by Experiment A |
| Version | V9; all nine migrations applied |
| V8 | Already applied; original backed up and its hash checked |

### Expected behaviour

`validate` compares the local files with the checksums stored when they were applied, and fails for version 8. After the original file is restored, it passes. `validate` only checks; it does not run or repair migrations.

### Failure injection

A comment was added to the V8 fixture. The SQL statement was not changed:

```sql
-- Deliberate checksum mismatch experiment
```

| State | SHA-256 |
|---|---|
| Original V8 | `5B8BFC765F610C7E803E1A83C972857B7864F5A9E3E56F2C55222FCCDAFD0D55` |
| Modified V8 | `0C7870B52FF78246119B8768BDC24258E93072AC827D798A9877EF03CAC3B293` |

### Observed failure

| Item | Result |
|---|---|
| Flyway message | `Validate failed: Migrations have failed validation` |
| Cause | Migration checksum mismatch for migration version 8 |
| Checksum applied to the database | `-1838146585` |
| Checksum resolved locally | `591069935` |
| Exit code | Not captured during the original execution. |

### Recovery

1. V8 was restored from its backup.
2. The SHA-256 hash of the restored file matched the original.
3. `validate` was run again.

`flyway repair` was not used. It would have updated the stored checksum to accept the modified file, instead of restoring the file that had actually been applied.

### Observed result after recovery

| Item | Result |
|---|---|
| Flyway message | `Successfully validated 9 migrations` |
| Restored V8 | SHA-256 matches the original |
| Exit code | Not captured during the original execution. |

**The migration history was not queried before and after this experiment.** `validate` does not modify the history, and the successful second validation shows that the stored checksums matched the restored files. Neither is an independent database check that the history remained unchanged.

### Interpretation

The change was harmless as SQL, but Flyway cannot know that. It compares content, not meaning. Any difference shows that the file in the repository is no longer the one that was run, so a new environment could be built differently from the existing one.

**Why the two kinds of checksum differ.** They are separate calculations with separate purposes, so their values cannot be compared with each other:

| | PowerShell `Get-FileHash` | Flyway checksum |
|---|---|---|
| Algorithm | SHA-256 | CRC32 |
| Format | 64 hexadecimal characters | Signed 32-bit integer, so it can be negative |
| Input | Every byte of the file | The text, line by line, without line endings |
| Used here to | Confirm that a file was restored exactly | Compare a local migration with the applied one |

As a result, converting a file from CRLF to LF line endings changes its SHA-256 hash, but not its Flyway checksum.

### Evidence

| Step | Evidence | Command |
|---|---|---|
| 1. All nine migrations applied | Database check, from Experiment A | Reconstructed |
| 2. Back up V8 | File hash | Captured |
| 3. Add the comment | File hash | Captured |
| 4. Compare original and modified hashes | File hash | Captured |
| 5. Run `validate` | Terminal output | Captured |
| 6. Checksum mismatch | Terminal output | Captured with step 5 |
| 7. Restore V8 | File hash, with step 8 | Captured |
| 8. Compare restored hash | File hash | Captured |
| 9. Run `validate` again | Terminal output | Captured |
| 10. Nine migrations validated | Terminal output | Captured with step 9 |
| History unchanged | Not measured | None |

### Reproduction

Run this in the same terminal, directly after Experiment A. Back up V8 and add the comment:

```powershell
$V8       = "$FixtureDir\V8__enforce_case_insensitive_email_uniqueness.sql"
$V8Backup = "$LabPath\fixtures\V8__original.sql"

Copy-Item $V8 $V8Backup -Force
$OriginalHash = (Get-FileHash $V8).Hash

Add-Content $V8 "`n-- Deliberate checksum mismatch experiment"
$ModifiedHash = (Get-FileHash $V8).Hash

Write-Host "Original V8 hash: $OriginalHash"
Write-Host "Modified V8 hash: $ModifiedHash"

Invoke-LabFlyway validate
```

Expected: two different hashes, then a checksum mismatch for version 8. The SHA-256 values match the recorded ones only if the files have CRLF line endings, as they did in the original run.

Restore V8 and validate again:

```powershell
Copy-Item $V8Backup $V8 -Force
$RestoredHash = (Get-FileHash $V8).Hash

if ($OriginalHash -ne $RestoredHash) {
    throw "V8 restoration verification failed."
}

Write-Host "V8 restored and verified."

Invoke-LabFlyway validate
```

Expected: `V8 restored and verified.`, then `Successfully validated 9 migrations`.

To close the evidence gap in a new run, execute this query before the injection and after the recovery, and compare the results:

```powershell
Invoke-LabSql "SELECT installed_rank, version, checksum, installed_on, success FROM flyway_schema_history ORDER BY installed_rank;"
```

### Lesson

Treat an applied migration as part of the deployment history. If it was changed by mistake, restore the original. If a change is really needed, add a new migration.

## Fixture Integrity and Cleanup

After both experiments, the failure environment was removed and the fixtures were compared with the canonical migrations by SHA-256 hash.

| Check | Result | Evidence |
|---|---|---|
| V1–V9 fixtures match Lab 03 | All nine match | File hash |
| Failure database container | Removed | Terminal output |
| Failure Compose network | Removed | Terminal output |

The original commands for both steps were captured. The hash comparison below is a shorter, reconstructed version:

```powershell
docker compose -f $ComposeFile down

$SourceDir = ".\labs\lab-03-atomic-granular-changesets\migrations"

Get-ChildItem $SourceDir -Filter "*.sql" | ForEach-Object {
    $Fixture = Join-Path $FixtureDir $_.Name
    $Match = (Test-Path $Fixture) -and
        ((Get-FileHash $_.FullName).Hash -eq (Get-FileHash $Fixture).Hash)
    Write-Host "$(if ($Match) { 'MATCH' } else { 'MISMATCH' }): $($_.Name)"
}
```

Expected: nine lines that start with `MATCH`.

Then remove the backups that the reproduction created. Do this only after all nine fixtures match, because the backups are the originals used for recovery:

```powershell
Remove-Item "$LabPath\fixtures\V8__original.sql", "$LabPath\fixtures\V9__original.sql"
```

Git ignores these two files, so leaving them in place does not affect the repository.

## Combined Findings

### Results

| | Experiment A | Experiment B |
|---|---|---|
| **Expected** | V9 fails and leaves no partial changes | Validation rejects the modified V8 |
| **Observed** | `42601`; no V9 record and no `email_domain` column | Checksum mismatch for version 8 |
| **State of the migration** | Never applied | Already applied |
| **Recovery** | Restore the file, then `migrate` | Restore the file, then `validate` |
| **Database rebuilt** | No | No |
| **`flyway repair` used** | No | No |

The state of the migration decides the response. A migration that was never applied can be corrected and retried. One that was already applied should be restored, and any further change made in a new migration. `flyway repair` changes Flyway's records; it does not roll back a database.

### Relevance to the CI pipeline

The Lab 04 pipeline runs `migrate`, then `validate`, then the PostgreSQL [tests](../../tests/test_migrations.py). The experiments used the first two commands locally.

The pipeline starts with an empty database and applies the current files. Its `validate` step therefore compares those files with checksums created moments earlier, and would not detect that a migration already applied elsewhere had been edited. That requires validating against a database that keeps its history.

### Evidence gaps

- The exit codes of the Flyway commands were not captured. A CI step depends on them, so these experiments do not show directly that a pipeline would have stopped.
- The exact execution date was not recorded.
- The SHA-256 hashes of V9 were compared, but the values were not recorded.
- The original Psycopg commands were not found. Their results were recorded, but the queries in this report are reconstructed.
- The migration history was not queried before and after Experiment B.

### Limitations

- The experiments used only PostgreSQL 17.12 and Flyway OSS 11.20.3.
- The rollback result applies to transactional migrations. Some PostgreSQL statements, such as `CREATE INDEX CONCURRENTLY`, cannot run in a transaction block, and other database engines may commit DDL statements separately.
- The experiments were run by hand on five customers without concurrent traffic. They do not show how a production deployment would behave.
- No failure was injected in a GitHub Actions run.
- The automated tests check the final schema and constraints. They do not repeat these failures.

## Final Outcome

**Status: both failures were detected and recovered successfully.**

| Check | Evidence | Result |
|---|---|---|
| Invalid SQL detected | Terminal output | PASS |
| Transactional rollback | Database check | PASS |
| V9 retried and applied | Terminal output and database check | PASS |
| Checksum mismatch detected | Terminal output | PASS |
| V8 restored | File hash | PASS |
| Validation after recovery | Terminal output | PASS |
| Fixtures match Lab 03 | File hash | PASS |
| Failure environment removed | Terminal output | PASS |
| History unchanged by Experiment B | Not measured | Not verified |

## References

- [Lab 03 canonical migrations](../../../lab-03-atomic-granular-changesets/migrations/)
- [Lab 03 failure report](../../../lab-03-atomic-granular-changesets/docs/failure-reports/lab-03-migration-failure-experiments.md)
- [Lab 04 failure Compose file](../../docker-compose.failure.yml)
- [Lab 04 CI Compose file](../../docker-compose.ci.yml)
- [Lab 04 fixture preparation script](../../scripts/prepare-failure-fixtures.ps1)
- [Lab 04 test suite](../../tests/test_migrations.py)
- [Lab 04 README](../../README.md)
