# Lab 02 --- Database Migration Testing

> **Curriculum:** Database CI/CD Engineering\
> **Lab:** 02 of 15\
> **Focus:** Automated testing of database migrations against real
> PostgreSQL\
> **Status:** Implementation and core experiments completed; final
> review pending

## 1. Overview

Lab 02 moves database migration verification from manual inspection
toward repeatable automated testing.

The lab uses PostgreSQL in Docker, Flyway OSS for versioned schema
migrations, and Python with pytest and Psycopg 3 for integration tests.
It validates both clean database installation and incremental upgrades
against pre-existing data.

The central engineering question is:

> Does a migration not only execute successfully, but also produce the
> correct schema and preserve or transform existing business data
> safely?

The lab includes a deliberate migration failure caused by duplicate
customer email addresses. The experiment verifies PostgreSQL
transactional rollback, diagnoses and repairs the data-quality issue,
and successfully retries the migration.

## 2. Learning Objectives

By completing this lab, the learner should be able to:

-   Run database migrations against a real PostgreSQL instance in a
    controlled test environment.
-   Test database connectivity, database identity, and PostgreSQL
    version.
-   Verify application tables, columns, defaults, and constraints.
-   Test foreign-key, unique, and check-constraint enforcement.
-   Isolate test data using PostgreSQL transactions and rollback.
-   Test a clean installation from an empty database.
-   Test an incremental upgrade from an earlier schema version with
    existing records.
-   Validate data backfills and preservation of existing values.
-   Deliberately introduce a migration failure and inspect its effects.
-   Verify transactional DDL rollback in PostgreSQL.
-   Repair invalid source data and retry a failed migration.
-   Verify repeatable Flyway deployment execution.
-   Build reusable PowerShell commands for test execution and
    database-state verification.

## 3. Architecture

### 3.1 Components

  -----------------------------------------------------------------------
  Component                           Role
  ----------------------------------- -----------------------------------
  PostgreSQL 17                       Real relational database used by
                                      the integration tests

  Docker Compose                      Runs PostgreSQL and Flyway in an
                                      isolated environment

  Flyway OSS 11                       Applies and tracks versioned SQL
                                      migrations

  Python 3.12                         Test runtime

  pytest                              Test discovery, execution, markers,
                                      and assertions

  Psycopg 3                           PostgreSQL driver used by Python
                                      tests

  python-dotenv                       Loads Lab 02's local environment
                                      configuration

  PowerShell                          Local environment and verification
                                      scripts
  -----------------------------------------------------------------------

### 3.2 Database topology

One PostgreSQL container hosts three independent databases used for
separate experiments.

  ------------------------------------------------------------------------------
  Database                       Purpose                 Final state
  ------------------------------ ----------------------- -----------------------
  `migration_test_db`            Clean installation and  V5
                                 main automated tests

  `migration_test_incremental`   Incremental V4-to-V5    V5
                                 upgrade with legacy
                                 data

  `migration_test_failure`       Duplicate-data failure  V5
                                 injection and recovery
  ------------------------------------------------------------------------------

The databases share the PostgreSQL container but have independent
schemas and data. The experiments against the incremental and failure
databases do not modify the clean-install database.

The Docker Compose service uses a dedicated named volume,
`lab02_pgdata`, for PostgreSQL persistence.

**Important:** A Docker named volume provides persistence across
container recreation. It is not a database backup or disaster-recovery
strategy.

### 3.3 High-level workflow

``` text
SQL migrations (V1–V5)
          |
          v
       Flyway
          |
          v
      PostgreSQL
          |
          +-------------------------------+
          |               |               |
          v               v               v
   Clean install     Incremental       Failure and
     database          upgrade          recovery
          |               |               |
          +---------------+---------------+
                          |
                          v
                Python / pytest tests
                          |
                          v
              Assertions and verification
```

## 4. Repository Structure

``` text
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
└── requirements.txt
```

The local `.env` file is intentionally excluded from this inventory
because it contains local configuration and must not be committed.

## 5. Database Migration Design

Five versioned SQL migrations establish the application schema.

### V1 --- Initial schema

File: `V1__create_initial_schema.sql`

Creates:

-   `customers`
-   `products`

The tables use generated identity primary keys and include creation
timestamps. Customer email is initially nullable because the lab will
later demonstrate a controlled backfill and constraint-enforcement
migration.

### V2 --- Order management

File: `V2__create_order_management.sql`

Creates:

-   `orders`
-   `order_items`

Adds foreign keys from orders to customers, and from order items to
orders and products.

### V3 --- Inventory and customer metadata

