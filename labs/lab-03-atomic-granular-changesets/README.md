# Lab 03 — Atomic & Granular Changesets

This lab replaces a customer's `full_name` column with `first_name` and `last_name` in small, separately verified migrations that take application compatibility into account. It then makes four migrations fail on purpose, checks what PostgreSQL rolled back, and recovers each one by correcting the cause and retrying.

**Status:** complete. The lab was run on 2026-12-22. All four failure experiments are recorded in one report:

- [Migration failure experiments](./docs/failure-reports/lab-03-migration-failure-experiments.md): invalid SQL, duplicate emails, malformed data and a premature contract migration

**Curriculum:** Database CI/CD Engineering, lab 03 of 15. **Previous:** [Lab 02 — Database Migration Testing](../lab-02-database-migration-testing/README.md).

**Contents:** [Overview](#lab-overview) · [Objectives](#learning-objectives) · [Architecture](#lab-architecture) · [Exercises](#implementation-and-exercises) · [Migrations](#migration-inventory) · [Compatibility](#application-compatibility-matrix) · [Evidence](#evidence-of-achievement) · [Failure injection](#failure-injection-and-recovery) · [Lessons](#engineering-lessons) · [Wow factor](#wow-factor--what-makes-this-lab-valuable) · [Reproduction](#commands-and-reproduction) · [Limitations](#scope-and-limitations) · [Summary](#lab-completion-summary)

## Lab Overview

An **atomic** changeset is applied completely or not at all. A **granular** changeset groups only logically related work, so that it can be reviewed, verified and retried on its own.

The central engineering question is:

> How can a schema change be divided so that every intermediate state is known, verifiable and compatible with the application versions that are still running?

Renaming or splitting a column in one step breaks every application instance that still uses the old column. The lab uses **expand and contract** instead: add the new columns, copy the data, move the writers, enforce the new rules, and only then remove the old column.

| Technology | Role in this lab | Version |
|---|---|---|
| PostgreSQL | Hosts the three lab databases | Image `postgres:17-alpine`; 17.12 observed |
| Flyway | Applies and tracks versioned SQL migrations | Image `flyway/flyway:11`; OSS 11.20.3 observed |
| Docker Compose | Runs PostgreSQL and the Flyway commands | Configuration in [`docker-compose.yml`](./docker-compose.yml) |
| Python | Test runtime | 3.12.6 observed |
| pytest | Runs the database-state tests | `>=8.0,<10.0`; 9.2.0 observed |
| Psycopg 3 | PostgreSQL driver used by the tests | `>=3.2,<4.0`; 3.3.10 observed |
| python-dotenv | Loads the local `.env` file for the tests | `>=1.0,<2.0` |
| PowerShell | Runs the tests and the database verifier | Run on Windows |

The image tags are major-version tags, so a later run may use newer versions. Digest pinning is deferred to Lab 04.

## Learning Objectives

After completing this lab, you should be able to:

1. **Design granular changesets:** divide a schema change into migrations that each have one purpose.
2. **Apply expand and contract:** replace a column without removing the old one prematurely.
3. **Write a deterministic backfill:** transform existing data by an explicit rule and check the result.
4. **Reason about compatibility:** state which application versions each schema version supports.
5. **Reconcile data before enforcement:** find and fix rows written after the backfill.
6. **Place constraints deliberately:** treat `NOT NULL` and `DROP COLUMN` as deployment decisions.
7. **Inject migration failures:** trigger syntax, uniqueness, nullability and dependency errors in isolated databases.
8. **Verify a rollback independently:** check schema, data and Flyway history after a failure.
9. **Recover forward:** correct the cause and retry, without Undo migrations or `CASCADE`.
10. **Automate final-state checks:** verify databases through read-only tests and an asserting script.

## Lab Architecture

One PostgreSQL container hosts three logical databases. They use the same migration files, but stop at different versions.

```mermaid
flowchart LR
    subgraph REPO["Git repository: Lab 03"]
        M["migrations/<br/>V1–V9"]
        T["tests/<br/>10 pytest tests"]
        R["scripts/run-tests.ps1"]
        S["scripts/verify-database.ps1"]
    end

    subgraph DC["Docker Compose"]
        F["flyway<br/>one-off service"]
        subgraph DB["db service: PostgreSQL 17"]
            A[("lab03_db<br/>V6, 9 customers")]
            B[("lab03_failure_db<br/>V9, 7 customers")]
            C[("lab03_contract_db<br/>V6, 5 customers")]
        end
        V[("lab03_pgdata<br/>named volume")]
    end

    M -->|"mounted read-only"| F
    F -->|"V1–V6"| A
    F -->|"V1–V9"| B
    F -->|"V1–V6"| C
    R --> T
    T -->|"Psycopg, read-only"| DB
    S -->|"docker exec psql"| DB
    DB --- V
```

| Component | Description |
|---|---|
| `db` | PostgreSQL container `db-cicd-lab03-postgres`, published on port 5432 by default, with a `pg_isready` health check |
| `flyway` | Waits for `db` to be healthy, runs one command and exits. Targets `lab03_db` unless `FLYWAY_URL` is overridden |
| `lab03_pgdata` | Named volume that stores all three databases. Compose creates it as `lab-03-atomic-granular-changesets_lab03_pgdata` |

### Databases

| Database | Purpose | Final version | Customers |
|---|---|---:|---:|
| `lab03_db` | Successful expand-and-contract path | V6 | 9 |
| `lab03_failure_db` | Failure and recovery of V7, V8 and V9 | V9 | 7 |
| `lab03_contract_db` | Failure and recovery of a premature V6 | V6 | 5 |

Compose creates `lab03_db` on first start. The other two were created separately. No failure was injected into `lab03_db`, and **V7–V9 were never applied to it**.

The customer counts differ because each database went through a different experiment:

- **`lab03_db`:** 5 customers from V1, plus 4 from the compatibility experiments.
- **`lab03_failure_db`:** 5 from V1, plus 2 inserted to provoke the V8 failure.
- **`lab03_contract_db`:** only the 5 from V1.

The separation is logical. The databases share one server, one volume and one database user.

### Repository structure

```text
lab-03-atomic-granular-changesets/
├── docs/
│   └── failure-reports/
│       └── lab-03-migration-failure-experiments.md
├── migrations/
│   ├── V1__create_customers_table.sql
│   ├── V2__add_customer_name_columns.sql
│   ├── V3__backfill_customer_names.sql
│   ├── V4__enforce_customer_name_requirements.sql
│   ├── V5__allow_new_name_only_writes.sql
│   ├── V6__drop_legacy_full_name_column.sql
│   ├── V7__add_customer_account_status.sql
│   ├── V8__enforce_case_insensitive_email_uniqueness.sql
│   └── V9__backfill_customer_email_domains.sql
├── scripts/
│   ├── run-tests.ps1
│   └── verify-database.ps1
├── tests/
│   ├── conftest.py
│   └── test_database_states.py
├── .env.example
├── .gitignore
├── docker-compose.yml
├── README.md
└── requirements.txt
```

The local `.env` file holds the database password. It is ignored by Git and left out of this listing.

## Implementation and Exercises

Exercises 1–6 were carried out on `lab03_db`. The application versions in them are **simulated by SQL statements** that write the columns each version would write. No application was built or deployed.

```mermaid
flowchart LR
    V1["V1<br/>Original schema"] --> V2["V2<br/>Expand"]
    V2 --> V3["V3<br/>Backfill"]
    V3 --> RC["Bridge writes and<br/>reconciliation<br/>(manual)"]
    RC --> V4["V4<br/>Enforce"]
    V4 --> V5["V5<br/>Transition"]
    V5 --> V6["V6<br/>Contract"]
```

### Exercise 1 — Original schema (V1)

V1 creates the table used by the old application and inserts five representative customers:

```sql
CREATE TABLE customers (
    customer_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR(200) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

The sample names include three words, a single word and irregular whitespace, so that the backfill has edge cases to handle.

### Exercise 2 — Expand (V2)

V2 adds `first_name` and `last_name`, both `VARCHAR(100)` and nullable. The columns must be nullable at this point, because the old application does not know about them and its inserts would otherwise fail.

### Exercise 3 — Backfill (V3)

V3 fills the new columns from `full_name` in one `UPDATE`, and leaves `full_name` unchanged. The rule is:

1. Trim leading and trailing whitespace with `btrim`.
2. Collapse each run of whitespace to one space with `regexp_replace`.
3. Use the first token as `first_name`.
4. Use everything after the first space as `last_name`.
5. If there is only one token, use an empty string for `last_name`.

| Original `full_name` | `first_name` | `last_name` |
|---|---|---|
| `Asad Hanif` | `Asad` | `Hanif` |
| `Muhammad Asad Hanif` | `Muhammad` | `Asad Hanif` |
| `Ali Raza` | `Ali` | `Raza` |
| `Madonna` | `Madonna` | `''` |
| `'  Ali  Raza  '` | `Ali` | `Raza` |

The empty string is a deliberate choice. It means "this customer has no last name", while `NULL` means "this row has not been converted". Keeping the two apart is what allows V4 to enforce `NOT NULL`.

> **Important:** This is a deterministic convention for the lab, not a general way to parse names. It cannot know which part of a name is a family name.

### Exercise 4 — Bridge compatibility and reconciliation

A backfill covers only the rows that exist when it runs. Two writes after V3 showed why that matters:

| Simulated writer | Customer | Columns written | Result |
|---|---|---|---|
| Old application | Sara Ahmed | `full_name` only | Accepted, but `first_name` and `last_name` were `NULL` |
| Bridge application | Usman Tariq | All three name columns | Accepted, and both representations matched |

The old writer still worked, but it left a gap in the new representation. Sara's row was reconciled with the V3 rule, and a query confirmed that no `NULL` names remained.

Reconciliation is only final once the old writers have stopped. Until then, any of them can create another gap.

### Exercise 5 — Enforce and transition (V4, V5)

**V4** sets `first_name` and `last_name` to `NOT NULL`. This makes old application writes incompatible, because they do not supply those columns.

**V5** drops `NOT NULL` from `full_name`. Until then, a writer that supplies only the new columns is rejected by the old column's constraint. After V5, a simulated new application inserted Hassan Khan without a `full_name`: the new columns were populated and `full_name` was `NULL`.

V4 and V5 are separate because they are different deployment boundaries:

- **V4** closes the door on old writers. It requires that they have been retired and that the data is reconciled.
- **V5** opens the door to new writers. It requires that readers of `full_name` can accept `NULL`.

### Exercise 6 — Contract (V6)

V6 drops `full_name`. Ayesha Malik was then inserted using only the new columns, which confirmed that writes work after the contract phase.

V6 is the point of no return in this sequence. The original text, including its whitespace, can no longer be read from the table, and no later migration can reconstruct it exactly. V6 therefore requires that both the old and the bridge application versions have been retired.

### Exercise 7 — Further integrity migrations (V7–V9)

Three more migrations were run on `lab03_failure_db`. Each groups related work and was made to fail before it succeeded.

**V7** adds a status column, its allowed values and an index:

```sql
ALTER TABLE customers
    ADD COLUMN account_status VARCHAR(20) NOT NULL DEFAULT 'active';

ALTER TABLE customers
    ADD CONSTRAINT chk_customers_account_status
    CHECK (account_status IN ('active', 'inactive', 'suspended'));

CREATE INDEX idx_customers_account_status
    ON customers (account_status);
```

**V8** prevents emails that differ only by case:

```sql
CREATE UNIQUE INDEX uq_customers_email_lower
    ON customers (lower(email));
```

**V9** adds a column, backfills it and then enforces it:

```sql
ALTER TABLE customers
    ADD COLUMN email_domain VARCHAR(255);

UPDATE customers
SET email_domain = NULLIF(split_part(email, '@', 2), '');

ALTER TABLE customers
    ALTER COLUMN email_domain SET NOT NULL;
```

V9 combines add, backfill and enforce in one file, while V2–V4 kept them apart. V2–V4 need the gaps, because application versions change between those steps. V9 adds a derived column in a database with no concurrent writers. With live writers, V9 would need the same staged approach: an application that does not supply `email_domain` cannot insert customers after V9.

### Exercise 8 — Automated state verification

**Python tests.** [`tests/test_database_states.py`](./tests/test_database_states.py) contains ten tests:

| Database | Tests | Validates |
|---|---:|---|
| `lab03_db` | 3 | Version is 6; new name columns exist, are `NOT NULL`, and `full_name` is gone; nine customers with no `NULL` names |
| `lab03_failure_db` | 6 | Version is 9; unique `lower(email)` index exists; domain backfill is complete for seven customers; customers 6 and 7 still exist; `email_domain` is `NOT NULL`; no case-insensitive duplicates |
| `lab03_contract_db` | 1 | Version is 6; `full_name` is gone; new name columns exist; five customers |

[`tests/conftest.py`](./tests/conftest.py) loads the lab's `.env` file and provides a connection factory. Every connection starts with:

```python
connection.execute("SET TRANSACTION READ ONLY")
```

PostgreSQL then rejects writes to the lab tables in that transaction, so a faulty test cannot alter the state it is meant to check.

**Scripts.**

| Script | What it does | On failure |
|---|---|---|
| [`run-tests.ps1`](./scripts/run-tests.ps1) | Runs pytest with the Python interpreter in the lab's `.venv`, regardless of which environment is active | Throws an error |
| [`verify-database.ps1`](./scripts/verify-database.ps1) | Queries all three databases through `docker exec` and `psql`, without pytest | Throws an error at the first mismatch |

The verifier makes 12 assertions: four for `lab03_db`, five for `lab03_failure_db` and three for `lab03_contract_db`. It also prints the PostgreSQL version, which is information and not an assertion.

Both checks verify the **final state** of prepared databases. They do not create the databases, run the migrations or repeat the failure experiments.

## Migration Inventory

| Version | Migration | Purpose | Key change | Applied to |
|---|---|---|---|---|
| V1 | [`create_customers_table`](./migrations/V1__create_customers_table.sql) | Establish the original schema | Table `customers` with `full_name`; five sample rows | All three |
| V2 | [`add_customer_name_columns`](./migrations/V2__add_customer_name_columns.sql) | Expand | Nullable `first_name` and `last_name`, `VARCHAR(100)` | All three |
| V3 | [`backfill_customer_names`](./migrations/V3__backfill_customer_names.sql) | Backfill | New columns populated from `full_name` | All three |
| V4 | [`enforce_customer_name_requirements`](./migrations/V4__enforce_customer_name_requirements.sql) | Enforce | `first_name` and `last_name` become `NOT NULL` | All three |
| V5 | [`allow_new_name_only_writes`](./migrations/V5__allow_new_name_only_writes.sql) | Transition | `full_name` becomes nullable | All three |
| V6 | [`drop_legacy_full_name_column`](./migrations/V6__drop_legacy_full_name_column.sql) | Contract | `full_name` is dropped | All three |
| V7 | [`add_customer_account_status`](./migrations/V7__add_customer_account_status.sql) | Track account status | `account_status VARCHAR(20) NOT NULL DEFAULT 'active'`; check on three values; B-tree index | `lab03_failure_db` |
| V8 | [`enforce_case_insensitive_email_uniqueness`](./migrations/V8__enforce_case_insensitive_email_uniqueness.sql) | Prevent emails that differ only by case | Unique index on `lower(email)` | `lab03_failure_db` |
| V9 | [`backfill_customer_email_domains`](./migrations/V9__backfill_customer_email_domains.sql) | Store the email domain | `email_domain VARCHAR(255)`, backfilled and then `NOT NULL` | `lab03_failure_db` |

V8 leaves the case-sensitive unique constraint from V1 in place. The new index is stricter, so the old constraint is now redundant for uniqueness. Removing it would take a new migration, after checking that nothing depends on it.

## Application Compatibility Matrix

The matrix is a model, not the result of running real applications. It defines three application versions by the columns they use:

- **Old:** reads and writes `full_name` only.
- **Bridge:** reads and writes both representations.
- **New:** reads and writes `first_name` and `last_name` only.

| Database state | Old application | Bridge application | New application |
|---|---|---|---|
| V1 | Supported | No | No |
| V2 | Supported | Supported | Not yet |
| V3 | Supported | Supported | Transition |
| V4 | Unsupported: writes fail because the new columns are `NOT NULL` | Supported | Not yet: `full_name` is still `NOT NULL` |
| V5 | Unsupported | Supported | Supported |
| V6 | Unsupported | Unsupported | Supported |

"Transition" at V3 means that existing rows can be read through the new columns, but writes that supply only those columns are still rejected.

| Phase | Version | Meaning | Required before moving on |
|---|---|---|---|
| Expand | V2 | Add new columns and keep the old one | Nothing depends on the new columns yet |
| Backfill | V3 | Populate the new columns for existing customers | Results checked against the rule |
| Bridge | V2–V5 | Run a version that keeps both representations in step | Old writers retired, gaps reconciled |
| Enforce | V4 | Require the new columns | No `NULL` values in them |
| Transition | V5 | Allow writers that ignore `full_name` | Old and bridge instances retired |
| Contract | V6 | Remove the old column | — |

Under the defined compatibility model, only the bridge application is compatible with V4. In a real deployment, V4 would therefore be a coordinated step: old instances would have to be retired first, and new instances could not start until V5.

The simulations covered an old and a bridge write after V3, a new write after V5 and a new write after V6. The other cells are derived from the constraints in each schema version. No rolling, blue/green or concurrent deployment was tested.

## Evidence of Achievement

The sources are the exercises above (**EX**) and the numbered experiments in the [failure report](./docs/failure-reports/lab-03-migration-failure-experiments.md) (**FR**). **Manual** means that the step was run and checked by hand during the lab. **Automated** means that pytest or the verifier checks the final state.

| # | Engineering capability | Evidence | Verification method | Result |
|---|---|---|---|---|
| 1 | Expand without breaking old writers | An insert with only `full_name` succeeded after V3 (EX 4) | Manual: simulated old write | Verified |
| 2 | Backfill customer names | Five names converted by the stated rule (EX 3) | Manual: query of `customers` | Verified |
| 3 | Normalize whitespace | `'  Ali  Raza  '` became `Ali` and `Raza` (EX 3) | Manual: query of `customers` | Verified |
| 4 | Preserve `full_name` until V6 | V3–V5 do not change its values (EX 3) | Review of the V3–V5 SQL | Verified |
| 5 | Support bridge writes | Usman Tariq stored in both representations (EX 4) | Manual: simulated bridge write | Verified |
| 6 | Reconcile late writes | No `NULL` names remained before V4 (EX 4) | Manual: update, then query | Verified |
| 7 | Enforce `NOT NULL` at V4 | Both new columns are `NOT NULL` (EX 5) | Manual; automated on `lab03_db` | Verified |
| 8 | Allow new-only writes at V5 | Hassan Khan stored with `full_name` as `NULL` (EX 5) | Manual: simulated new write | Verified |
| 9 | Remove the legacy column at V6 | `full_name` is absent (EX 6) | Manual; automated | Verified |
| 10 | Write after the contract phase | Ayesha Malik stored; nine customers in total (EX 6) | Manual insert; automated count | Verified |
| 11 | Roll back an invalid V7 | SQLSTATE `42601`; no column, check, index or V7 history row (FR 1) | Manual: schema and history queries | Verified |
| 12 | Recover V7 | Column, check and index exist; five customers `active` (FR 1) | Manual: retry, then queries | Recovered |
| 13 | Block V8 on duplicate emails | SQLSTATE `23505`; no index or V8 history row (FR 2) | Manual: schema, data and history queries | Verified |
| 14 | Preserve both conflicting customers | Customers 6 and 7 still exist (FR 2) | Manual; automated | Verified |
| 15 | Recover V8 | Unique index exists; no duplicate groups (FR 2) | Manual retry; automated | Recovered |
| 16 | Block V9 on a malformed email | SQLSTATE `23502` (FR 3) | Manual: `flyway migrate` | Verified |
| 17 | Roll back DDL and DML together | `email_domain` absent; no V9 history row (FR 3) | Manual: schema, data and history queries | Verified |
| 18 | Recover V9 | Seven customers with domain `example.test` (FR 3) | Manual retry; automated | Recovered |
| 19 | Block a premature V6 | SQLSTATE `2BP01`; column and view intact (FR 4) | Manual: schema, data and history queries | Verified |
| 20 | Retire the dependency and recover V6 | `full_name` absent; five customers preserved (FR 4) | Manual retry; automated | Recovered |
| 21 | Pass the automated tests | 10 tests passed | `pytest` and `run-tests.ps1` | Passed |
| 22 | Pass the independent verifier | 12 assertions passed | `verify-database.ps1` | Passed |

The suite passed twice during the lab: 10 passed in 0.63 seconds with pytest, and 10 passed in 0.43 seconds through `run-tests.ps1`. These timings are local observations, not benchmarks.

The verifier printed:

```text
=== Lab 03: Database Verification ===
PostgreSQL version: 17.12

=== Main Database ===
[PASS] Main database version : 6
[PASS] Main customer count : 9
[PASS] Invalid customer names : 0
[PASS] Legacy full_name column count : 0

=== Failure / Recovery Database ===
[PASS] Failure database version : 9
[PASS] Failure database customer count : 7
[PASS] Invalid email domains : 0
[PASS] Case-insensitive duplicate groups : 0
[PASS] Unique email index count : 1

=== Contract Database ===
[PASS] Contract database version : 6
[PASS] Contract database customer count : 5
[PASS] Legacy full_name column count : 0

All Lab 03 database verification checks passed.
```

The order of the migrations and inserts in `lab03_db` can also be checked after the fact, by comparing `installed_on` in `flyway_schema_history` with `created_at` in `customers`. Customers 6 and 7 were created between V3 and V4, customer 8 between V5 and V6, and customer 9 after V6.

Complete terminal logs of the manual experiments are not stored in the repository.

## Failure Injection and Recovery

Four migrations were made to fail in isolated databases. The [failure report](./docs/failure-reports/lab-03-migration-failure-experiments.md) has the full details and the commands to reproduce them.

| | 1. Invalid SQL | 2. Duplicate emails | 3. Malformed email | 4. Premature contract |
|---|---|---|---|---|
| **Database** | `lab03_failure_db` | `lab03_failure_db` | `lab03_failure_db` | `lab03_contract_db` |
| **Migration** | V7 | V8 | V9 | V6 |
| **What was done** | An invalid statement was added after three valid ones | Two emails differing only by case were inserted | One email was changed to `invalid-email` | A view using `full_name` was created |
| **SQLSTATE** | `42601` | `23505` | `23502` | `2BP01` |
| **After the failure** | No column, check or index; still at V6 | No index; both customers intact; still at V7 | No column; email unchanged; still at V8 | Column and view intact; still at V5 |
| **Recovery** | Removed the invalid statement and retried | Corrected one email and retried V8 unchanged | Corrected the email and retried V9 unchanged | Dropped the view and retried V6 unchanged |
| **Lesson** | Earlier DDL in the same migration is undone too | Profile data with the exact rule being enforced | Backfills must account for malformed data | Dropping a column needs a dependency check |

In each case, Flyway reported `Changes successfully rolled back.` That message was not taken as proof: the schema, the data where relevant, and the history table were queried separately.

None of the failures left a failed row in `flyway_schema_history`, so `flyway repair` was not needed. No customer was deleted, no constraint was weakened and `CASCADE` was not used.

The fourth experiment has an important limit. A view is a dependency that PostgreSQL can see. A running application that queries `full_name` is not, and V6 would have succeeded while breaking it.

## Engineering Lessons

- **Atomicity prevents unintended partial schemas.** V7 failed on its fourth statement, and the first three were undone. This relies on PostgreSQL's transactional DDL. Other engines behave differently, and some PostgreSQL statements, such as `CREATE INDEX CONCURRENTLY`, cannot run in a transaction block.
- **Granular does not mean one statement per file.** V7 has three statements because a status column, its allowed values and its index form one change. V4 and V5 have separate files because an application deployment belongs between them.
- **Schema evolution includes the application.** A migration can succeed in the database and still cause an outage. Compatibility must be planned for each version, not only for the final state.
- **A backfill needs a rule and a precondition.** V3 defines what happens to single-word names and extra spaces. V9 depends on every email having a domain, and it stops when one does not.
- **Constraints are deployment decisions.** V4 excludes old writers and V6 excludes old and bridge versions. Their SQL is trivial; knowing that they can be run safely is not.
- **Profile data with the exact rule.** The V1 constraint accepted `Case.Test@example.test` and `case.test@example.test`, because they are different strings. Only a query grouped by `lower(email)` shows the conflict.
- **Verify rollback in three places.** Schema, data and Flyway history can each be wrong independently.
- **Recover forward.** Each failure was resolved by correcting its cause and retrying the pending migration. Flyway OSS does not provide Undo migrations, and none were used.
- **Look for dependencies, then look further.** PostgreSQL protects views, but not application code. `DROP ... CASCADE` would remove the view and hide the problem.
- **Tool output is not database state.** The tests and the verifier query PostgreSQL directly, over two separate paths.
- **Fixed counts suit a fixed state.** The checks expect exactly 9, 7 and 5 customers. CI should create its databases from known fixtures instead of depending on persistent ones.

### Four kinds of recovery

| Term | What it does | Used here |
|---|---|---|
| Transaction rollback | PostgreSQL discards the uncommitted work of a failed migration | Yes, in all four failures |
| Forward fix | Corrects a problem by moving on: a new migration if the faulty one was applied, or a corrected cause and a retry if it was not | Correction and retry only |
| Backup restore | Returns the database to an earlier point, and loses later changes unless they are replayed | No |
| Database recreation | Builds a new database from migrations; existing business data is not recovered | No |

A transaction rollback applies only until the migration commits. After V6 has committed, it cannot bring `full_name` back.

## Wow Factor — What Makes This Lab Valuable?

A basic tutorial renames a column in one statement and stops when the command succeeds. This lab deals with what surrounds that statement in a real system.

**1. Compatibility as part of the design.** Each schema version is mapped to the application versions that it supports. The matrix shows why the change needs five migrations after V1 and where deployments must happen between them.

**2. The gap after the backfill.** An old writer created an incomplete row after V3 had succeeded. The lab demonstrates the gap, reconciles it and only then enforces the constraint.

**3. Four different failure classes.** Syntax, uniqueness, nullability and dependency errors fail for different reasons and need different corrections: the migration file, the data or the dependent object.

**4. Rollback proven for DDL and DML.** After V9 failed, both the new column and the backfilled values were gone. This was confirmed by querying the database.

**5. Isolation of experiments.** Failures were kept away from the main migration path, so its history contains only the intended sequence.

| This lab proves | This lab does not prove |
|---|---|
| The V1–V6 sequence works with simulated old, bridge and new writes | A rolling deployment of real application versions succeeds |
| Four failed migrations left no partial changes in PostgreSQL | Every operation or database engine rolls back cleanly |
| Each failure can be corrected and retried without losing customers | Lost data can be recovered after a committed migration |
| PostgreSQL blocks V6 while a view depends on `full_name` | All application instances have stopped using `full_name` |
| The final states match 10 tests and 12 assertions | The failure experiments are repeated automatically |

**Value to a database or platform team:** the lab provides a small, reproducible reference for planning a breaking schema change as a series of safe steps, with the preconditions and limits of each step stated.

## Commands and Reproduction

Run these PowerShell commands from the repository root. They are reproduction commands, not a transcript of the original session. You need Docker with Compose and Python 3.12. Port 5432 must be free: Labs 01 and 02 publish the same port, so stop their containers first.

> **Already have the completed databases?** Steps 3–5 and 8 build them from nothing. Do not repeat Path A or Path B on a completed `lab03_db`, and do not reset it. Go to [step 9](#9-run-the-automated-tests) to check the existing state.

Set these once per terminal:

```powershell
$LabPath = ".\labs\lab-03-atomic-granular-changesets"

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

The functions only shorten the commands. `Invoke-LabFlyway` overrides the database URL for that one invocation; the Compose configuration is not changed.

### 1. Configure and start PostgreSQL

```powershell
if (-not (Test-Path "$LabPath\.env")) {
    Copy-Item "$LabPath\.env.example" "$LabPath\.env"
}
```

Set a local password in `.env` before the first start:

```dotenv
POSTGRES_DB=lab03_db
POSTGRES_USER=lab03_user
DB_PASSWORD=change_me_to_a_local_password
POSTGRES_PORT=5432
```

`.env` is ignored by Git. Do not commit it or share its contents. Keep the user name `lab03_user`, because the verifier and the commands below use it directly.

```powershell
docker compose `
    --env-file "$LabPath\.env" `
    -f "$LabPath\docker-compose.yml" `
    up -d db

docker ps --filter "name=db-cicd-lab03-postgres"

docker exec db-cicd-lab03-postgres `
    pg_isready -U lab03_user -d lab03_db
```

On the first start, wait until the container is reported as `healthy`. `pg_isready` can return `no response` for a few seconds before that.

### 2. Create the Python environment

Skip this step if `.venv` already exists.

```powershell
python -m venv "$LabPath\.venv"

& "$LabPath\.venv\Scripts\Activate.ps1"

python -m pip install -r "$LabPath\requirements.txt"
```

### 3. Choose how to build the main database

> **Important:** Always pass a target of 6 or lower for `lab03_db`. The migration directory now also contains V7–V9, so `migrate` without a target would apply them to the main database, and the tests and verifier would then fail.

There are two ways to build `lab03_db`. They are **alternatives**: choose one, and do not run one after the other on the same database.

| | Path A — Direct migration | Path B — Full compatibility experiment |
|---|---|---|
| **Use it to** | Check the final schema quickly | Repeat Exercises 1–6 |
| **Starting point** | Fresh `lab03_db` | Fresh `lab03_db` |
| **Migrations** | V1–V6 in one run | V1–V6 in stages, with application writes between them |
| **Expected result** | V6, five customers | V6, nine customers |
| **Tests and verifier** | Fail, because they expect nine customers | Pass for `lab03_db` |

A database is fresh if it has no tables. This is the case after the first start in step 1. To check:

```powershell
docker exec db-cicd-lab03-postgres `
    psql -X -U lab03_user -d lab03_db -c "\dt"
```

Expected: `Did not find any relations.` If tables are listed, neither path can start from this database. See [step 6](#6-reset-only-lab03_db).

### 4. Path A — Direct migration

```powershell
docker compose `
    --env-file "$LabPath\.env" `
    -f "$LabPath\docker-compose.yml" `
    run --rm flyway migrate "-target=6"
```

Expected: V6 and five customers. Stop here. Path B cannot continue from this state, because `full_name` has already been dropped.

### 5. Path B — Full compatibility experiment

Path B **must** start with a fresh `lab03_db`. If you have already followed Path A, [reset the database](#6-reset-only-lab03_db) first. Run the blocks below once, in order. The names and emails are those stored in the lab database; the statements are reconstructed from the recorded experiments.

Expand and backfill, then write as the old and the bridge application:

```powershell
Invoke-LabFlyway lab03_db migrate "-target=3"

Invoke-LabSql lab03_db "INSERT INTO customers (full_name, email) VALUES ('Sara Ahmed', 'sara.ahmed@example.test');"

Invoke-LabSql lab03_db "INSERT INTO customers (full_name, first_name, last_name, email) VALUES ('Usman Tariq', 'Usman', 'Tariq', 'usman.tariq@example.test');"

Invoke-LabSql lab03_db "SELECT customer_id, full_name, first_name, last_name FROM customers ORDER BY customer_id;"
```

Expected: Sara's new columns are `NULL`, and Usman's are populated.

Reconcile with the V3 rule and confirm that no gaps remain:

```powershell
Invoke-LabSql lab03_db @'
WITH normalized AS (
    SELECT customer_id,
           regexp_replace(btrim(full_name), '[[:space:]]+', ' ', 'g') AS name
    FROM customers
    WHERE first_name IS NULL OR last_name IS NULL
)
UPDATE customers AS c
SET first_name = split_part(n.name, ' ', 1),
    last_name = CASE
        WHEN position(' ' IN n.name) > 0
        THEN substring(n.name FROM position(' ' IN n.name) + 1)
        ELSE ''
    END
FROM normalized AS n
WHERE c.customer_id = n.customer_id;
'@

Invoke-LabSql lab03_db "SELECT COUNT(*) FROM customers WHERE first_name IS NULL OR last_name IS NULL;"
```

Expected: one row updated, then a count of 0.

Enforce, transition and write as the new application:

```powershell
Invoke-LabFlyway lab03_db migrate "-target=4"
Invoke-LabFlyway lab03_db migrate "-target=5"

Invoke-LabSql lab03_db "INSERT INTO customers (first_name, last_name, email) VALUES ('Hassan', 'Khan', 'hassan.khan@example.test');"
```

Contract, and write once more:

```powershell
Invoke-LabFlyway lab03_db migrate "-target=6"

Invoke-LabSql lab03_db "INSERT INTO customers (first_name, last_name, email) VALUES ('Ayesha', 'Malik', 'ayesha.malik@example.test');"

Invoke-LabSql lab03_db "SELECT COUNT(*) FROM customers;"
```

Expected: V6 and nine customers.

### 6. Reset only `lab03_db`

Use this only to start again with a fresh `lab03_db`, for example to follow Path B after Path A.

> **Warning — destructive:** This permanently deletes the `lab03_db` database: every customer, the schema and its Flyway history. If it holds the completed lab results, the recorded compatibility evidence is lost with it. There is no undo.

First check what would be deleted:

```powershell
Invoke-LabSql lab03_db "SELECT customer_id, email, created_at FROM customers ORDER BY customer_id;"
```

Five customers are the result of Path A. **Nine customers are the completed lab state; do not continue unless you intend to discard it.**

The next command asks you to type the database name before it deletes anything:

```powershell
if ((Read-Host "Type lab03_db to permanently delete that database") -ceq "lab03_db") {
    docker exec db-cicd-lab03-postgres dropdb -U lab03_user lab03_db
    if ($LASTEXITCODE -eq 0) {
        docker exec db-cicd-lab03-postgres createdb -U lab03_user lab03_db
    }
} else {
    Write-Host "Nothing was deleted."
}
```

The container, the `lab03_pgdata` volume, `lab03_failure_db` and `lab03_contract_db` are not touched. If another session is connected to `lab03_db`, `dropdb` fails and deletes nothing; close that session and try again.

Flyway stores its history inside each database, so the new `lab03_db` has none. The next `migrate` starts again at V1. Confirm that the database is fresh with the check in [step 3](#3-choose-how-to-build-the-main-database), then follow Path B.

### 7. Target another database or version

Without the helper function, the full form of a targeted command is shown below. The database must already exist; [step 8](#8-reproduce-the-failure-experiments) covers creating it.

```powershell
docker compose `
    --env-file "$LabPath\.env" `
    -f "$LabPath\docker-compose.yml" `
    run --rm `
    -e FLYWAY_URL=jdbc:postgresql://db:5432/lab03_contract_db `
    flyway migrate "-target=5"
```

`migrate` validates the applied migrations before it runs. A separate `flyway validate` reports pending migrations as an error by default, so on `lab03_db` and `lab03_contract_db` it is expected to complain about V7–V9.

### 8. Reproduce the failure experiments

Follow the [failure report](./docs/failure-reports/lab-03-migration-failure-experiments.md#reproduction-setup). By default, its commands use separate replay databases, so the recorded ones are not changed. On a new environment, set its database names to `lab03_failure_db` and `lab03_contract_db`, which the tests and the verifier require.

### 9. Run the automated tests

```powershell
& "$LabPath\scripts\run-tests.ps1"
```

Expected: 10 tests pass. All three databases must be in their final state, so `lab03_db` must have been built with Path B.

### 10. Verify the database state

```powershell
& "$LabPath\scripts\verify-database.ps1"
```

Expected: 12 `[PASS]` lines, then `All Lab 03 database verification checks passed.`

### 11. Inspect the Flyway history

```powershell
foreach ($Database in "lab03_db", "lab03_failure_db", "lab03_contract_db") {
    docker exec db-cicd-lab03-postgres `
        psql -X -U lab03_user -d $Database `
        -c "SELECT installed_rank, version, description, installed_on, success FROM flyway_schema_history ORDER BY installed_rank;"
}
```

> **Warning:** `docker compose down -v` also deletes the `lab03_pgdata` volume, including all three databases and the results of the manual experiments. It is not needed for any step above. To start again with only `lab03_db`, use [step 6](#6-reset-only-lab03_db).

## Scope and Limitations

**Verification**

- The failure experiments were run by hand. pytest does not automate any of them.
- The tests and the verifier check known persistent databases with fixed expected counts. They do not provision new databases, so they are not a portable CI harness.
- The V7 column, check constraint and index were verified by hand. Neither the tests nor the verifier checks them directly.

**Application compatibility**

- Application versions were simulated with SQL. There was no blue/green or rolling deployment, and no versions ran concurrently.
- The view in experiment 4 stands in for a dependent consumer. It is not an application instance.
- No runtime telemetry was collected. In production, retiring old and bridge versions needs evidence from the deployment inventory, telemetry, access patterns and compatibility tests.

**Data rules**

- The name rule is illustrative and not correct for people's names in general.
- V9 takes the text after the first `@`. It rejects an email with no domain, but it does not validate email addresses.

**Operations**

- Large backfills, lock duration and concurrent traffic were not tested. `SET NOT NULL` and a plain `CREATE INDEX` can block writes on a large table.
- Backup, restore and point-in-time recovery were not tested. The named volume is not a backup.
- Transactional behaviour depends on the operation and the database engine.
- Flyway OSS does not provide Undo migrations.
- GitHub Actions automation and image digest pinning belong to Lab 04.

## Lab Completion Summary

- [x] Created the original customer schema with `full_name`
- [x] Expanded the schema with nullable replacement columns
- [x] Backfilled names by an explicit, deterministic rule
- [x] Simulated old, bridge and new application writes
- [x] Reconciled a row written after the backfill
- [x] Enforced `NOT NULL` on the new columns
- [x] Allowed writes without `full_name`, then removed the column
- [x] Confirmed writes after the contract phase
- [x] Rolled back and recovered V7 after invalid SQL
- [x] Rolled back and recovered V8 after a case-insensitive duplicate
- [x] Rolled back and recovered V9 after a malformed email
- [x] Blocked and recovered a premature V6 contract migration
- [x] Preserved every customer record during recovery
- [x] Passed 10 automated tests over read-only connections
- [x] Passed 12 assertions in the independent database verifier
- [x] Documented the failure experiments in one report

The most important outcome is not that nine migrations were applied. It is that each step has a stated precondition, a known compatibility boundary and a verified result, including when it fails.

**Next: Lab 04.** The experiments and checks in this lab depend on databases prepared by hand. Lab 04 introduces GitHub Actions automation and pinned container images.
