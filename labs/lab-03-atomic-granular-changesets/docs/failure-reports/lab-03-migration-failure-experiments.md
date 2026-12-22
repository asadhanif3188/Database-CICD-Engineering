# Lab 03 — Migration Failure Experiments and Recovery

## Summary

**Date:** 2026-12-22
**Database engine:** PostgreSQL 17.12
**Migration tool:** Flyway OSS 11.20.3
**Outcome:** Four failures reproduced, four rollbacks verified, four migrations recovered.

Four migrations were made to fail deliberately in databases separate from the main lab database, `lab03_db`. After each failure, the schema, the data where relevant, and the migration history were queried directly. The cause was then corrected and the migration retried.

| # | Experiment | Database | Migration | SQLSTATE | Version after failure | Version after recovery |
|---|---|---|---|---|---|---|
| 1 | [Invalid SQL after valid DDL](#experiment-1--atomic-ddl-rollback-v7) | `lab03_failure_db` | V7 | `42601` | V6 | V7 |
| 2 | [Case-insensitive duplicate emails](#experiment-2--case-insensitive-email-uniqueness-v8) | `lab03_failure_db` | V8 | `23505` | V7 | V8 |
| 3 | [Malformed email in a backfill](#experiment-3--email-domain-backfill-v9) | `lab03_failure_db` | V9 | `23502` | V8 | V9 |
| 4 | [Premature contract migration](#experiment-4--premature-contract-migration-v6) | `lab03_contract_db` | V6 | `2BP01` | V5 | V6 |

Experiments 1–3 build on each other and must be run in order. Experiment 4 is independent. The [Lab 03 README](../../README.md) describes the migrations and the lab as a whole.

### How to read this report

- **Observed** sections contain results recorded when the lab was run. The experiments were run by hand, and complete terminal logs are not stored in the repository.
- **Interpretation** sections contain conclusions drawn from those results.
- **Reproduction** sections contain commands for repeating the experiment. They are not a transcript of the original session, and the results they mention are expected results.

## Reproduction Setup

Start PostgreSQL as described in the [README](../../README.md#1-configure-and-start-postgresql). Then choose one of two modes. The experiment commands are the same in both; only the database names differ.

| | Mode A — Isolated replay (recommended) | Mode B — Integrated reproduction |
|---|---|---|
| **Use it to** | Repeat the experiments safely | Build the complete lab state from scratch |
| **Environment** | Any, including one with the completed databases | Fresh only: neither database may exist yet |
| **Experiments 1–3** | `lab03_failure_replay` | `lab03_failure_db` |
| **Experiment 4** | `lab03_contract_replay` | `lab03_contract_db` |
| **Tests and verifier** | Do not check these names; use the checks in each experiment | Check these names |
| **Afterwards** | Disposable; see [Cleanup](#cleanup-after-an-isolated-replay) | Keep the databases |

### Mode A — Isolated replay

Run this from the repository root, once per terminal:

```powershell
$LabPath    = ".\labs\lab-03-atomic-granular-changesets"
$FailureDb  = "lab03_failure_replay"
$ContractDb = "lab03_contract_replay"

function Invoke-LabFlyway {
    param(
        [string]$Database,
        [Parameter(ValueFromRemainingArguments = $true)][string[]]$FlywayArgs
    )
    docker compose `
        --env-file "$LabPath\.env" `
        -f "$LabPath\docker-compose.yml" `
        run --rm `
        -e "FLYWAY_URL=jdbc:postgresql://db:5432/$Database" `
        flyway @FlywayArgs
}

function Invoke-LabSql {
    param([string]$Database, [string]$Sql)
    docker exec db-cicd-lab03-postgres `
        psql -X -v ON_ERROR_STOP=1 -U lab03_user -d $Database -c $Sql
}
```

These names leave the recorded databases unchanged. If the tests or the verifier pass after a Mode A replay, that result describes the recorded databases, not the replay.

### Mode B — Integrated reproduction

> **Warning:** Never use Mode B on the completed lab databases. Experiments 2 and 3 change customer data, so they would alter the recorded state. Repeating Mode B requires a deliberate decision to delete and recreate both databases first.

Run the Mode A block above, then change the two names in the same terminal:

```powershell
$FailureDb  = "lab03_failure_db"
$ContractDb = "lab03_contract_db"
```

The [tests](../../README.md#9-run-the-automated-tests) and the [verifier](../../README.md#10-verify-the-database-state) also need `lab03_db` at V6 with nine customers, which is the result of [Path B in the README](../../README.md#5-path-b--full-compatibility-experiment). They pass only when all three databases are in their final state.

### Check before you start

In both modes, the target databases must not exist yet. If one did, `createdb` would fail, but PowerShell would continue with the next commands and run them against the existing database. Run this check after setting the names and before every replay:

```powershell
& {
    $ErrorActionPreference = "Stop"

    if (-not $FailureDb -or -not $ContractDb) {
        throw "Preflight failed. Set `$FailureDb and `$ContractDb first."
    }

    $QueryOutput = @(Invoke-LabSql postgres "SELECT datname FROM pg_database WHERE datname IN ('$FailureDb', '$ContractDb');")

    if ($LASTEXITCODE -ne 0) {
        throw "Preflight failed. The database query did not succeed, so nothing was confirmed."
    }

    $ExistingDatabases = @($QueryOutput | Where-Object { $_.Trim() -in $FailureDb, $ContractDb })

    if ($ExistingDatabases.Count -gt 0) {
        Write-Host "The following target databases already exist:" -ForegroundColor Red
        $ExistingDatabases | ForEach-Object { Write-Host " - $($_.Trim())" -ForegroundColor Red }

        throw "Preflight failed. Do not run this reproduction against existing databases. Use Mode A with unused replay database names, or deliberately prepare a fresh Mode B environment."
    }

    Write-Host "Preflight passed: neither target database exists." -ForegroundColor Green
}
```

Continue only after `Preflight passed`. The check also fails if the query itself fails, for example because the container is not running.

> **Warning:** The error stops a script that contains this block. In an interactive terminal it stops only this block, so do not paste the experiment commands after a failure, or together with the check.

If the check finds a database in Mode A, [remove the old replay](#cleanup-after-an-isolated-replay) first. In Mode B, the environment is not fresh; use Mode A instead.

### Checks used in every experiment

Every `migrate` command below has a target version. Without one, Flyway would apply all migrations up to V9.

The history check for Experiments 1–3 is:

```powershell
Invoke-LabSql $FailureDb "SELECT installed_rank, version, description, success FROM flyway_schema_history ORDER BY installed_rank;"
```

Experiment 4 uses the other database:

```powershell
Invoke-LabSql $ContractDb "SELECT installed_rank, version, description, success FROM flyway_schema_history ORDER BY installed_rank;"
```

## Experiment 1 — Atomic DDL Rollback (V7)

### Objective

Show that when a later statement in a migration fails, PostgreSQL also undoes the DDL statements that had already succeeded.

### Preconditions

| Item | State |
|---|---|
| Database | `lab03_failure_db` |
| Version | V6 |
| Customers | 5, all from V1 |
| Migration | [`V7__add_customer_account_status.sql`](../../migrations/V7__add_customer_account_status.sql), not yet applied |

### Failure injection

V7 contains three valid statements. A fourth, invalid statement was added after them:

```sql
ALTER TABLE customers
    ADD COLUMN account_status VARCHAR(20) NOT NULL DEFAULT 'active';

ALTER TABLE customers
    ADD CONSTRAINT chk_customers_account_status
    CHECK (account_status IN ('active', 'inactive', 'suspended'));

CREATE INDEX idx_customers_account_status
    ON customers (account_status);

THIS IS INTENTIONALLY INVALID SQL;
```

### Observed failure

| Item | Result |
|---|---|
| SQLSTATE | `42601` |
| Error | Syntax error near `THIS` |
| Flyway exit code | 1 |
| Flyway message | `Changes successfully rolled back.` |

### Observed state after the failure

| Check | Result |
|---|---|
| Schema: `account_status` column | Absent |
| Schema: `chk_customers_account_status` | Absent |
| Schema: `idx_customers_account_status` | Absent |
| History | V1–V6 only; no V7 row |
| Current version | V6 |

V7 changes no existing values by itself, so the relevant data check is the absence of the new column.

### Recovery

The invalid statement was removed and the corrected V7 was retried. It applied successfully.

Editing V7 did not break the rule that applied migrations are immutable, because V7 had never been applied. The committed file is the corrected version.

### Observed state after recovery

| Check | Result |
|---|---|
| `account_status` | `VARCHAR(20)`, `NOT NULL`, default `active` |
| `chk_customers_account_status` | Exists |
| `idx_customers_account_status` | Exists; B-tree |
| Data | All five customers have `active` |
| History | V1–V7, all successful |

### Interpretation

The three valid statements and the invalid one ran in the same transaction, so they were undone together. Flyway's message was correct here, but it was the schema and history queries that proved it.

This does not apply to every migration. Some PostgreSQL statements, such as `CREATE INDEX CONCURRENTLY`, cannot run in a transaction block, and other database engines may commit each DDL statement separately.

### Reproduction

The fault is added to a temporary copy of the migrations. The repository files must not be edited: V7 has been applied to `lab03_failure_db`, and a changed file would no longer match its recorded checksum.

```powershell
docker exec db-cicd-lab03-postgres createdb -U lab03_user $FailureDb
Invoke-LabFlyway $FailureDb migrate "-target=6"

$FaultDir = Join-Path $env:TEMP "lab03-v7-fault"

if (Test-Path $FaultDir) {
    Remove-Item -Recurse -Force $FaultDir
}

New-Item -ItemType Directory -Force $FaultDir | Out-Null
Copy-Item "$LabPath\migrations\*.sql" $FaultDir

Add-Content "$FaultDir\V7__add_customer_account_status.sql" `
    "`nTHIS IS INTENTIONALLY INVALID SQL;"

docker compose `
    --env-file "$LabPath\.env" `
    -f "$LabPath\docker-compose.yml" `
    run --rm `
    -v "${FaultDir}:/flyway/sql:ro" `
    -e "FLYWAY_URL=jdbc:postgresql://db:5432/$FailureDb" `
    flyway migrate "-target=7"
```

Expected: the migration fails with SQLSTATE `42601`.

Check the schema, then run the history check:

```powershell
Invoke-LabSql $FailureDb @'
SELECT
    (SELECT COUNT(*) FROM information_schema.columns
     WHERE table_name = 'customers' AND column_name = 'account_status') AS column_count,
    (SELECT COUNT(*) FROM pg_constraint
     WHERE conname = 'chk_customers_account_status') AS check_count,
    (SELECT COUNT(*) FROM pg_indexes
     WHERE indexname = 'idx_customers_account_status') AS index_count;
'@
```

Expected: three zeros, and a history that ends at V6.

Retry with the committed V7:

```powershell
Invoke-LabFlyway $FailureDb migrate "-target=7"
Invoke-LabSql $FailureDb "SELECT account_status, COUNT(*) FROM customers GROUP BY account_status;"
```

Expected: V7 is applied and five customers are `active`. Running the schema check again returns three ones.

### Lesson

For transactional migrations, a late failure leaves none of the earlier work behind. Confirm this from the actual schema and history, not only from the tool's message.

## Experiment 2 — Case-Insensitive Email Uniqueness (V8)

### Objective

Show that existing data can satisfy the current constraint and still violate a stricter one, and that the conflict can be resolved without deleting customers.

### Preconditions

| Item | State |
|---|---|
| Database | `lab03_failure_db` |
| Version | V7 |
| Customers | 5 |
| Existing rule | Unique constraint on `email` from V1, which is case-sensitive |
| Migration | [`V8__enforce_case_insensitive_email_uniqueness.sql`](../../migrations/V8__enforce_case_insensitive_email_uniqueness.sql) |

### Failure injection

Two customers were inserted with emails that differ only by case:

```sql
INSERT INTO customers (first_name, last_name, email)
VALUES
    ('Test', 'Customer One', 'Case.Test@example.test'),
    ('Test', 'Customer Two', 'case.test@example.test');
```

The V1 constraint accepted both, because the strings are different. A query grouped by `lower(email)` found one duplicate group, `case.test@example.test`, with customer IDs 6 and 7.

V8 was then run:

```sql
CREATE UNIQUE INDEX uq_customers_email_lower
    ON customers (lower(email));
```

### Observed failure

| Item | Result |
|---|---|
| SQLSTATE | `23505` |
| Error | The unique index could not be created |
| Flyway exit code | 1 |
| Flyway behaviour | Reported a successful rollback |

### Observed state after the failure

| Check | Result |
|---|---|
| Schema: `uq_customers_email_lower` | Absent |
| Data: customers 6 and 7 | Both present, with their original conflicting emails |
| History | V1–V7 only; no V8 row |
| Current version | V7 |

### Recovery

The email of customer 7 was changed. No record was deleted:

```sql
UPDATE customers
SET email = 'case.test.customer2@example.test'
WHERE customer_id = 7;
```

The duplicate query then returned no groups, and V8 was retried without changes. It applied successfully.

### Observed state after recovery

| Check | Result |
|---|---|
| `uq_customers_email_lower` | Exists; unique on `lower(email)` |
| Data | Customers 6 and 7 both preserved |
| History | V1–V8, all successful |

### Interpretation

V8 was correct. The assumption about the data was not. The migration was therefore left unchanged and the data was corrected.

In this lab, both customers were known test records and the new email could be chosen freely. In production, two such records may be the same person or two people. That decision belongs to the owner of the data and should be made before the migration is scheduled.

### Reproduction

```powershell
Invoke-LabSql $FailureDb "INSERT INTO customers (first_name, last_name, email) VALUES ('Test', 'Customer One', 'Case.Test@example.test'), ('Test', 'Customer Two', 'case.test@example.test');"

$DuplicateQuery = "SELECT lower(email) AS normalized_email, COUNT(*) AS duplicate_count, ARRAY_AGG(customer_id ORDER BY customer_id) AS customer_ids FROM customers GROUP BY lower(email) HAVING COUNT(*) > 1;"

Invoke-LabSql $FailureDb $DuplicateQuery
Invoke-LabFlyway $FailureDb migrate "-target=8"
```

Expected: one duplicate group with IDs 6 and 7, then a failure with SQLSTATE `23505`.

```powershell
Invoke-LabSql $FailureDb "SELECT COUNT(*) AS index_count FROM pg_indexes WHERE indexname = 'uq_customers_email_lower';"
Invoke-LabSql $FailureDb "SELECT customer_id, email FROM customers WHERE customer_id IN (6, 7) ORDER BY customer_id;"
```

Expected: an index count of 0, and both customers with their original emails. The history check ends at V7.

```powershell
Invoke-LabSql $FailureDb "UPDATE customers SET email = 'case.test.customer2@example.test' WHERE customer_id = 7;"
Invoke-LabSql $FailureDb $DuplicateQuery
Invoke-LabFlyway $FailureDb migrate "-target=8"
```

Expected: no duplicate groups, and V8 is applied.

### Lesson

Profile existing data with the exact expression that the new constraint uses. Correct valid business records deliberately; do not delete them to make a migration pass.

## Experiment 3 — Email-Domain Backfill (V9)

### Objective

Show that a failed migration undoes both its schema change and its data change, and that enforcing a constraint after a backfill exposes malformed source data.

### Preconditions

| Item | State |
|---|---|
| Database | `lab03_failure_db` |
| Version | V8 |
| Customers | 7 |
| Migration | [`V9__backfill_customer_email_domains.sql`](../../migrations/V9__backfill_customer_email_domains.sql) |

### Failure injection

The email of customer 7 was replaced with a value that has no domain:

```sql
UPDATE customers
SET email = 'invalid-email'
WHERE customer_id = 7;
```

Every constraint in place at V8 accepts this value. V9 was then run:

```sql
ALTER TABLE customers
    ADD COLUMN email_domain VARCHAR(255);

UPDATE customers
SET email_domain = NULLIF(split_part(email, '@', 2), '');

ALTER TABLE customers
    ALTER COLUMN email_domain SET NOT NULL;
```

For `invalid-email`, `split_part` returns an empty string because there is no `@`. `NULLIF` turns it into `NULL`, and the last statement then rejects the row.

### Observed failure

| Item | Result |
|---|---|
| SQLSTATE | `23502` |
| Error | `NOT NULL` enforcement failed on `email_domain` |
| Flyway exit code | 1 |
| Flyway behaviour | Reported a successful rollback |

### Observed state after the failure

| Check | Result |
|---|---|
| Schema: `email_domain` column | Absent |
| Data: email of customer 7 | Still `invalid-email` |
| History | V1–V8 only; no V9 row |
| Current version | V8 |

### Recovery

The email was corrected:

```sql
UPDATE customers
SET email = 'case.test.customer2@example.test'
WHERE customer_id = 7;
```

A query confirmed that its extracted domain was `example.test`. V9 was then retried without changes and applied successfully.

### Observed state after recovery

| Check | Result |
|---|---|
| `email_domain` | Exists; `NOT NULL` |
| Data | All seven customers have `example.test`; no invalid domains |
| History | V1–V9, all successful |

### Interpretation

The absent column shows that both earlier steps were undone: the column creation, and the backfilled values that could exist only in that column. The unchanged `invalid-email` is expected, because it was committed before V9 started and V9 never modifies `email`.

`NULLIF` is what makes the failure visible. Without it, the malformed email would have produced an empty domain, and `NOT NULL` would have accepted it.

V9 is not an email validator. It rejects a missing domain, but would accept other malformed addresses, such as one with no text before the `@`.

### Reproduction

```powershell
Invoke-LabSql $FailureDb "UPDATE customers SET email = 'invalid-email' WHERE customer_id = 7;"
Invoke-LabFlyway $FailureDb migrate "-target=9"
```

Expected: a failure with SQLSTATE `23502`.

```powershell
Invoke-LabSql $FailureDb "SELECT COUNT(*) AS column_count FROM information_schema.columns WHERE table_name = 'customers' AND column_name = 'email_domain';"
Invoke-LabSql $FailureDb "SELECT customer_id, email FROM customers WHERE customer_id = 7;"
```

Expected: a column count of 0 and the email `invalid-email`. The history check ends at V8.

```powershell
Invoke-LabSql $FailureDb "UPDATE customers SET email = 'case.test.customer2@example.test' WHERE customer_id = 7;"
Invoke-LabSql $FailureDb "SELECT customer_id, email FROM customers WHERE NULLIF(split_part(email, '@', 2), '') IS NULL;"
Invoke-LabFlyway $FailureDb migrate "-target=9"
Invoke-LabSql $FailureDb "SELECT email_domain, COUNT(*) FROM customers GROUP BY email_domain;"
```

Expected: no customers without a domain, V9 is applied, and seven customers have `example.test`.

### Lesson

A backfill makes assumptions about source data. Test them with a query before the migration, and enforce them with a constraint inside it.

## Experiment 4 — Premature Contract Migration (V6)

### Objective

Show that PostgreSQL refuses to drop a column while another database object depends on it, and that the dependency should be retired deliberately.

### Preconditions

| Item | State |
|---|---|
| Database | `lab03_contract_db` |
| Version | V5 |
| Customers | 5, all from V1 |
| `full_name` | Exists; nullable |
| `first_name`, `last_name` | Exist; `NOT NULL` |
| Migration | [`V6__drop_legacy_full_name_column.sql`](../../migrations/V6__drop_legacy_full_name_column.sql) |

### Failure injection

A view that still uses the legacy column was created:

```sql
CREATE VIEW legacy_customer_view AS
SELECT customer_id, full_name, email
FROM customers;
```

It returned all five customers. V6 was then run:

```sql
ALTER TABLE customers
    DROP COLUMN full_name;
```

### Observed failure

| Item | Result |
|---|---|
| SQLSTATE | `2BP01` |
| Error | Dependent objects still exist; PostgreSQL refused to drop `full_name` |
| Flyway behaviour | Reported a successful rollback |

### Observed state after the failure

| Check | Result |
|---|---|
| Schema: `full_name` | Still exists |
| Schema: `legacy_customer_view` | Still exists |
| Data: rows returned by the view | 5 |
| History | V1–V5 only; no V6 row |
| Current version | V5 |

### Recovery

The view was a synthetic dependency created for this experiment, so it was retired explicitly:

```sql
DROP VIEW legacy_customer_view;
```

A check confirmed that the view was gone and `full_name` still existed. V6 was then retried without changes and applied successfully.

### Observed state after recovery

| Check | Result |
|---|---|
| `full_name` | Absent |
| `first_name`, `last_name` | Present; `NOT NULL` |
| Data | Five customers preserved; name transformation correct |
| History | V1–V6, all successful |

### Interpretation

`DROP COLUMN` without `CASCADE` refuses to remove a column that other objects use. `DROP COLUMN ... CASCADE` would have succeeded by also dropping the view, and its consumers would have found out later.

**The view is not an application.** PostgreSQL tracks dependencies between its own objects. It does not know about queries sent by application instances, scheduled jobs or reports. If an old application had been running instead, V6 would have succeeded and that application would have failed on its next query.

A successful V6 therefore does not prove that all consumers have been retired. In production, that needs evidence from the deployment inventory, runtime telemetry, access patterns and compatibility tests.

### Reproduction

```powershell
docker exec db-cicd-lab03-postgres createdb -U lab03_user $ContractDb
Invoke-LabFlyway $ContractDb migrate "-target=5"

Invoke-LabSql $ContractDb "CREATE VIEW legacy_customer_view AS SELECT customer_id, full_name, email FROM customers;"
Invoke-LabSql $ContractDb "SELECT * FROM legacy_customer_view ORDER BY customer_id;"

Invoke-LabFlyway $ContractDb migrate "-target=6"
```

Expected: the view returns five customers, and V6 fails with SQLSTATE `2BP01`.

```powershell
Invoke-LabSql $ContractDb "SELECT column_name, is_nullable FROM information_schema.columns WHERE table_name = 'customers' ORDER BY ordinal_position;"
Invoke-LabSql $ContractDb "SELECT COUNT(*) AS view_rows FROM legacy_customer_view;"
Invoke-LabSql $ContractDb "SELECT version, success FROM flyway_schema_history ORDER BY installed_rank;"
```

Expected: `full_name` is still listed, the view returns five rows and the history ends at V5.

```powershell
Invoke-LabSql $ContractDb "DROP VIEW legacy_customer_view;"
Invoke-LabFlyway $ContractDb migrate "-target=6"
Invoke-LabSql $ContractDb "SELECT customer_id, first_name, last_name, email FROM customers ORDER BY customer_id;"
```

Expected: V6 is applied and all five customers remain, without `full_name`.

### Lesson

Before a contract migration, find what still uses the old structure, both inside and outside the database. Retire it explicitly, and do not use `CASCADE` as a shortcut.

## Cleanup After an Isolated Replay

This section is for Mode A. The replay databases can be dropped on their own; the container, the shared volume and the other databases stay in place.

> **Warning:** `dropdb` permanently deletes the named database. The names below are written out in full, instead of using `$FailureDb` and `$ContractDb`, so that a terminal still set to Mode B cannot delete the lab databases.

```powershell
docker exec db-cicd-lab03-postgres dropdb -U lab03_user --if-exists lab03_failure_replay
docker exec db-cicd-lab03-postgres dropdb -U lab03_user --if-exists lab03_contract_replay
```

The temporary migrations from Experiment 1 can be removed in either mode, once that experiment is finished:

```powershell
$FaultDir = Join-Path $env:TEMP "lab03-v7-fault"
if (Test-Path $FaultDir) { Remove-Item -Recurse $FaultDir }
```

Do not use `docker compose down -v` for cleanup. It deletes the shared `lab03_pgdata` volume and every database in it, including the recorded ones.

## Combined Findings

### What was corrected

| Experiment | Cause of the failure | What was corrected | Migration file changed |
|---|---|---|---|
| 1 | Invalid SQL | The migration, before it had been applied | Yes |
| 2 | Existing data violated a new rule | One customer's email | No |
| 3 | Malformed source data | One customer's email | No |
| 4 | A dependent object | The view was retired | No |

### Rollback and recovery

Two separate things happened in each experiment:

1. **Transaction rollback.** PostgreSQL discarded the uncommitted work of the failed migration. This returned the database to its state before the attempt, but did not solve the problem.
2. **Correction and retry.** The cause was removed, and the same pending version was run again.

No Undo migration, backup restore or database recreation was involved. Flyway OSS does not provide Undo migrations. If any of these migrations had committed with an unwanted result, a new forward migration or a restore would have been needed instead.

`flyway repair` was not needed either, because no failed row was left in `flyway_schema_history`. This is what Flyway OSS 11.20.3 did with these PostgreSQL migrations. Check the history table before assuming the same elsewhere.

### Limitations

- The experiments were run by hand on small tables without concurrent traffic. Lock duration and performance were not measured.
- The lab's pytest suite and verifier confirm the final, recovered states. They do not repeat the failures or the rollback checks.
- The results apply to these statements on PostgreSQL 17.12, not to every migration or database engine.

## Final Outcome

**Status: all four migrations recovered successfully.**

| Database | Final version | Customers |
|---|---|---:|
| `lab03_failure_db` | V9 | 7 |
| `lab03_contract_db` | V6 | 5 |

No customer record was deleted in any experiment, and `lab03_db` was not used for failure injection.
