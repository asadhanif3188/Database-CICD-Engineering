# Lab 02 — Database Migration Testing

This lab moves database migration verification from manual inspection to repeatable automated tests against a real PostgreSQL database. It tests a clean installation and an incremental upgrade of existing data, then makes a migration fail on purpose, repairs the data and recovers.

**Status:** complete. The lab was run on 2026-12-22. The failure experiment is recorded in one report:

- [Duplicate email migration failure](./docs/failure-reports/lab-02-duplicate-email-migration-failure.md): failure injection, transactional rollback, data repair and recovery

**Curriculum:** Database CI/CD Engineering, lab 02 of 15. **Previous:** [Lab 01 — Database Versioning & Migrations](../lab-01-database-versioning/README.md).

**Contents:** [Overview](#lab-overview) · [Objectives](#learning-objectives) · [Architecture](#lab-architecture) · [Test architecture](#test-architecture) · [Exercises](#implementation-and-exercises) · [Migrations](#migration-inventory) · [Evidence](#evidence-of-achievement) · [Failure injection](#failure-injection-and-recovery) · [Lessons](#engineering-lessons) · [Wow factor](#wow-factor--what-makes-this-lab-valuable) · [Reproduction](#commands-and-reproduction) · [Limitations](#scope-and-limitations) · [Summary](#lab-completion-summary)

## Lab Overview

**Database migration testing** means running migrations against a real database and checking the resulting schema and data, not only that the command succeeded.

The central engineering question is:

> Does a migration not only execute successfully, but also produce the correct schema and preserve or transform existing business data safely?

The lab uses PostgreSQL in Docker, Flyway OSS for versioned schema migrations, and Python with pytest and Psycopg 3 for integration tests. It validates both clean database installation and incremental upgrades against pre-existing data.

It also includes a deliberate migration failure caused by duplicate customer email addresses. That experiment verifies PostgreSQL's transactional rollback, diagnoses and repairs the data-quality issue, and successfully retries the migration.

| Technology | Role in this lab | Version |
|---|---|---|
| PostgreSQL | Real relational database used by the integration tests | Image `postgres:17-alpine`; 17.12 observed |
| Flyway | Applies and tracks versioned SQL migrations | Image `flyway/flyway:11`; OSS 11.20.3 observed |
| Docker Compose | Runs PostgreSQL and Flyway in an isolated environment | Docker 29.8.1; Compose 5.5.1 observed |
| Python | Test runtime | 3.12.6 observed |
| pytest | Test discovery, execution, markers and assertions | `>=8.3,<10`; 9.2.0 observed |
| Psycopg 3 | PostgreSQL driver used by the Python tests | `>=3.2,<4`; 3.3.10 observed |
| python-dotenv | Loads Lab 02's local environment configuration | `>=1.0,<2` |
| PowerShell | Local environment and verification scripts | Run on Windows |
| Git | Versions the migrations, tests and scripts | 2.45.1 observed |

The image tags are major-version tags, not immutable image digests, so a later run may use newer versions. Image pinning is intentionally addressed in Lab 04.

## Learning Objectives

After completing this lab, you should be able to:

1. **Test against a real database:** run migrations against a real PostgreSQL instance in a controlled test environment.
2. **Verify the test target:** test database connectivity, database identity and PostgreSQL version.
3. **Verify a schema:** check application tables, columns, defaults and constraints.
4. **Test constraint enforcement:** prove that foreign-key, unique and check constraints reject invalid data.
5. **Isolate test data:** use PostgreSQL transactions and rollback so that tests leave no records behind.
6. **Test a clean installation:** build the schema from an empty database.
7. **Test an incremental upgrade:** migrate from an earlier schema version with existing records.
8. **Validate data changes:** check data backfills and the preservation of existing values.
9. **Inject a migration failure:** introduce a failure deliberately and inspect its effects.
10. **Verify transactional DDL rollback:** confirm in PostgreSQL that no partial changes remain.
11. **Recover a failed migration:** repair invalid source data and retry.
12. **Verify repeatability:** show that running the Flyway deployment again changes nothing.
13. **Build reusable commands:** write PowerShell scripts for test execution and database-state verification.

## Lab Architecture

One PostgreSQL container hosts three independent databases, each used for a separate experiment. All three use the same migration files.

```mermaid
flowchart LR
    M["database/migrations/<br/>V1–V5, mounted read-only"]
    F["flyway<br/>service"]

    subgraph DB["db service: PostgreSQL 17"]
        A[("migration_test_db<br/>clean install")]
        B[("migration_test_incremental<br/>V4 to V5 upgrade")]
        C[("migration_test_failure<br/>failure and recovery")]
    end

    T["pytest suite<br/>17 tests"]
    S["verify-database.ps1"]
    Q["Manual SQL checks"]
    V[("lab02_pgdata<br/>named volume")]

    M --> F
    F --> A
    F --> B
    F --> C
    A --> T
    B --> T
    A --> S
    C --> Q
    DB --- V
```

| Component | Description |
|---|---|
| `db` | PostgreSQL container `db-cicd-lab02-postgres`, published on port 5432, with a `pg_isready` health check |
| `migration_test_db` | Clean installation and main automated tests. Compose creates it on first start. Final state: V5 |
| `migration_test_incremental` | Incremental V4-to-V5 upgrade with legacy data. Created by hand. Final state: V5 |
| `migration_test_failure` | Duplicate-data failure injection and recovery. Created by hand. Final state: V5 |
| `flyway` | Runs [`database/migrations/`](./database/migrations/) against `migration_test_db` by default. A `-url` option selects another database |
| `lab02_pgdata` | Dedicated named volume that stores the data files of all three databases |

Flyway waits for `db` to be healthy, runs one command and exits. The configuration is in [`docker-compose.yml`](./docker-compose.yml).

The databases share the PostgreSQL container, volume and database user, but have independent schemas, data and Flyway histories. The experiments against the incremental and failure databases do not modify the clean-install database.

> **Important:** A Docker named volume provides persistence across container recreation. It is not a database backup or disaster-recovery strategy.

### Repository structure

```text
lab-02-database-migration-testing/
├── database/
│   └── migrations/
│       ├── V1__create_initial_schema.sql
│       ├── V2__create_order_management.sql
│       ├── V3__add_inventory_and_customer_metadata.sql
│       ├── V4__add_business_integrity_constraints.sql
│       └── V5__backfill_customer_emails.sql
├── docs/
│   └── failure-reports/
│       └── lab-02-duplicate-email-migration-failure.md
├── scripts/
│   ├── run-tests.ps1
│   └── verify-database.ps1
├── tests/
│   ├── conftest.py
│   └── integration/
│       ├── test_database_connection.py
│       ├── test_data_integrity.py
│       ├── test_incremental_migration.py
│       └── test_schema.py
├── .env.example
├── .gitignore
├── docker-compose.yml
├── pytest.ini
├── README.md
└── requirements.txt
```

The local `.env` file is intentionally left out of this inventory because it contains local configuration and must not be committed.

## Test Architecture

### pytest configuration

[`pytest.ini`](./pytest.ini) defines:

- `tests` as the test discovery directory
- `test_*.py`, `Test*` and `test_*` as the naming conventions for test files, classes and functions
- Verbose output and strict marker validation

| Marker | Purpose |
|---|---|
| `integration` | Tests requiring a live PostgreSQL database |
| `migration` | Tests validating migration outcomes |
| `schema` | Tests validating database structure |
| `data` | Tests validating data integrity and transformations |
| `failure` | Reserved for failure-oriented tests |

The `failure` marker is defined but not used by an automated failure-injection test. The duplicate-email failure and recovery scenario was executed and verified manually.

### Database fixtures

[`tests/conftest.py`](./tests/conftest.py) provides four fixtures over two database connections:

| Fixture | Database | Purpose |
|---|---|---|
| `db_connection` | `migration_test_db` | Session-scoped clean-install connection |
| `db_transaction` | `migration_test_db` | Per-test transaction with rollback |
| `incremental_db_connection` | `migration_test_incremental` | Session-scoped incremental database connection |
| `incremental_db_transaction` | `migration_test_incremental` | Per-test transaction with rollback |

Connections are opened once per session. The transaction fixtures yield a connection and roll back after each test, which isolates test writes without permanently adding test records.

> **Important:** The incremental fixture expects `migration_test_incremental` to have already been prepared and migrated through V5. It does not create or migrate that database automatically. See [step 5](#5-prepare-and-upgrade-the-incremental-database).

### Automated test suite

The suite contains 17 tests in four modules.

| Module | Tests | Validates |
|---|---|---|
| [`test_database_connection.py`](./tests/integration/test_database_connection.py) | 3 | PostgreSQL connection availability; expected database identity; PostgreSQL major version (17 or later) |
| [`test_schema.py`](./tests/integration/test_schema.py) | 3 | Expected application tables; required customer columns; business integrity constraints |
| [`test_data_integrity.py`](./tests/integration/test_data_integrity.py) | 6 | Default customer loyalty tier; default product inventory values; rejection of orders referencing a nonexistent customer, duplicate product SKUs and negative product prices; a test customer insert that is then rolled back |
| [`test_incremental_migration.py`](./tests/integration/test_incremental_migration.py) | 5 | Deterministic backfill of legacy customer emails; preservation of an existing email; `NOT NULL` on customer email; existence of the unique email constraint; rejection of a duplicate customer email |

Expected database errors are asserted using Psycopg exception types and PostgreSQL SQLSTATE values:

| Condition | SQLSTATE |
|---|---|
| Foreign-key violation | `23503` |
| Unique violation | `23505` |
| Check violation | `23514` |

The incremental tests validate the resulting V5 database state. The separate manual Flyway experiment in [Exercise 3](#exercise-3--incremental-migration-testing) establishes that V5 was actually applied incrementally from V4.

## Implementation and Exercises

### Exercise 1 — Clean-install testing

The clean-install database, `migration_test_db`, was first confirmed to have no application tables. Flyway then applied V1–V5 successfully.

The resulting schema contained `customers`, `products`, `orders`, `order_items` and `flyway_schema_history`.

The automated suite was then executed against this database. All 12 clean-install connection, schema and data-integrity tests passed.

### Exercise 2 — Test isolation through rollback

Tests that write data use a transaction fixture, so their changes are rolled back.

`test_customer_insert_is_rolled_back` inserts a customer and confirms that the row is visible inside the transaction. The rollback happens after the test ends, so it was checked independently: a separate PostgreSQL query confirmed that the test email was absent.

### Exercise 3 — Incremental migration testing

A clean installation does not prove that a migration will work against an existing database containing business records. This exercise tests V5 against a database that already has a V4 schema and customer records.

1. A separate database, `migration_test_incremental`, was created.
2. Flyway was run with `-target=4`. It applied V1–V4 and stopped at V4.
3. Three legacy customer records were inserted.
4. Flyway was run again without the target option. It detected V4 as the current version and applied only V5.

| Customer | Email before V5 | Email after V5 |
|---|---|---|
| Legacy Customer One | NULL | `customer-1@example.test` |
| Legacy Customer Two | NULL | `customer-2@example.test` |
| Existing Email Customer | `existing-customer@example.test` | `existing-customer@example.test` |

Additional checks confirmed that `customers.email` is `NOT NULL`, that `uq_customers_email` exists and that the Flyway history contains V1–V5, all successful. All five automated incremental migration tests passed.

### Exercise 4 — Failure injection and recovery

A third database, `migration_test_failure`, was migrated through V4 and given two customers with the same non-NULL email. V5 then failed, PostgreSQL rolled it back, the data was repaired and V5 was retried successfully. The details are in [Failure Injection and Recovery](#failure-injection-and-recovery).

### Exercise 5 — Repeatability verification

Flyway `migrate` was executed again against `migration_test_db`, which was already at V5. Flyway reported:

```text
Current version of schema "public": 5
Schema "public" is up to date. No migration necessary.
```

A separate history query confirmed:

| Metric | Result |
|---|---|
| Total migrations | 5 |
| Successful migrations | 5 |
| Current version | 5 |

Repeated execution of the deployment command does not reapply successful versioned migrations. This is an important property for deployment pipelines, although it does not make arbitrary SQL scripts or every possible deployment operation idempotent.

### Exercise 6 — Operational scripts

Two PowerShell scripts make the checks reusable.

| Script | What it does | On failure |
|---|---|---|
| [`run-tests.ps1`](./scripts/run-tests.ps1) | Runs the complete pytest suite with the Lab 02 configuration | Returns a failure exit code |
| [`verify-database.ps1`](./scripts/verify-database.ps1) | Asserts the expected state of `migration_test_db` | Throws an error |

`verify-database.ps1` checks:

- PostgreSQL readiness
- Exactly five successful Flyway migrations at V5
- Presence of all four application tables
- `NOT NULL` on `customers.email`
- Existence of the unique email constraint

Unlike a report-only query script, it asserts expected values and fails if a check does not match.

## Migration Inventory

| Version | Migration | Purpose | Key schema change |
|---|---|---|---|
| V1 | [`create_initial_schema`](./database/migrations/V1__create_initial_schema.sql) | Store customers and products | Tables `customers` and `products`, with generated identity primary keys and creation timestamps |
| V2 | [`create_order_management`](./database/migrations/V2__create_order_management.sql) | Store orders and their items | Tables `orders` and `order_items`; foreign keys from orders to customers, and from order items to orders and products |
| V3 | [`add_inventory_and_customer_metadata`](./database/migrations/V3__add_inventory_and_customer_metadata.sql) | Track inventory and customer details | `products.stock_quantity`, default `0`; `products.reorder_threshold`, default `5`; `customers.phone_number`; `customers.loyalty_tier`, default `STANDARD` |
| V4 | [`add_business_integrity_constraints`](./database/migrations/V4__add_business_integrity_constraints.sql) | Enforce business rules | Unique product SKU; non-negative product unit price, stock quantity and reorder threshold; positive order-item quantity; non-negative order-item unit price; valid order status values |
| V5 | [`backfill_customer_emails`](./database/migrations/V5__backfill_customer_emails.sql) | Require a unique email for every customer | Backfill of missing emails; `NOT NULL` and unique constraint `uq_customers_email` on `customers.email` |

Customer email is nullable in V1 because V5 later demonstrates a controlled backfill and constraint-enforcement migration.

### V5 in detail

V5 performs three operations:

1. Generates deterministic placeholder email addresses for customers whose email is `NULL`, using the customer ID: `customer-<customer_id>@example.test`. The `.test` domain is reserved for testing.
2. Enforces `NOT NULL` on `customers.email`.
3. Adds the unique constraint `uq_customers_email`.

**Migration design consideration:** V5 handles missing email values, but it does not automatically resolve duplicate non-NULL email addresses. The failure experiment demonstrates why existing data must be profiled before a new uniqueness constraint is introduced.

## Evidence of Achievement

The sources are the exercises above (**EX**) and the [failure report](./docs/failure-reports/lab-02-duplicate-email-migration-failure.md) (**FR**).

| # | Engineering capability | Evidence | Verification method | Result |
|---|---|---|---|---|
| 1 | Install V1–V5 on an empty database | Four application tables, schema at version 5 (EX 1) | `flyway migrate`, then queries | Passed |
| 2 | Verify the database connection | 3 tests passed | `test_database_connection.py` | Passed |
| 3 | Verify the schema | 3 tests passed | `test_schema.py` | Passed |
| 4 | Verify data integrity rules | 6 tests passed | `test_data_integrity.py` | Passed |
| 5 | Verify the incremental result | 5 tests passed | `test_incremental_migration.py` | Passed |
| 6 | Run the complete automated suite | 17 tests passed | pytest and `run-tests.ps1` | Passed |
| 7 | Leave no test data behind | Test email absent after rollback (EX 2) | Separate PostgreSQL query | Verified |
| 8 | Upgrade from V4 to V5 | Only V5 applied in the second run (EX 3) | `flyway migrate` with and without `-target=4` | Passed |
| 9 | Backfill legacy emails | Two NULL emails replaced by placeholders (EX 3) | Query and automated test | Passed |
| 10 | Preserve an existing email | `existing-customer@example.test` unchanged (EX 3) | Query and automated test | Passed |
| 11 | Inject a duplicate email failure | V5 failed with SQLSTATE `23505` (FR 3) | `flyway migrate` | Reproduced |
| 12 | Roll back a failed migration | No partial V5 changes and no V5 history row (FR 4) | Schema, data and history queries | Verified |
| 13 | Repair the data | Zero duplicates; all customers preserved (FR 6) | Duplicate-detection query | Passed |
| 14 | Retry and recover | Schema at version 5; five successful entries (FR 6, 7) | `flyway migrate`, then queries | Passed |
| 15 | Repeat the deployment safely | No migration necessary (EX 5) | `flyway migrate` and history query | Verified |
| 16 | Verify the database state by script | All assertions passed (EX 6) | `verify-database.ps1` | Passed |

The complete suite passed twice during the lab:

- Direct pytest execution: 17 passed in 0.48 seconds
- Reusable PowerShell test script: 17 passed in 0.39 seconds

These timings are observations from this local environment, not performance benchmarks.

### Follow-up verification

These checks were run on 2026-12-22, when this README was reviewed. Tests 3 and 4 used a disposable PostgreSQL container with the same image tags; the lab databases were not involved.

| # | Test | Result |
|---|---|---|
| 1 | Ran the complete suite and `verify-database.ps1` again | 17 passed; all assertions passed |
| 2 | Queried the history and customer rows of all three lab databases | All at V5; rows match this README |
| 3 | Repeated the V4-to-V5 upgrade with the data from [step 5](#5-prepare-and-upgrade-the-incremental-database) | Same three emails as in Exercise 3 |
| 4 | Repeated the failure, rollback checks, repair and retry with the SQL from [step 6](#6-reproduce-the-failure-and-recovery) | Same results as in the failure report |

## Failure Injection and Recovery

One data fault was injected into `migration_test_failure`, which had been migrated through V4. The [failure report](./docs/failure-reports/lab-02-duplicate-email-migration-failure.md) has the full details.

| | Duplicate customer emails |
|---|---|
| **What was done** | Two customers were inserted with the same non-NULL email, and a third with no email. V5 was then executed |
| **Expected** | V5 fails when it creates the unique constraint, and leaves no partial changes |
| **Observed** | As expected: PostgreSQL rejected `uq_customers_email` with SQLSTATE `23505`, reporting that `duplicate@example.test` was duplicated |
| **Detected or checked by** | `flyway migrate`, then database queries |
| **Recovery** | Corrected the second customer's email and reran `migrate` |
| **Lesson** | A valid migration can still fail on existing data |

Flyway reported:

```text
Migration ... failed!
Changes successfully rolled back.
```

### Transactional rollback

After the failure, the database was queried directly:

| Check | Observed result |
|---|---|
| Legacy customer's email | Still NULL |
| Email column nullable | YES |
| Unique email constraint | Absent |
| Flyway history | V1–V4 only |
| Original duplicate records | Preserved |

The V5 operations were rolled back in PostgreSQL, and no partial V5 schema changes remained.

### Diagnosis, repair and retry

The duplicate records were identified with a grouped query that also returned their customer IDs. The second customer's email was then corrected:

```sql
UPDATE customers
SET email = 'duplicate-customer-2@example.test'
WHERE customer_id = 2;
```

A subsequent duplicate-detection query returned zero rows, and both customer records were preserved. Flyway was executed again, V5 applied successfully and the database advanced to V5.

| Customer ID | Email before V5 | Email after recovery |
|---|---|---|
| 1 | `duplicate@example.test` | `duplicate@example.test` |
| 2 | `duplicate@example.test` | `duplicate-customer-2@example.test` |
| 3 | NULL | `customer-3@example.test` |

Verification also confirmed that email is `NOT NULL`, that the unique email constraint exists, and that the Flyway history contains V1–V5, all recorded as successful.

`flyway repair` was not required. Flyway OSS 11.20.3 did not leave a failed V5 history row in this PostgreSQL experiment; the history table contained only the four successful migrations.

## Engineering Lessons

- **Migration success is not data correctness.** A migration can execute successfully on an empty database and still fail against production data. Incremental migration tests are essential.
- **Test real database behaviour.** Mocks cannot fully establish PostgreSQL constraint enforcement, transactional DDL behaviour or actual Flyway execution. These tests use a real PostgreSQL instance.
- **Isolate test writes.** Transaction rollback prevents test records from accumulating in the database. Tests must still account for sequence behaviour: PostgreSQL identity and sequence values are not rolled back with the transaction.
- **Profile data before adding constraints.** Before introducing uniqueness or stricter nullability, inspect existing records for violations.
- **Understand migration-tool behaviour.** Do not assume that every failed migration leaves a failed history row or that `flyway repair` is always required. Inspect the actual database and Flyway history before choosing a recovery procedure.
- **Transactional DDL reduces partial-state risk.** PostgreSQL rolled back the earlier V5 statements when the unique constraint creation failed. Verify this behaviour for the database engine and migration operations in use; do not generalize it to every database or every DDL operation.
- **Separate test environments by purpose.** Clean-install, incremental-upgrade and failure-injection databases represent different states. Keeping them separate makes experiments safer and evidence easier to interpret.
- **Verification scripts should assert, not merely print.** A script that prints an unexpected value but exits successfully can create false confidence. The database verification script checks explicit expected values and fails when they are not met.

## Wow Factor — What Makes This Lab Valuable?

A basic migration test usually ends when `migrate` succeeds on an empty database. This lab also tests the states in which migrations fail in practice.

**1. Multiple database states.** The same five migrations were exercised on an empty database, a V4 database with legacy records and a V4 database with invalid data.

**2. Data-aware testing.** The tests check what happened to customer records, including which values were generated and which were left alone, as well as the schema.

**3. Failure-first engineering.** The duplicate email failure was introduced deliberately. The rollback was confirmed by querying the database, not by trusting Flyway's message.

**4. Recovery without shortcuts.** The data was corrected, both customers were kept and the unique constraint was not weakened.

| This lab proves | This lab does not prove |
|---|---|
| V5 upgrades a V4 database with legacy records | V5 performs well on large tables |
| A failed V5 leaves no partial changes in PostgreSQL | Every migration or database engine rolls back cleanly |
| 17 tests pass against prepared databases | Tests run automatically before merge |
| Duplicate emails block V5 and can be repaired | Duplicates are detected before deployment |

**Value to a database or platform team:** the lab provides a small, reproducible reference for testing migrations against realistic database states, with the limits of each result stated.

## Commands and Reproduction

Run these PowerShell commands from the repository root. The lab was executed on Windows with PowerShell, Docker Desktop with Docker Compose, Python 3.12 and Git. PostgreSQL 17 and Flyway OSS 11 run from Docker images.

Port 5432 must be free. Lab 01 publishes the same port, so stop its container first. The commands assume the database user `lab02_user` from [`.env.example`](./.env.example).

Set the Lab 02 path once per terminal:

```powershell
$lab = ".\labs\lab-02-database-migration-testing"
```

### 1. Configure and start PostgreSQL

Copy the example file if the local file does not already exist:

```powershell
if (-not (Test-Path "$lab\.env")) {
    Copy-Item "$lab\.env.example" "$lab\.env"
}
```

Configure the local values in `.env`:

```dotenv
POSTGRES_DB=migration_test_db
POSTGRES_USER=lab02_user
DB_PASSWORD=replace_with_a_local_password
POSTGRES_PORT=5432
```

Use a strong local password. Do not commit `.env` or share its contents. The [`.gitignore`](./.gitignore) excludes `.env` and other environment files while retaining `.env.example`.

`POSTGRES_PORT` is currently informational: Compose publishes port 5432 directly, and the tests read an optional `DB_PORT` that defaults to 5432.

Start PostgreSQL, then check container health and connectivity:

```powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  up -d db

docker ps --filter "name=db-cicd-lab02-postgres"

docker exec db-cicd-lab02-postgres `
  pg_isready -U lab02_user -d migration_test_db
```

### 2. Create the Python environment

```powershell
python -m venv "$lab\.venv"
& "$lab\.venv\Scripts\Activate.ps1"
python -m pip install -r "$lab\requirements.txt"
```

[`requirements.txt`](./requirements.txt) contains:

```text
pytest>=8.3,<10
psycopg[binary]>=3.2,<4
python-dotenv>=1.0,<2
```

Keep the virtual environment active for the test commands below.

### 3. Apply the clean-install migrations

```powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway migrate
```

Expected on a new database: V1–V5 are applied. Running the same command again reports `No migration necessary`.

### 4. Inspect the migration history

```powershell
docker exec db-cicd-lab02-postgres `
  psql -U lab02_user -d migration_test_db `
  -c "SELECT installed_rank, version, description, success FROM flyway_schema_history ORDER BY installed_rank;"
```

### 5. Prepare and upgrade the incremental database

Create the database, migrate it to V4 and insert the legacy records:

```powershell
docker exec db-cicd-lab02-postgres createdb -U lab02_user migration_test_incremental

docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway `
  "-url=jdbc:postgresql://db:5432/migration_test_incremental" `
  "-target=4" migrate

docker exec db-cicd-lab02-postgres `
  psql -U lab02_user -d migration_test_incremental `
  -c "INSERT INTO customers (full_name, email) VALUES ('Legacy Customer One', NULL), ('Legacy Customer Two', NULL), ('Existing Email Customer', 'existing-customer@example.test');"
```

Then apply V5 separately:

```powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway `
  "-url=jdbc:postgresql://db:5432/migration_test_incremental" migrate
```

Expected: the first run stops at V4, and the second applies only V5. Insert the records once, in this order, because the tests expect customer IDs 1 to 3.

### 6. Reproduce the failure and recovery

Create the database, migrate it to V4 and insert the duplicate records:

```powershell
docker exec db-cicd-lab02-postgres createdb -U lab02_user migration_test_failure

docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway `
  "-url=jdbc:postgresql://db:5432/migration_test_failure" `
  "-target=4" migrate

docker exec db-cicd-lab02-postgres `
  psql -U lab02_user -d migration_test_failure `
  -c "INSERT INTO customers (full_name, email) VALUES ('Duplicate Customer One', 'duplicate@example.test'), ('Duplicate Customer Two', 'duplicate@example.test'), ('Legacy Customer Three', NULL);"
```

Run V5, which is expected to fail with SQLSTATE `23505`:

```powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway `
  "-url=jdbc:postgresql://db:5432/migration_test_failure" migrate
```

Confirm the rollback and find the duplicates:

```powershell
docker exec db-cicd-lab02-postgres `
  psql -U lab02_user -d migration_test_failure `
  -c "SELECT customer_id, email FROM customers ORDER BY customer_id;" `
  -c "SELECT is_nullable FROM information_schema.columns WHERE table_name = 'customers' AND column_name = 'email';" `
  -c "SELECT COUNT(*) FROM pg_constraint WHERE conname = 'uq_customers_email';" `
  -c "SELECT version, success FROM flyway_schema_history ORDER BY installed_rank;" `
  -c "SELECT email, COUNT(*) AS duplicate_count, ARRAY_AGG(customer_id ORDER BY customer_id) AS customer_ids FROM customers WHERE email IS NOT NULL GROUP BY email HAVING COUNT(*) > 1;"
```

Expected: customer 3 still has no email, the column is nullable (`YES`), the constraint count is 0, the history ends at V4, and customers 1 and 2 share an email.

Repair the data:

```powershell
docker exec db-cicd-lab02-postgres `
  psql -U lab02_user -d migration_test_failure `
  -c "UPDATE customers SET email = 'duplicate-customer-2@example.test' WHERE customer_id = 2;"
```

Run the V5 `migrate` command again. Expected: V5 is applied and the database is at version 5.

### 7. Run the automated tests

Steps 3 and 5 must be complete, because the suite uses both databases.

```powershell
.\labs\lab-02-database-migration-testing\scripts\run-tests.ps1
```

To run pytest directly, or to run one test module:

```powershell
python -m pytest -c "$lab\pytest.ini"

python -m pytest -c "$lab\pytest.ini" `
  "$lab\tests\integration\test_incremental_migration.py"
```

Expected: 17 tests pass in the full suite, and 5 in the incremental module.

### 8. Verify the database state

```powershell
.\labs\lab-02-database-migration-testing\scripts\verify-database.ps1
```

Expected: `All database verification checks passed.`

> **Warning:** `docker compose down -v` also deletes the `lab02_pgdata` volume, including all three databases.

## Scope and Limitations

This lab establishes a foundation for database migration testing. It does not yet implement the following topics, which belong to later labs in the curriculum:

- GitHub Actions automation
- Immutable container image digest pinning
- Automated provisioning and migration of all test databases
- Automated failure-injection tests in pytest
- Automated migration execution as part of the pytest suite
- Migration performance and large-volume data testing
- Production backup and point-in-time recovery
- Multi-environment deployment promotion

Two results rest on manual work:

- The incremental pytest module validates the prepared V5 database state. The manual Flyway experiment provides the evidence that the database was upgraded from V4 to V5.
- The failure experiment was manually executed and documented. It is not counted among the 17 automated tests.

## Lab Completion Summary

- [x] Provisioned the PostgreSQL environment through Docker Compose
- [x] Configured Flyway OSS
- [x] Created five versioned SQL migrations
- [x] Configured the Python virtual environment
- [x] Installed the pytest and Psycopg dependencies
- [x] Implemented database connection tests
- [x] Implemented schema tests
- [x] Implemented data-integrity tests
- [x] Implemented the transaction rollback fixture
- [x] Implemented the incremental database fixture
- [x] Implemented incremental migration tests
- [x] Passed all 17 automated tests
- [x] Demonstrated the incremental V4-to-V5 upgrade
- [x] Verified the legacy data backfill
- [x] Verified that an existing email was preserved
- [x] Deliberately reproduced the duplicate-data failure
- [x] Independently verified transactional rollback
- [x] Repaired duplicate data without deleting customer records
- [x] Retried V5 successfully and recovered
- [x] Verified Flyway repeatability
- [x] Created a reusable test execution script
- [x] Created a database verification script with assertions
- [x] Created the failure-analysis report

**Final review complete:** repository-wide review, documentation consistency, Git diff inspection and commit.

Lab 02 moves from manually checking database migrations to repeatable integration testing against a real PostgreSQL database. It verifies schema structure, business constraints, transaction isolation, clean installation, incremental upgrades, failure behaviour, recovery and repeatable migration execution.

The most important outcome is not simply that 17 tests pass. It is that migration behaviour has been exercised under multiple database states, including deliberately invalid legacy data, and that the resulting failure and recovery have been independently verified.

**Next: Lab 03 — Atomic & Granular Changesets.**