File: `V3__add_inventory_and_customer_metadata.sql`

Adds product inventory fields:

-   `stock_quantity`, defaulting to `0`
-   `reorder_threshold`, defaulting to `5`

Adds customer metadata:

-   `phone_number`
-   `loyalty_tier`, defaulting to `STANDARD`

### V4 --- Business integrity constraints

File: `V4__add_business_integrity_constraints.sql`

Adds constraints for:

-   Unique product SKU.
-   Non-negative product unit price.
-   Non-negative stock quantity.
-   Non-negative reorder threshold.
-   Positive order-item quantity.
-   Non-negative order-item unit price.
-   Valid order status values.

### V5 --- Customer email backfill

File: `V5__backfill_customer_emails.sql`

Performs three operations:

1.  Generates deterministic placeholder email addresses for customers
    whose email is `NULL`, using the customer ID:
    `customer-<customer_id>@example.test`
2.  Enforces `NOT NULL` on `customers.email`.
3.  Adds the unique constraint `uq_customers_email`.

The `.test` domain is reserved for testing.

**Migration design consideration:** V5 handles missing email values, but
it does not automatically resolve duplicate non-NULL email addresses.
The failure experiment demonstrates why existing data must be profiled
before a new uniqueness constraint is introduced.

## 6. Environment Setup

### 6.1 Prerequisites

The lab was executed with:

-   Windows and PowerShell.
-   Docker Desktop with Docker Compose.
-   Python 3.12.
-   PostgreSQL 17 through the Docker image.
-   Flyway OSS 11.
-   Git.

The versions observed during this lab were:

  Component    Observed version
  ------------ ------------------
  Python       3.12.6
  pytest       9.2.0
  Psycopg      3.3.10
  PostgreSQL   17.12
  Flyway OSS   11.20.3

The Compose file currently uses `postgres:17-alpine` and
`flyway/flyway:11`. These are major-version tags, not immutable image
digests. Image pinning is intentionally addressed in Lab 04.

### 6.2 Configure environment variables

Copy the example file if the local file does not already exist:

``` powershell
$lab = ".\labs\lab-02-database-migration-testing"

if (-not (Test-Path "$lab\.env")) {
    Copy-Item "$lab\.env.example" "$lab\.env"
}
```

Configure the local values in `.env`:

``` dotenv
POSTGRES_DB=migration_test_db
POSTGRES_USER=lab02_user
DB_PASSWORD=replace_with_a_local_password
POSTGRES_PORT=5432
```

Use a strong local password. Do not commit `.env` or share its contents.

The `.gitignore` excludes `.env` and other environment files while
retaining `.env.example`.

### 6.3 Start PostgreSQL

From the repository root:

``` powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  up -d db
```

Check container health:

``` powershell
docker ps --filter "name=db-cicd-lab02-postgres"
```

Verify database connectivity:

``` powershell
docker exec db-cicd-lab02-postgres `
  pg_isready -U lab02_user -d migration_test_db
```

### 6.4 Create and activate the Python virtual environment

``` powershell
python -m venv "$lab\.venv"

