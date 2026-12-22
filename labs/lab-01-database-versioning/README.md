# Lab 01 — Database Versioning & Migrations

This lab puts a PostgreSQL schema under version control with Flyway, breaks the process on purpose to see how it fails, and then brings a manually built database under the same migration management.

**Status:** complete. The lab was run on 2026-12-22. Results are recorded in two reports:

- [Failure analysis](../../docs/failure-reports/lab-01-failure-analysis.md): checksum mismatch, invalid SQL and container recreation
- [Legacy database adoption](../../docs/failure-reports/lab-01-legacy-database-adoption.md): baselining an existing database

A [follow-up verification](#follow-up-verification) on the same day closed the evidence gaps in the adoption exercise.

**Contents:** [Overview](#lab-overview) · [Objectives](#learning-objectives) · [Architecture](#lab-architecture) · [Exercises](#implementation-and-exercises) · [Migrations](#migration-inventory) · [Evidence](#evidence-of-achievement) · [Failure injection](#failure-injection-and-recovery) · [Lessons](#engineering-lessons) · [Wow factor](#wow-factor--what-makes-this-lab-valuable) · [Reproduction](#commands-and-reproduction) · [Limitations](#scope-and-limitations) · [Summary](#lab-completion-summary)

## Lab Overview

**Database versioning** means recording every schema change as an ordered, reviewed file, and recording in each database which of those files have been applied.

Application code can be replaced on each deployment. A database cannot, because it holds data that must survive the change. Without versioned changes, environments drift apart and nobody can say with certainty which schema a given database has.

Migrations let a CI/CD pipeline treat schema changes like code: they are reviewed in Git, applied in a fixed order and checked for tampering. This lab builds that foundation and runs it locally. It does not include a pipeline yet.

| Technology | Role in this lab | Version |
|---|---|---|
| PostgreSQL | Database server for both databases | Image `postgres:17-alpine`; 17.12 observed |
| Flyway | Applies, tracks and validates migrations | Image `flyway/flyway:11`; OSS 11.20.3 observed |
| Docker Compose | Runs PostgreSQL and the Flyway commands | Docker 29.8.1; Compose 5.5.1 observed |
| SQL migrations | Define each schema change | V1–V7 |
| Git and GitHub | Version, review and restore migration files | Git 2.45.1 observed |

The image tags are not pinned to a patch release, so a later run may use newer versions.

## Learning Objectives

After completing this lab, you should be able to:

1. **Version a schema:** state which version a database is at, and prove it from its history table.
2. **Design ordered migrations:** split schema changes into numbered files that each have one purpose.
3. **Evolve a schema with DDL:** add tables, columns, constraints and indexes, and change a column type without rewriting earlier files.
4. **Read Flyway history:** interpret versions, types, states and checksums in `flyway_schema_history`.
5. **Protect applied migrations:** explain what triggers a checksum mismatch, and recover without hiding the change.
6. **Validate migrations:** run `flyway validate` and say what a pass does and does not prove.
7. **Handle a failed migration:** find the cause from the SQLSTATE, file and line, then correct and rerun it.
8. **Confirm transactional rollback:** query PostgreSQL to show that a failed migration left nothing behind.
9. **Adopt an existing database:** baseline it at a chosen version and apply only the later migrations.
10. **Separate database targets:** bind each Flyway service to one database and one migration directory.

## Lab Architecture

One PostgreSQL container hosts two databases. Each database has its own Flyway service, migration directory and history table.

```mermaid
flowchart LR
    subgraph REPO["Migration files, mounted read-only"]
        M["database/migrations/<br/>V1–V7, canonical"]
        L["database/legacy-migrations/<br/>copies of V6 and V7"]
    end

    F["flyway<br/>service"]
    FL["flyway-legacy<br/>service"]

    subgraph DB["db service: PostgreSQL 17"]
        A[("appdb<br/>history: V1–V7")]
        B[("legacy_appdb<br/>history: baseline 5, V6, V7")]
    end

    V[("pgdata<br/>named volume")]

    M --> F --> A
    L --> FL --> B
    DB --- V
```

| Component | Description |
|---|---|
| `db` | PostgreSQL container `db-cicd-lab-postgres`, published on port 5432, with a `pg_isready` health check |
| `appdb` | Primary database. Compose creates it on first start, and Flyway builds its whole schema |
| `legacy_appdb` | Stands in for an existing database. It was created by hand; Compose does not create it |
| `flyway` | Runs [`database/migrations/`](./database/migrations/) against `appdb` |
| `flyway-legacy` | Runs [`database/legacy-migrations/`](./database/legacy-migrations/) against `legacy_appdb` |
| `pgdata` | Named volume that stores the data files of both databases |

Both Flyway services wait for `db` to be healthy, run one command and exit. The configuration is in [`docker-compose.yml`](./docker-compose.yml).

The separation is logical. Both databases share one server, one volume and one database user.

## Implementation and Exercises

### Exercise 1 — Initial schema creation

V1 creates `users`, with an identity primary key and a unique email. V2 creates `orders`, with a foreign key to `users` and a check that `total_amount` is not negative. The order matters: without V1, V2 fails with SQLSTATE `42P01` because `users` does not exist.

### Exercise 2 — Incremental schema evolution

Each later change is a new file:

- **V3** adds `orders.status`, with a default and a list of allowed values.
- **V4** creates `products`.
- **V5** adds three indexes.
- **V6** widens `users.full_name` from 150 to 200 characters. It alters the table created by V1 and leaves the V1 file untouched.
- **V7** creates `categories`.

### Exercise 3 — Migration history and checksums

Flyway records each applied migration in `flyway_schema_history`, including its version, description, checksum, time and success flag.

V1 was edited after it had been applied, and `flyway validate` rejected it. The checksum of the file no longer matched the stored one. If the edit had gone unnoticed, new databases would have been built from a different V1 than existing ones. Applied migrations should therefore never be edited.

### Exercise 4 — Migration failure injection and recovery

An invalid statement was added to V7 before it had been applied.

1. `flyway migrate` failed with SQLSTATE `42601` and named the file and line.
2. Queries showed that `categories` did not exist and that the history still ended at V6.
3. The invalid statement was removed, and `migrate` applied V7 successfully.

Editing V7 did not break the immutability rule, because it had never been applied. The committed V7 is the corrected version.

### Exercise 5 — Migration validation

`flyway validate` compares the migration files with the history table.

| It checks | It does not check |
|---|---|
| Checksums of applied migrations | Whether the SQL is valid |
| Applied migrations whose files are missing | Whether a migration will succeed on real data |
| Names and types of applied migrations | Whether the live schema matches the history |

Exercise 4 demonstrated the first gap: the validation step that runs before a migration passed for all seven files, and V7 then failed on a syntax error.

The follow-up demonstrated the last one: after an index from V5 was dropped by hand, `validate` still passed.

Run on its own, `validate` also reports pending migrations as an error by default, so use it after `migrate`. This was confirmed with an unapplied V8 test file.

### Exercise 6 — PostgreSQL container persistence

The container was removed with `docker compose down` and recreated. The sample row and all seven history entries were still there, because the data files are in the `pgdata` volume and not in the container.

This shows **persistence**, not recovery. A volume does not protect against a dropped table, corruption, a lost disk or `docker compose down -v`. Those need backups and tested restores, which this lab does not cover.

### Exercise 7 — Existing database adoption through baselining

`legacy_appdb` was built by hand in `psql` to represent the schema after V5, with one sample row in each of its three tables. It had no Flyway history.

`flyway baseline -baselineVersion=5` created the history table and recorded version 5 as the starting point. `flyway migrate` then applied only V6 and V7.

V1–V5 were not replayed because the baseline tells Flyway to ignore versions up to and including 5. The legacy directory also omits those files, so the original run could not show which of the two was responsible.

The follow-up settled this by baselining a second copy against the canonical directory, with V1–V5 visible. Flyway reported V1–V4 as `Below Baseline` and V5 as `Ignored (Baseline)`, and applied only V6 and V7. The baseline alone is sufficient.

Replaying V1 on the same schema failed with SQLSTATE `42P07`, because `users` already existed. Without any baseline, Flyway refused to migrate the non-empty schema.

## Migration Inventory

| Version | Migration | Purpose | Key schema change |
|---|---|---|---|
| V1 | [`create_users`](./database/migrations/V1__create_users.sql) | Store users | Table `users`; unique `email` |
| V2 | [`create_orders`](./database/migrations/V2__create_orders.sql) | Store orders for each user | Table `orders`; foreign key to `users`; `total_amount >= 0` |
| V3 | [`add_order_status`](./database/migrations/V3__add_order_status.sql) | Track order state | Column `orders.status`, default `PENDING`; check on four allowed values |
| V4 | [`create_products`](./database/migrations/V4__create_products.sql) | Store products | Table `products`; `price >= 0` |
| V5 | [`add_indexes`](./database/migrations/V5__add_indexes.sql) | Support common lookups | Indexes on `orders.user_id`, `orders.status` and `users.email` |
| V6 | [`increase_users_full_name_length`](./database/migrations/V6__increase_users_full_name_length.sql) | Allow longer names | `users.full_name` from `VARCHAR(150)` to `VARCHAR(200)` |
| V7 | [`create_categories`](./database/migrations/V7__create_categories.sql) | Store categories | Table `categories` |

The V5 index on `users.email` duplicates the index PostgreSQL already creates for the unique constraint in V1. Since V5 has been applied, removing it would take a new migration.

### Legacy migrations

[`database/legacy-migrations/`](./database/legacy-migrations/) contains only V6 and V7. They are byte-identical copies of the canonical files and introduce no new versions.

The repeated version numbers do not conflict. Each Flyway service sees one directory and writes to the history table of one database. The cost is maintenance: a future migration must be copied to both directories, or the databases will diverge.

## Evidence of Achievement

The sources are the [failure analysis](../../docs/failure-reports/lab-01-failure-analysis.md) (**FA**), the [legacy adoption report](../../docs/failure-reports/lab-01-legacy-database-adoption.md) (**LA**) and the [follow-up verification](#follow-up-verification) below (**FV**).

| # | Engineering capability | Evidence | Verification method | Result |
|---|---|---|---|---|
| 1 | Apply V1–V7 to `appdb` | Schema version 7 (FA 03, LA §6) | `flyway info` | Verified |
| 2 | Record migration history | Seven `SQL` entries, all `Success` (LA §6) | `flyway info` | Verified |
| 3 | Detect an edited migration | V1 checksum `2122919608` applied, `1090448744` local (FA 01) | `flyway validate` | Verified |
| 4 | Recover from the mismatch | All 5 migrations present at that point passed (FA 01) | `git restore`, then `flyway validate` | Verified |
| 5 | Detect invalid SQL | V7 failed with SQLSTATE `42601` (FA 02) | `flyway migrate` | Verified |
| 6 | Roll back a failed migration | No `categories` table and no V7 history row (FA 02) | `to_regclass` and history query | Verified |
| 7 | Recover and reapply V7 | Schema at version 7; 7 migrations validated (FA 02) | `flyway migrate`, then `validate` | Verified |
| 8 | Keep data across container recreation | Same `users` row; history still at version 7 (FA 03) | Queries and `flyway info` before and after | Verified |
| 9 | Baseline `legacy_appdb` at V5 | `BASELINE` entry at version 5; V6 and V7 pending (LA §4) | `flyway baseline`, then `info` | Verified |
| 10 | Apply V6 and V7 to `legacy_appdb` | 2 migrations applied, now at version 7 (LA §5) | `flyway migrate`, then `info` | Verified |
| 11 | Widen `full_name` in `legacy_appdb` | Length is 200 (LA §6) | `information_schema.columns` | Verified |
| 12 | Create `categories` in `legacy_appdb` | Table exists (LA §6) | `to_regclass` | Verified |
| 13 | Preserve existing legacy data | Three sample rows unchanged (LA §6); 3,004 rows unchanged in a rerun (FV 3) | `SELECT *` and data dumps, before and after | Verified |
| 14 | Keep `appdb` isolated | No baseline row; every entry predates the legacy work (LA §6). Schema, data and history unchanged in a rerun (FV 4) | `flyway info`; full dumps before and after | Verified |
| 15 | Match the legacy schema to V5 | No differences from a database migrated to V5 (FV 1) | Schema dump comparison | Verified |
| 16 | Skip V1–V5 through the baseline alone | Only V6 and V7 applied with V1–V5 visible (FV 2) | `flyway info`, then `migrate` | Verified |

### Follow-up verification

These tests were run on 2026-12-22, after both reports were written. They used the same Compose services, image tags and tool versions in a disposable project with its own volume. The legacy schema was created from the DDL in the adoption report. The lab databases were only read, for test 5.

| FV | Question | Test | Result |
|---|---|---|---|
| 1 | Does the hand-built schema match V5? | Compared its schema dump with a database migrated using `-target=5` | Identical |
| 2 | Does the baseline skip V1–V5 when they are visible? | Baselined at 5 and migrated from `database/migrations/` | Only V6 and V7 applied |
| 3 | Is existing data preserved? | Compared data dumps of 3,004 rows across three tables, before and after adoption | Identical |
| 4 | Does adoption affect `appdb`? | Compared full dumps of `appdb`, including its history, before and after adoption | Identical |
| 5 | Do the two lab databases now have the same schema? | Compared schema dumps of the real `appdb` and `legacy_appdb`, without the history tables | Identical |
| 6 | What if the baseline is too high? | Baselined the V5 schema at 6 | V6 skipped without an error; `full_name` stayed at 150 and `validate` passed |
| 7 | What if the baseline is too low? | Baselined the V5 schema at 4 | V5 failed with `42P07`: index already exists |
| 8 | Does a failed migration leave anything behind? | Compared schema dumps before and after a V7 with invalid SQL, then checked the history | Identical; history still ended at V6 |
| 9 | Does all of `appdb` survive container recreation? | Compared full dumps before `docker compose down` and after `up` | Identical |
| 10 | Does `validate` detect a missing file? | Removed V3 from a copy of the migration directory | Failed: version 3 not resolved locally |

Tests 1–4 close the schema, baseline and isolation gaps listed in the adoption report. Its other limitations, such as backup, restore and concurrent load, remain outside [this lab's scope](#scope-and-limitations). The report still describes the evidence available when it was written. This section and the reports quote or summarize the relevant results; complete terminal logs are not stored in the repository.

## Failure Injection and Recovery

Two faults were injected, and one infrastructure event was tested under controlled conditions. The [failure analysis](../../docs/failure-reports/lab-01-failure-analysis.md) has the full details.

| | Checksum mismatch | Invalid SQL | Container recreation |
|---|---|---|---|
| **What was done** | V1 was edited after being applied | An invalid statement was added to V7 before it was applied | The container was removed and recreated |
| **Expected** | Validation fails | Migration fails with no partial changes | Data and history survive |
| **Observed** | As expected: mismatch reported for version 1 | As expected: changes rolled back, schema still at version 6 | As expected: same row, schema still at version 7 |
| **Detected or checked by** | `flyway validate` | `flyway migrate`, then database queries | Queries and `flyway info` |
| **Recovery** | Restored V1 from Git | Corrected V7 and reran `migrate` | `docker compose up -d db`; no restore needed |
| **Lesson** | Applied migrations are immutable | Passing validation does not prove the SQL runs | Containers are disposable, but storage is not |

`flyway repair` was not used in either fault. For the checksum mismatch, it would have accepted the unwanted edit into the history without changing the schema. For the invalid SQL, there was no failed entry to repair.

The original adoption exercise tested only the successful path. The follow-up then confirmed two scenarios from its [risk analysis](../../docs/failure-reports/lab-01-legacy-database-adoption.md#7-failure-scenarios-and-risks): a baseline version that is too high and one that is too low.

## Engineering Lessons

- **Do not edit applied migrations.** An edited file changes what new databases receive, but not what existing ones already have. Fix mistakes with a new version.
- **Schema history is operational data.** It shows what ran, when and with which content. Because it is stored in the database, it stays with the data it describes.
- **Validation is not integration testing.** A pipeline needs both `validate`, for file integrity, and a real `migrate`, for correctness.
- **Test failures on the real database engine.** The clean rollback relied on PostgreSQL's transactional DDL. Other engines behave differently, and some PostgreSQL statements, such as `CREATE INDEX CONCURRENTLY`, cannot run in a transaction.
- **A persistent volume is not a backup.** It survives container replacement, but it also keeps every mistake made in the database.
- **Baselining is mostly verification.** The command takes seconds and does not inspect the schema. The work is in proving which version the schema represents.
- **The baseline version must match the real schema.** If it is too high, needed changes are skipped silently. If it is too low, Flyway tries to repeat changes that already exist. The follow-up reproduced both.
- **Isolate each migration target.** A dedicated service for each database removes the need to override a connection URL by hand. Real environments should also have separate credentials, which this lab does not.

## Wow Factor — What Makes This Lab Valuable?

A basic Flyway tutorial usually ends when `migrate` succeeds. This lab continues into the situations that cause trouble in practice.

**1. Failure-first engineering.** A checksum mismatch and invalid SQL were introduced deliberately. After the SQL failure, the rollback was confirmed by querying the database, not by trusting Flyway's message.

**2. Real database adoption.** Many teams introduce migration tooling after the database already exists. The lab took a populated, unmanaged database from no history to version 7 without replaying V1–V5 or changing its data. The database was a small, purpose-built stand-in, but the adoption steps are the real ones.

**3. Migration integrity.** The lab shows that an applied migration is a versioned artifact with an integrity check. Git holds the original file, and Flyway detects when the working copy no longer matches it.

**4. Operational isolation.** Two services target two databases from separate directories, while `database/migrations/` remains the canonical sequence. A full before-and-after comparison showed that adoption changed nothing in `appdb`.

**5. Evidence-driven engineering.** Claims link to recorded checksums, error codes, query results and history entries. Evidence gaps from the first run were stated openly, then tested and closed.

| This lab proves | This lab does not prove |
|---|---|
| Edited migrations are detected | Migrations are tested automatically before merge |
| A failed transactional migration leaves no partial schema | Every type of migration can be rolled back |
| The hand-built database matched V5 and was adopted at that version | Flyway will catch a wrong baseline version: a baseline set too high passed `validate` |
| Data survives container replacement | Data can be recovered after loss |

**Value to a database or platform team:** the lab provides a small, reproducible reference for how schema changes are controlled, how they fail and how an unmanaged database can be adopted, with the limits of each result stated.

## Commands and Reproduction

Run these PowerShell commands from `labs/lab-01-database-versioning/`. You need Docker with Compose, and port 5432 must be free. The `psql` commands assume the database user `app` from [`.env.example`](./.env.example).

### 1. Configure and start PostgreSQL

```powershell
Copy-Item .env.example .env   # first run only: this overwrites an existing .env
# Edit .env and set a local password before continuing.
docker compose up -d db
```

`.env` is ignored by Git. `docker compose config` prints the password in plain text, so do not share its output.

### 2. Migrate `appdb`

```powershell
docker compose run --rm flyway info
docker compose run --rm flyway migrate
docker compose run --rm flyway validate
```

Expected on a new database: `info` lists V1–V7 as `Pending`, `migrate` applies all seven, and `validate` passes.

### 3. Inspect the migration history

```powershell
docker compose exec db psql -U app -d appdb -c "SELECT installed_rank, version, description, type, checksum, success FROM flyway_schema_history ORDER BY installed_rank;"
```

### 4. Create, baseline and migrate the legacy database

First create `legacy_appdb` and its V5-equivalent schema with the SQL in [section 9 of the adoption report](../../docs/failure-reports/lab-01-legacy-database-adoption.md#9-reproducibility), step 3. Then run:

```powershell
docker compose run --rm flyway-legacy baseline -baselineVersion=5
docker compose run --rm flyway-legacy info
docker compose run --rm flyway-legacy migrate
docker compose run --rm flyway-legacy validate
```

Check that `info` shows version 5 as `Baseline`, and V6 and V7 as `Pending`, before you run `migrate`.

### 5. Verify both databases

```powershell
docker compose run --rm flyway info
docker compose run --rm flyway-legacy info

foreach ($database in "appdb", "legacy_appdb") {
    docker compose exec db psql -U app -d $database -c "SELECT character_maximum_length FROM information_schema.columns WHERE table_name = 'users' AND column_name = 'full_name';"
    docker compose exec db psql -U app -d $database -c "SELECT to_regclass('public.categories');"
}
```

Expected for both databases: version 7, a length of 200 and an existing `categories` table.

To compare the complete schemas, without the Flyway history tables:

```powershell
$schemas = foreach ($database in "appdb", "legacy_appdb") {
    , (docker compose exec -T db pg_dump -U app --schema-only -T flyway_schema_history $database |
        Where-Object { $_ -notmatch '^\\(un)?restrict' })
}
"Lines: $($schemas[0].Count) and $($schemas[1].Count)"
Compare-Object $schemas[0] $schemas[1]
```

Expected: two equal, non-zero line counts and no differences listed.

### 6. Reproduce the checksum mismatch

Start with no uncommitted changes to V1, because the last step discards them.

```powershell
Add-Content .\database\migrations\V1__create_users.sql "-- edited after being applied"
docker compose run --rm flyway validate   # expected to fail for version 1
git restore .\database\migrations\V1__create_users.sql
docker compose run --rm flyway validate   # expected to pass
```

The local checksum will differ from the recorded one unless the edit is identical.

The invalid SQL test needs a database where V7 is still pending. See [Failure 02](../../docs/failure-reports/lab-01-failure-analysis.md#failure-02-invalid-sql-migration).

### 7. Test persistence

```powershell
docker compose down
docker compose up -d db
docker compose run --rm flyway info
```

> **Warning:** `docker compose down -v` also deletes the `pgdata` volume, including both databases.

## Scope and Limitations

This is a local learning environment, not a production design. The following topics belong to later labs in the curriculum:

- Automated migration testing in CI
- Deployment orchestration across several environments
- Production-grade rollback strategies
- Backup, restore and point-in-time recovery
- Migration performance and locking on large tables or under concurrent load
- Automated schema drift detection
- Ephemeral database branches

## Lab Completion Summary

- [x] Applied V1–V7 to `appdb` and confirmed the history
- [x] Detected an edited migration by its checksum and recovered it from Git
- [x] Triggered a failed migration and confirmed that it rolled back completely
- [x] Corrected and reapplied V7
- [x] Confirmed that data and history survive container recreation
- [x] Baselined an existing database at V5 without replaying V1–V5
- [x] Applied V6 and V7 to `legacy_appdb` and verified the resulting schema
- [x] Confirmed that existing legacy data was unchanged
- [x] Confirmed that adoption leaves the `appdb` schema, data and history unchanged
- [x] Confirmed that the hand-built legacy schema matches V5
- [x] Confirmed that the baseline alone skips V1–V5
- [x] Tested baseline versions that are too high and too low

**Next: Lab 02 — Database Migration Testing.** This lab showed that a migration can pass validation and still fail when it runs. Here, that failure was found by hand. Lab 02 addresses the next question: how to test migrations against a real database before they reach a shared environment.