& "$lab\.venv\Scripts\Activate.ps1"
```

Install dependencies:

``` powershell
python -m pip install -r "$lab\requirements.txt"
```

The requirements are:

``` text
pytest>=8.3,<10
psycopg[binary]>=3.2,<4
python-dotenv>=1.0,<2
```

### 6.5 Apply clean-install migrations

Run Flyway:

``` powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway migrate
```

The clean-install database should advance through V1--V5.

## 7. Test Architecture

### 7.1 pytest configuration

`pytest.ini` defines:

-   `tests` as the test discovery directory.
-   `test_*.py` as the test file naming convention.
-   `Test*` as the test class naming convention.
-   `test_*` as the test function naming convention.
-   Verbose output and strict marker validation.

Markers:

  Marker          Purpose
  --------------- -----------------------------------------------------
  `integration`   Tests requiring a live PostgreSQL database
  `migration`     Tests validating migration outcomes
  `schema`        Tests validating database structure
  `data`          Tests validating data integrity and transformations
  `failure`       Reserved for failure-oriented tests

The `failure` marker is currently defined but is not used by an
automated failure-injection test. The duplicate-email failure and
recovery scenario in this lab was executed and verified manually.

### 7.2 Database fixtures

`tests/conftest.py` provides two database connections:

  -------------------------------------------------------------------------------------
  Fixture                        Database                       Purpose
  ------------------------------ ------------------------------ -----------------------
  `db_connection`                `migration_test_db`            Session-scoped
                                                                clean-install
                                                                connection

  `db_transaction`               `migration_test_db`            Per-test transaction
                                                                with rollback

  `incremental_db_connection`    `migration_test_incremental`   Session-scoped
                                                                incremental database
                                                                connection

  `incremental_db_transaction`   `migration_test_incremental`   Per-test transaction
                                                                with rollback
  -------------------------------------------------------------------------------------

The transaction fixtures yield a connection and roll back after each
test. This isolates test writes without permanently adding test records.

The database connection fixture is session-scoped, while transaction
rollback occurs after each test using the corresponding transaction
fixture.

**Important:** The incremental fixture expects
`migration_test_incremental` to have already been prepared and migrated
through V5. It does not create or migrate that database automatically.

## 8. Automated Integration Tests

The current automated suite contains 17 tests.

### 8.1 Database connection tests --- 3 tests

File: `tests/integration/test_database_connection.py`

Validates:

-   PostgreSQL connection availability.
-   Expected database identity.
-   PostgreSQL major version.

### 8.2 Schema tests --- 3 tests

File: `tests/integration/test_schema.py`

Validates:

-   Expected application tables.
-   Required customer columns.
-   Business integrity constraints.

### 8.3 Data integrity tests --- 6 tests

File: `tests/integration/test_data_integrity.py`

Validates:

-   Default customer loyalty tier.
-   Default product inventory values.
-   Rejection of orders referencing a nonexistent customer.
-   Rejection of duplicate product SKUs.
-   Rejection of negative product prices.
-   Rollback of a test customer insert.

The expected database errors are asserted using Psycopg exception types
and PostgreSQL SQLSTATE values where applicable:

  Condition               SQLSTATE
  ----------------------- ----------
  Foreign-key violation   `23503`
  Unique violation        `23505`
  Check violation         `23514`

### 8.4 Incremental migration tests --- 5 tests

File: `tests/integration/test_incremental_migration.py`

Validates:

-   Deterministic backfill of legacy customer emails.
-   Preservation of an existing customer email.
-   `NOT NULL` enforcement on customer email.
-   Existence of the unique email constraint.
-   Rejection of a duplicate customer email.

These tests validate the resulting V5 database state. The separate
manual Flyway experiment establishes that V5 was actually applied
incrementally from V4.

## 9. Clean-Install Testing

The clean-install database, `migration_test_db`, was initially confirmed
to have no application tables.

Flyway applied V1--V5 successfully.

The resulting schema contained:

-   `customers`
-   `products`
-   `orders`
-   `order_items`
-   `flyway_schema_history`

The automated suite was then executed against this database.

All 12 clean-install connection, schema, and data-integrity tests passed.

The transaction-isolation test was also independently checked with a
PostgreSQL query confirming that its test email was absent after
rollback.

## 10. Incremental Migration Testing

### 10.1 Objective

A clean installation does not prove that a migration will work against
an existing database containing business records.

The incremental experiment tests V5 against a database that already has
a V4 schema and customer records.

### 10.2 Prepare the database at V4

A separate database, `migration_test_incremental`, was created.

Flyway was executed with a target of V4:

``` powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway `
  -url=jdbc:postgresql://db:5432/migration_test_incremental `
  -target=4 migrate
```

Flyway applied V1--V4 and stopped at V4.

### 10.3 Insert legacy data

Three customer records were inserted:

  Customer                  Email before V5
  ------------------------- --------------------------------
  Legacy Customer One       NULL
  Legacy Customer Two       NULL
  Existing Email Customer   existing-customer@example.test

### 10.4 Apply V5 separately

Flyway was executed again without the target option:

``` powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" `
  run --rm flyway `
  -url=jdbc:postgresql://db:5432/migration_test_incremental migrate
```

Flyway detected V4 as the current version and applied only V5.

### 10.5 Verify the result

  Customer                  Email after V5
  ------------------------- --------------------------------
  Legacy Customer One       customer-1@example.test
  Legacy Customer Two       customer-2@example.test
  Existing Email Customer   existing-customer@example.test

Additional checks confirmed:

-   `customers.email` is `NOT NULL`.
-   `uq_customers_email` exists.
-   Flyway history contains V1--V5, all successful.

All five automated incremental migration tests passed.

## 11. Failure Injection and Recovery

A separate database, `migration_test_failure`, was created to test a
realistic migration failure.

The database was migrated through V4.

### 11.1 Inject the failure

Two customers were inserted with the same non-NULL email:

  Customer ID   Email
  ------------- ------------------------
  1             duplicate@example.test
  2             duplicate@example.test
  3             NULL

V5 was then executed.

### 11.2 Observed failure

PostgreSQL rejected creation of `uq_customers_email`.

Observed SQLSTATE:

``` text
23505
```

The error reported that `duplicate@example.test` already existed.

Flyway reported:

``` text
Migration ... failed!
Changes successfully rolled back.
```

### 11.3 Verify transactional rollback

After the failure:

  Check                        Observed result
  ---------------------------- -----------------
  Legacy customer's email      Still NULL
  Email column nullable        YES
  Unique email constraint      Absent
  Flyway history               V1--V4 only
  Original duplicate records   Preserved

This demonstrated that the V5 operations were rolled back in PostgreSQL.
No partial V5 schema changes remained.

Flyway OSS 11.20.3 did not leave a failed V5 history row in this
PostgreSQL experiment. The history table contained only the four
successful migrations.

### 11.4 Diagnose and repair the data

The duplicate records were identified with a grouped query and their
customer IDs.

The second customer's email was corrected:

``` sql
UPDATE customers
SET email = 'duplicate-customer-2@example.test'
WHERE customer_id = 2;
```

A subsequent duplicate-detection query returned zero rows.

Both customer records were preserved.

### 11.5 Retry the migration

Flyway was executed again.

V5 applied successfully and the database advanced to V5.

No `flyway repair` operation was required because the failed migration
had not left a failed history record.

### 11.6 Verify recovery

Final customer data:

  Customer ID   Email
  ------------- -----------------------------------
  1             duplicate@example.test
  2             duplicate-customer-2@example.test
  3             customer-3@example.test

Verification also confirmed:

-   Email is `NOT NULL`.
-   The unique email constraint exists.
-   Flyway history contains V1--V5.
-   All five migrations are recorded as successful.

The full incident report is available at:

`docs/failure-reports/lab-02-duplicate-email-migration-failure.md`

## 12. Repeatability Verification

Flyway `migrate` was executed again against `migration_test_db`, which
was already at V5.

Flyway reported:

``` text
Current version of schema "public": 5
Schema "public" is up to date. No migration necessary.
```

A separate history query confirmed:

  Metric                    Result
  ----------------------- --------
  Total migrations               5
  Successful migrations          5
  Current version                5

This demonstrates that repeated execution of the deployment command does
not reapply already successful versioned migrations.

This is an important property for deployment pipelines, although it does
not make arbitrary SQL scripts or every possible deployment operation
idempotent.

## 13. Operational Scripts

### 13.1 Run the complete test suite

Script: `scripts/run-tests.ps1`

From the repository root:

``` powershell
.\labs\lab-02-database-migration-testing\scripts\run-tests.ps1
```

The script invokes pytest with the Lab 02 configuration and returns a
failure exit code when the suite fails.

### 13.2 Verify database state

Script: `scripts/verify-database.ps1`

From the repository root:

``` powershell
.\labs\lab-02-database-migration-testing\scripts\verify-database.ps1
```

The script checks:

-   PostgreSQL readiness.
-   Exactly five successful Flyway migrations at V5.
-   Presence of all four application tables.
-   `NOT NULL` on `customers.email`.
-   Existence of the unique email constraint.

Unlike a report-only query script, it asserts expected values and throws
an error if a check fails.

The verification script targets `migration_test_db`.

## 14. Execution Reference

Set the Lab 02 path from the repository root:

``` powershell
$lab = ".\labs\lab-02-database-migration-testing"
```

Start PostgreSQL:

``` powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" up -d db
```

Apply clean-install migrations:

``` powershell
docker compose --env-file "$lab\.env" `
  -f "$lab\docker-compose.yml" run --rm flyway migrate
```

Run the automated tests:

``` powershell
.\labs\lab-02-database-migration-testing\scripts\run-tests.ps1
```

Verify database state:

``` powershell
.\labs\lab-02-database-migration-testing\scripts\verify-database.ps1
```

Run pytest directly:

``` powershell
python -m pytest -c "$lab\pytest.ini"
```

Run one test module:

``` powershell
python -m pytest -c "$lab\pytest.ini" `
  "$lab\tests\integration\test_incremental_migration.py"
```

Inspect Flyway history:

``` powershell
docker exec db-cicd-lab02-postgres `
  psql -U lab02_user -d migration_test_db `
  -c "SELECT installed_rank, version, description, success FROM flyway_schema_history ORDER BY installed_rank;"
```

## 15. Observed Results

  Validation                          Result
  ----------------------------------- ------------------------
  Clean installation V1--V5           Passed
  Database connection tests           3 passed
  Schema tests                        3 passed
  Data-integrity tests                6 passed
  Incremental migration tests         5 passed
  Complete automated suite            17 passed
  Incremental V4-to-V5 migration      Passed
  Legacy email backfill               Passed
  Existing email preservation         Passed
  Duplicate email failure injection   Reproduced
  PostgreSQL transactional rollback   Verified
  Data repair                         Passed
  Migration retry and recovery        Passed
  Repeat Flyway execution             No migration necessary
  Database verification script        All assertions passed

The complete automated test suite passed twice during the lab:

-   Direct pytest execution: 17 passed in 0.48 seconds.
-   Reusable PowerShell test script: 17 passed in 0.39 seconds.

These timings are observations from this local environment, not
performance benchmarks.

## 16. Engineering Lessons

### 16.1 Migration success is not data correctness

A migration can execute successfully on an empty database and still fail
against production data. Incremental migration tests are essential.

### 16.2 Test real database behaviour

Mocks cannot fully establish PostgreSQL constraint enforcement,
transactional DDL behaviour, or actual Flyway execution. These tests use
a real PostgreSQL instance.

### 16.3 Isolate test writes

Transaction rollback prevents test records from accumulating in the
database. Tests must still account for sequence behaviour: PostgreSQL
identity/sequence values are not necessarily rolled back when a
transaction is rolled back.

### 16.4 Profile data before adding constraints

Before introducing uniqueness or stricter nullability, inspect existing
records for violations.

### 16.5 Understand migration-tool behaviour

Do not assume that every failed migration leaves a failed history row or
that `flyway repair` is always required. Inspect the actual database and
Flyway history before choosing a recovery procedure.

### 16.6 Transactional DDL reduces partial-state risk

PostgreSQL rolled back the earlier V5 statements when the unique
constraint creation failed. This behaviour should be verified for the
database engine and migration operations in use; it should not be
generalized to every database or every DDL operation.

### 16.7 Separate test environments by purpose

Clean-install, incremental-upgrade, and failure-injection databases
represent different states. Keeping them separate makes experiments
safer and evidence easier to interpret.

### 16.8 Verification scripts should assert, not merely print

A script that prints an unexpected value but exits successfully can
create false confidence. The database verification script checks
explicit expected values and fails when they are not met.

## 17. Scope and Limitations

This lab establishes a foundation for database migration testing. It
does not yet implement:

-   GitHub Actions automation.
-   Immutable container image digest pinning.
-   Automated provisioning and migration of all test databases.
-   Automated failure-injection tests in pytest.
-   Automated migration execution as part of the pytest suite.
-   Migration performance and large-volume data testing.
-   Production backup and point-in-time recovery.
-   Multi-environment deployment promotion.

These subjects are addressed in later curriculum labs.

The incremental pytest module validates the prepared V5 database state.
The manual Flyway experiment provides the evidence that the database was
upgraded from V4 to V5.

The failure experiment was manually executed and documented; it is not
counted among the 17 automated tests.

## 18. Completion Checklist

-   [x] PostgreSQL environment provisioned through Docker Compose.
-   [x] Flyway OSS configured.
-   [x] Five versioned SQL migrations created.
-   [x] Python virtual environment configured.
-   [x] pytest and Psycopg dependencies installed.
-   [x] Database connection tests implemented.
-   [x] Schema tests implemented.
-   [x] Data-integrity tests implemented.
-   [x] Transaction rollback fixture implemented.
-   [x] Incremental database fixture implemented.
-   [x] Incremental migration tests implemented.
-   [x] All 17 automated tests passed.
-   [x] Incremental V4-to-V5 upgrade demonstrated.
-   [x] Legacy data backfill verified.
-   [x] Existing email preservation verified.
-   [x] Duplicate-data failure deliberately reproduced.
-   [x] Transactional rollback independently verified.
-   [x] Duplicate data repaired without deleting customer records.
-   [x] V5 successfully retried and recovered.
-   [x] Flyway repeatability verified.
-   [x] Reusable test execution script created.
-   [x] Database verification script created with assertions.
-   [x] Failure-analysis report created.

**Pending final review:** repository-wide review, documentation
consistency, Git diff inspection, and commit.

## 19. Conclusion

Lab 02 demonstrates how to move from manually checking database
migrations to repeatable integration testing against a real PostgreSQL
database.

The lab verifies schema structure, business constraints, transaction
isolation, clean installation, incremental upgrades, failure behaviour,
recovery, and repeatable migration execution.

The most important outcome is not simply that 17 tests pass. It is that
migration behaviour has been exercised under multiple database states,
including deliberately invalid legacy data, and the resulting failure
and recovery have been independently verified.

**Next curriculum lab:** Lab 03 --- Atomic & Granular Changesets.
