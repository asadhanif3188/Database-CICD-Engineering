# Lab 04 — Database CI with GitHub Actions

This lab turns the migration checks from the earlier labs into a CI pipeline. Every run builds a new PostgreSQL database, applies nine Flyway migrations, validates them and tests the result. The same sequence can be run locally with one PowerShell command. Two failures were then injected in a separate environment to see what the checks detect.

**Status:** complete. The pipeline passed locally and in GitHub Actions, in run [51313065286](https://github.com/asadhanif3188/Database-CICD-Engineering/actions/runs/51313065286) for [pull request #1](https://github.com/asadhanif3188/Database-CICD-Engineering/pull/1). The failure experiments were run locally.

The failure experiments are recorded in one report:

- [Migration failure experiments](./docs/failure-reports/lab-04-migration-failure-experiments.md): invalid SQL with transactional rollback, and a checksum mismatch

**Curriculum:** Database CI/CD Engineering, lab 04 of 15. **Previous:** [Lab 03 — Atomic & Granular Changesets](../lab-03-atomic-granular-changesets/README.md).

**Contents:** [Overview](#lab-overview) · [Objectives](#learning-objectives) · [Architecture](#lab-architecture) · [Exercises](#implementation-and-exercises) · [Migrations](#migration-inventory) · [Test architecture](#test-architecture) · [Evidence](#evidence-of-achievement) · [CI workflow](#github-actions-ci-workflow) · [Failure injection](#failure-injection-and-recovery) · [Lessons](#engineering-lessons) · [Wow factor](#wow-factor--what-makes-this-lab-valuable) · [Reproduction](#commands-and-reproduction) · [Limitations](#scope-and-limitations) · [Summary](#lab-completion-summary)

## Lab Overview

**Database CI** means that every proposed migration is run and tested automatically against a real database before it is merged.

The central engineering question is:

> Can the complete migration history build a correct database from nothing, on any machine, without someone preparing that database by hand?

The checks in Lab 03 depended on three databases that had been prepared manually. That is suitable for studying a migration, but not for CI, where a result must not depend on what happened to a database earlier. Lab 04 creates the database for each run and discards it afterwards.

The lab reuses the nine [Lab 03 migrations](../lab-03-atomic-granular-changesets/migrations/) instead of inventing simpler ones. They contain schema changes, backfills, constraints and a column removal, so the pipeline has realistic work to do. Everything else is independent of Lab 03: the Compose files, Python environment, tests, scripts and failure fixtures.

| Technology | Role in this lab | Version |
|---|---|---|
| PostgreSQL | Temporary database for each run | Pinned by digest; 17.12 observed locally and in CI |
| Flyway | Applies and validates the migrations | Pinned by digest; OSS 11.20.3 observed locally and in CI |
| Docker Compose | Runs PostgreSQL and the Flyway commands | Docker 29.8.1; Compose 5.5.1 observed locally |
| Python | Test runtime | 3.12.6 observed locally; 3.12.16 in CI |
| pytest | Runs the database tests | `>=8.3,<10.0`; 9.2.0 observed locally and in CI |
| Psycopg 3 | PostgreSQL driver used by the tests | `>=3.2,<4.0`; 3.3.10 observed locally and in CI |
| GitHub Actions | Runs the pipeline for pull requests and pushes | `ubuntu-latest` |

The digests select the same PostgreSQL and Flyway releases everywhere. The Python, pytest and Psycopg versions are resolved when the workflow runs, so later runs may use newer ones.

## Learning Objectives

After completing this lab, you should be able to:

1. **Provision a database for each run:** start from an empty PostgreSQL instance instead of a prepared one.
2. **Pin container images:** use immutable digests so that every run uses the same database and migration tool.
3. **Automate migrations:** apply the complete migration history without manual steps.
4. **Interpret validation correctly:** state what `flyway validate` proves and what it does not.
5. **Test database state independently:** query PostgreSQL directly instead of relying on tool output.
6. **Test constraints:** confirm that the database rejects invalid data, without leaving test rows behind.
7. **Run the pipeline locally:** use the same Compose file and tests on a workstation and in CI.
8. **Design a CI workflow:** choose triggers, path filters, permissions, concurrency and cleanup.
9. **Inject failures safely:** break copies of the migrations, never the canonical files.
10. **Recover correctly:** choose the response according to whether a migration has already been applied.

## Lab Architecture

```mermaid
flowchart TB
    DEV["Developer"] --> PR["Pull request or push to main"]
    PR --> GHA["GitHub Actions workflow<br/>database-ci.yml"]

    subgraph RUNNER["GitHub-hosted runner: ubuntu-latest"]
        GHA --> S1["1. Start PostgreSQL"]
        S1 --> S2["2. flyway migrate"]
        S2 --> S3["3. flyway validate"]
        S3 --> S4["4. pytest with Psycopg"]
        S4 --> RESULT{"Job result"}
        RESULT -->|"pass or fail"| CLEAN["5. Clean up: always runs"]

        subgraph DC["Docker Compose: docker-compose.ci.yml"]
            DB[("PostgreSQL<br/>lab04_ci_db on tmpfs")]
            FW["Flyway<br/>one-off container"]
        end
    end

    MIG["Lab 03 migrations<br/>V1–V9"] -->|"mounted read-only"| FW
    S1 -.-> DB
    S2 -.-> FW
    S3 -.-> FW
    FW -->|"applies and validates"| DB
    S4 -->|"port 5432"| DB
```

A failure in any numbered step skips the remaining steps except the cleanup. Flyway runs in its own container. pytest runs directly on the runner and connects through the published port, so the tests do not depend on Flyway.

| Component | Description |
|---|---|
| [`database-ci.yml`](../../.github/workflows/database-ci.yml) | GitHub Actions workflow |
| [`docker-compose.ci.yml`](./docker-compose.ci.yml) | Main CI environment, used locally and by the workflow |
| [`docker-compose.failure.yml`](./docker-compose.failure.yml) | Separate environment for the failure experiments |
| [`run-ci-tests.ps1`](./scripts/run-ci-tests.ps1) | Runs the CI sequence locally |
| [`prepare-failure-fixtures.ps1`](./scripts/prepare-failure-fixtures.ps1) | Copies the Lab 03 migrations for the failure experiments |

### The two environments

| | Main CI environment | Failure environment |
|---|---|---|
| **Compose project** | `lab-04-database-ci`, taken from the directory name | `lab-04-database-ci-failure`, set in the file |
| **Database** | `lab04_ci_db` by default | `lab04_failure_db` |
| **User** | `lab04_user` by default | `lab04_user` |
| **Host port** | `127.0.0.1:5432` by default | `127.0.0.1:5433` |
| **Migrations** | Lab 03 directory, read-only | `fixtures/failure-migrations/`, read-only |
| **Can be overridden** | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PORT` | No |

The different project names keep the containers and networks apart, and the different ports let both databases run at the same time. Both ports are published only on the local machine.

Both environments share these properties:

- **Password:** `DB_PASSWORD` is required. Compose stops with an error if it is not set.
- **Health check:** `pg_isready` runs every 5 seconds with up to 10 retries. Flyway starts only when the database is healthy.
- **Storage:** the data directory is a `tmpfs` mount, so it exists only in memory. All data is lost when the database container stops. This is intended for CI; it is not persistent storage.

### Repository structure

```text
.github/
└── workflows/
    └── database-ci.yml

labs/lab-04-database-ci/
├── docs/
│   └── failure-reports/
│       └── lab-04-migration-failure-experiments.md
├── fixtures/
│   └── failure-migrations/        # copies of the Lab 03 migrations V1–V9
├── scripts/
│   ├── prepare-failure-fixtures.ps1
│   └── run-ci-tests.ps1
├── tests/
│   ├── conftest.py
│   └── test_migrations.py
├── .gitignore
├── docker-compose.ci.yml
├── docker-compose.failure.yml
├── README.md
└── requirements.txt
```

The local `.venv` directory is left out of this listing.

## Implementation and Exercises

### Exercise 1 — Pin the container images

Labs 01–03 used tags such as `postgres:17-alpine`. A tag can be moved to a new image at any time, so two runs of the same commit could use different software. Both Compose files in this lab use digests instead:

```text
postgres@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325
flyway/flyway@sha256:782c5c207ffb5ac6336139fda4f4295bd9991ef63ad36919406d4268740069bb
```

A digest identifies the image content. If a run fails today and passed yesterday, a changed database or Flyway image is not the reason. The cost is that updates, including security fixes, no longer arrive automatically. Someone has to change the digest, and the pipeline then tests that change like any other.

### Exercise 2 — Provision a new database for each run

`docker compose up -d --wait db` starts PostgreSQL and returns only when its health check passes, so no fixed waiting time is needed. Because the data directory is in memory, each new container starts empty. A test cannot pass because of a table or row left by an earlier run.

### Exercise 3 — Apply the migrations

Flyway applies V1–V9 to the empty database, in order. This tests the complete history, not only the latest file. If V9 no longer works after V1–V8, or an earlier file was broken, the run fails.

The directory is mounted read-only, so the pipeline cannot change the canonical files.

### Exercise 4 — Validate migration integrity

`flyway validate` compares the local files with the versions, descriptions and checksums recorded in `flyway_schema_history`.

| Command | What it does | What it does not show |
|---|---|---|
| `migrate` | Applies pending migrations | Whether the result is what the design requires |
| `validate` | Checks that local and applied migrations match | Whether the migrations would succeed on other data |
| `info` | Lists the migrations and their status; not part of the pipeline | Whether the schema is correct |

In this pipeline, `validate` runs moments after `migrate` applied the same files. It confirms that the history is complete and consistent, but it cannot detect that a migration already deployed elsewhere has been edited. That needs a database that keeps its history. [Experiment B](#failure-injection-and-recovery) shows the check working on an edited file.

### Exercise 5 — Test the database

Eight pytest tests query PostgreSQL through Psycopg. They check the migration history, the final schema, the data and three constraints. See [Test Architecture](#test-architecture).

### Exercise 6 — Run the pipeline locally

[`run-ci-tests.ps1`](./scripts/run-ci-tests.ps1) runs the CI sequence on a workstation, so problems can be found before pushing:

| Step | Action |
|---|---|
| Precondition | Stops if `DB_PASSWORD` is not set |
| 1 | Removes an existing CI environment |
| 2 | Starts PostgreSQL and waits until it is healthy |
| 3 | Runs `flyway migrate` |
| 4 | Runs `flyway validate` |
| 5 | Runs pytest with the active Python environment |
| Cleanup | Removes the environment, also after a failure |

After each step the script checks the exit code of the program, because Windows PowerShell does not stop when an external program fails. The first failure ends the sequence, and the script prints `LAB 04 CI RESULT: FAILED` and reports an error. A successful run prints `LAB 04 CI RESULT: PASSED`.

With `-KeepEnvironment`, the script leaves the database running for inspection. The next run removes it.

The script does not create the virtual environment, install packages, check that Docker is available or run the failure experiments.

### Exercise 7 — Automate with GitHub Actions

The [workflow](../../.github/workflows/database-ci.yml) runs the same Compose file, Flyway commands and tests on a GitHub-hosted runner. It is described in [GitHub Actions CI Workflow](#github-actions-ci-workflow).

### Exercise 8 — Inject failures

Two faults were added to copies of the migrations in the failure environment. They are summarized in [Failure Injection and Recovery](#failure-injection-and-recovery).

## Migration Inventory

All migrations belong to Lab 03 and are not changed by this lab. The [Lab 03 README](../lab-03-atomic-granular-changesets/README.md#migration-inventory) explains their design.

| Version | Migration | Key change | Checked by the Lab 04 tests |
|---|---|---|---|
| V1 | [`create_customers_table`](../lab-03-atomic-granular-changesets/migrations/V1__create_customers_table.sql) | Table `customers` and five sample rows | Columns; the five customers |
| V2 | [`add_customer_name_columns`](../lab-03-atomic-granular-changesets/migrations/V2__add_customer_name_columns.sql) | Nullable `first_name` and `last_name` | Columns |
| V3 | [`backfill_customer_names`](../lab-03-atomic-granular-changesets/migrations/V3__backfill_customer_names.sql) | New columns filled from `full_name` | Names of all five customers |
| V4 | [`enforce_customer_name_requirements`](../lab-03-atomic-granular-changesets/migrations/V4__enforce_customer_name_requirements.sql) | Both name columns become `NOT NULL` | Nullability; rejected `NULL` first name |
| V5 | [`allow_new_name_only_writes`](../lab-03-atomic-granular-changesets/migrations/V5__allow_new_name_only_writes.sql) | `full_name` becomes nullable | History only; V6 removes the column |
| V6 | [`drop_legacy_full_name_column`](../lab-03-atomic-granular-changesets/migrations/V6__drop_legacy_full_name_column.sql) | `full_name` is dropped | Column is absent |
| V7 | [`add_customer_account_status`](../lab-03-atomic-granular-changesets/migrations/V7__add_customer_account_status.sql) | `account_status`, a check constraint and an index | Column; rejected invalid status |
| V8 | [`enforce_case_insensitive_email_uniqueness`](../lab-03-atomic-granular-changesets/migrations/V8__enforce_case_insensitive_email_uniqueness.sql) | Unique index on `lower(email)` | Rejected duplicate email |
| V9 | [`backfill_customer_email_domains`](../lab-03-atomic-granular-changesets/migrations/V9__backfill_customer_email_domains.sql) | `email_domain`, backfilled and then `NOT NULL` | Column; domains match emails |

In Lab 03, the main database stopped at V6 and other databases tested V7–V9. Here, one database receives all nine migrations in a single run.

## Test Architecture

[`tests/conftest.py`](./tests/conftest.py) provides the `db_connection` fixture. Each test gets its own Psycopg connection, which is closed afterwards. The connection is configured by `DB_HOST`, `DB_PORT`, `POSTGRES_DB`, `POSTGRES_USER` and `DB_PASSWORD`. Only the password has no default.

[`tests/test_migrations.py`](./tests/test_migrations.py) contains eight tests:

| # | Test | What it verifies |
|---:|---|---|
| 1 | `test_all_nine_migrations_applied_successfully` | The history has exactly nine SQL migrations, V1–V9 in order, all successful |
| 2 | `test_final_customer_schema_matches_contract` | `customers` has exactly the seven expected columns, in order, all `NOT NULL` |
| 3 | `test_legacy_full_name_column_was_removed` | `full_name` does not exist |
| 4 | `test_original_customer_records_survived_migrations` | The five original customers exist with the expected IDs and split names |
| 5 | `test_customer_email_domains_are_consistent` | Every `email_domain` matches its email, and none is empty |
| 6 | `test_account_status_constraint_rejects_invalid_values` | The status `unknown` is rejected with `CheckViolation` |
| 7 | `test_case_insensitive_email_uniqueness_is_enforced` | `ASAD.HANIF@EXAMPLE.TEST` is rejected with `UniqueViolation` |
| 8 | `test_customer_first_name_cannot_be_null` | A `NULL` first name is rejected with `NotNullViolation` |

**Positive tests (1–5)** read the actual state of the database. Flyway reporting success shows that the SQL ran. These tests show that it produced the intended result.

**Negative tests (6–8)** attempt an invalid insert and pass only if PostgreSQL rejects it with the expected error class. Each insert runs in a transaction with a nested savepoint. The error rolls back both, so no test row remains.

Two details make the negative tests precise:

- They do not supply `customer_id`. The column is `GENERATED ALWAYS AS IDENTITY`, so an explicit value would be rejected for that reason, before the intended constraint was tested.
- Test 7 uses an email that differs from an existing one only by case. The case-sensitive constraint from V1 would accept it, so only the V8 index can cause the rejection.

Test 1 expects exactly nine migrations. Adding V10 will make it fail until the test is updated, which makes a change to the migration set a deliberate decision.

## Evidence of Achievement

The table separates four kinds of evidence:

- **Observed:** a result seen when the pipeline was run locally.
- **CI log:** a result confirmed in the log of the GitHub Actions run.
- **Report:** a result recorded in the [failure report](./docs/failure-reports/lab-04-migration-failure-experiments.md).
- **Code:** behaviour concluded from reading the implementation, not from a recorded result.

| # | Engineering capability | Evidence | Source | Result |
|---|---|---|---|---|
| 1 | Apply nine migrations to an empty database | V1–V9 applied; confirmed by test 1 | Observed | Verified |
| 2 | Validate migration integrity | Nine migrations validated | Observed | Verified |
| 3 | Pass the automated tests | `8 passed in 17.11s` | Observed | Passed |
| 4 | Run the pipeline with one command | Local runner completed successfully | Observed | Passed |
| 5 | Detect invalid SQL | SQLSTATE `42601` on V9 | Report, experiment A | Verified |
| 6 | Roll back a failed migration | No V9 record or `email_domain` column; five customers | Report, experiment A: direct database check | Verified |
| 7 | Retry on the same database | V9 applied; five domains filled | Report, experiment A: direct database check | Recovered |
| 8 | Detect an edited migration | Checksum mismatch for version 8 | Report, experiment B | Verified |
| 9 | Restore a migration exactly | SHA-256 hash matches the original | Report, experiment B | Recovered |
| 10 | Keep the fixtures faithful | All nine match Lab 03 by SHA-256 | Report | Verified |
| 11 | Remove the failure environment | Container and network removed | Report | Verified |
| 12 | Clean up after a failed run | `finally` in the runner; `if: always()` in the workflow | Code; failed local run in the follow-up check | Verified locally; not tested in CI |
| 13 | Run in GitHub Actions | Run [51313065286](https://github.com/asadhanif3188/Database-CICD-Engineering/actions/runs/51313065286): nine migrations applied and validated, 8 tests passed, environment removed | CI log | Passed |

The exit codes of the original failure experiments and their exact date were not recorded. The failure report lists all evidence gaps.

### Follow-up verification

The local sequence was repeated on 2026-12-23, after the lab was documented:

- **Complete pipeline:** the runner applied and validated nine migrations, passed all eight tests and removed the environment. Its exit code was 0.
- **Failed run:** in a temporary copy, a syntax error in `conftest.py` stopped pytest from starting. The runner reported `FAILED` with exit code 1 and still removed the environment.
- **Connection time:** in the same copy, with the error corrected, the tests took 17.09 seconds through `localhost` and 0.44 seconds through `127.0.0.1`.

The difference in time is therefore connection overhead on this Windows machine, not slow tests. These timings are local observations, not benchmarks.

## GitHub Actions CI Workflow

> **Remote status: passed.** The first run was triggered by [pull request #1](https://github.com/asadhanif3188/Database-CICD-Engineering/pull/1). Only the pull request trigger has been used so far.

| Item | Result |
|---|---|
| Run ID | [51313065286](https://github.com/asadhanif3188/Database-CICD-Engineering/actions/runs/51313065286) |
| Date | 2026-12-23 |
| Trigger | `pull_request`, from `feat/lab-04-database-ci` to `main` |
| Commit | `5fecaa2` |
| Job | `PostgreSQL Migration Tests`: success |
| Migrations | Nine applied, nine validated |
| Tests | 8 passed |
| Cleanup | Database container and network removed |

The rest of this section describes how [`database-ci.yml`](../../.github/workflows/database-ci.yml) is configured.

### When it runs

| Trigger | Condition |
|---|---|
| Pull request | Targets `main` and changes a relevant path |
| Push | To `main`, with a change to a relevant path |
| Manual | `workflow_dispatch`; no path filter |

The relevant paths are the Lab 03 migrations, the Lab 04 directory and the workflow file. The Lab 03 path matters most: a change to a migration must trigger the pipeline that tests it, although the file belongs to another lab.

### Job configuration

| Setting | Value | Reason |
|---|---|---|
| Permissions | `contents: read` | The job only needs to read the code |
| Concurrency | One run per workflow and Git ref; a new run cancels the previous one | An outdated commit does not need a result |
| Timeout | 15 minutes | A blocked job ends by itself |
| Database password | Built from the run ID and attempt number | No stored secret is needed for a temporary database |
| Database address | `127.0.0.1:5432` | The published port of the PostgreSQL container |

The password is predictable and must not be used as a pattern for real databases. It is acceptable here because the database holds only sample data, is published only on the runner's loopback address and disappears after the job.

The cancellation rule also applies to `main`. If two pushes follow each other quickly, the first commit may not get a completed result.

### Steps

1. Check out the repository.
2. Set up Python 3.12, with a pip cache based on `requirements.txt`.
3. Install the Python dependencies.
4. Start PostgreSQL and wait for its health check.
5. Run `flyway migrate`.
6. Run `flyway validate`.
7. Run pytest.
8. Remove the environment. This step uses `if: always()`, so it also runs after a failure or a cancellation.

### What it does not enforce

A failed workflow is only information unless the repository requires it to pass. Branch protection and required status checks are not part of this lab.

Path filters also need care if this check becomes required later. When a filter skips the whole workflow, its required check stays pending and blocks the pull request.

## Failure Injection and Recovery

Passing tests show that a correct change is accepted. These experiments show that a faulty one is detected. The [failure report](./docs/failure-reports/lab-04-migration-failure-experiments.md) has the full details and evidence.

```mermaid
flowchart LR
    SRC["Lab 03 migrations"] -->|"copy and compare hashes"| FIX["Failure fixtures"]
    FIX --> A["A: invalid SQL in V9"]
    A --> A1["migrate fails<br/>rolled back to V8"]
    A1 --> A2["Restore V9<br/>and retry"]
    A2 --> A3["V1–V9 applied"]
    A3 --> B["B: comment added<br/>to applied V8"]
    B --> B1["validate fails<br/>checksum mismatch"]
    B1 --> B2["Restore V8<br/>and compare hash"]
    B2 --> B3["validate succeeds"]
```

| | Experiment A — Invalid SQL | Experiment B — Checksum mismatch |
|---|---|---|
| **Migration** | V9, not yet applied | V8, already applied |
| **What was done** | An invalid statement was added after three valid ones | A comment was added; the SQL was unchanged |
| **Detected by** | `flyway migrate` | `flyway validate` |
| **Error** | SQLSTATE `42601` | Checksum mismatch for version 8 |
| **After the failure** | No V9 record, no `email_domain` column, five customers intact | Flyway rejected the local file |
| **Recovery** | Restored V9 and retried on the same database | Restored V8, compared its hash and validated again |
| **Lesson** | A migration that was rolled back can be corrected and retried | An applied migration must not be edited |

The rollback in Experiment A was confirmed by querying PostgreSQL, not only by Flyway's message.

**Why `flyway repair` was not used.** In Experiment A, there was no failed history entry to repair. In Experiment B, it would have replaced the stored checksum with that of the edited file. The error would have disappeared, but the history would then vouch for a file that was never run. Restoring the original removes the cause.

The faults were added only to the fixtures. [`prepare-failure-fixtures.ps1`](./scripts/prepare-failure-fixtures.ps1) creates them:

1. It deletes the `.sql` files in the fixture directory.
2. It copies all Lab 03 migrations there.
3. It compares the number of files and the SHA-256 hash of each one, and stops with an error if anything differs.

## Engineering Lessons

- **CI needs databases it can throw away.** A result is only repeatable if every run starts from the same state. Persistent databases gather changes that nobody remembers.
- **Test the whole history.** Applying V1–V9 to an empty database shows that a new environment can still be built from the repository.
- **Pin what you depend on.** Digests remove one source of unexplained failures, and make each upgrade a reviewed change.
- **A successful migration is not a correct migration.** Flyway checks that the SQL ran. The tests check what it produced.
- **Know what validation compares.** `validate` compares files with a history. On a new database that history was created from the same files, so it says little about other environments.
- **Test what must be rejected.** A constraint that is missing or misspelled causes no error until invalid data arrives. The negative tests find it earlier.
- **A negative test must fail for the right reason.** An insert can be rejected by a rule other than the one being tested, so the test data must be valid in every other respect.
- **Check exit codes in scripts.** A runner that ignores them can report success after a failed migration.
- **Clean up in every case.** The failed runs are the ones most likely to leave containers behind.
- **The state of a migration decides the recovery.** If it was never applied, correct it and retry. If it was applied, restore the file and make further changes in a new migration. Flyway OSS does not provide Undo migrations.

## Wow Factor — What Makes This Lab Valuable?

A basic CI example starts a database, runs a migration and reports success when the command ends. This lab also asks whether that success means anything.

**1. A realistic workload.** The pipeline runs an expand-and-contract sequence with backfills and constraints, designed in an earlier lab for other reasons.

**2. Two independent views.** Flyway reports what it did, and pytest checks PostgreSQL directly. An error in one does not hide in the other.

**3. The same path locally and in CI.** Both use one Compose file, the same digests and the same tests, so a failure in CI can be investigated on a workstation.

**4. Evidence that the checks can fail.** Two faults were injected, detected and recovered, without touching the canonical files.

**5. Stated limits.** The documentation says what was observed, what was read from the code and what was not tested.

| This lab proves | This lab does not prove |
|---|---|
| Nine migrations build the expected database from nothing | The migrations are safe on large or different data |
| Eight tests confirm the final state, locally and in GitHub Actions | A faulty migration has been stopped in an actual GitHub Actions run |
| A failed V9 left no partial changes in PostgreSQL | Every operation or database engine rolls back cleanly |
| Flyway detects an edited migration when it has the original history | This pipeline would detect an edit to a migration deployed elsewhere |

The workflow is configured to fail when a migration is faulty; failure injection and recovery were verified locally.

**Value to a database or platform team:** the lab is a small, readable starting point for a migration pipeline, with its remaining gaps stated.

## Commands and Reproduction

Run these PowerShell commands from the repository root, in one terminal. They are reproduction commands, not a transcript of the original session.

You need Docker with Compose, Python 3.12, and free local ports 5432 and 5433. Labs 01–03 also publish port 5432 by default, so stop their containers first.

> **All databases in this lab are temporary.** The runner and every `docker compose ... down` command delete a Lab 04 database. No other lab is affected.

### 1. Create the Python environment

Skip the first command if `.venv` already exists.

```powershell
py -3.12 -m venv .\labs\lab-04-database-ci\.venv

.\labs\lab-04-database-ci\.venv\Scripts\Activate.ps1

python -m pip install -r .\labs\lab-04-database-ci\requirements.txt
```

Keep the environment active, because the runner uses the active `python`.

### 2. Set the environment variables

```powershell
$env:DB_PASSWORD = "<choose-a-local-password>"
$env:DB_HOST = "127.0.0.1"

$CiCompose      = ".\labs\lab-04-database-ci\docker-compose.ci.yml"
$FailureCompose = ".\labs\lab-04-database-ci\docker-compose.failure.yml"
```

The password is an example for a temporary local database. Do not use a real one. `DB_HOST` is optional; it avoids the slow `localhost` connections described [above](#follow-up-verification).

If port 5432 is in use, set **both** `POSTGRES_PORT` and `DB_PORT` to another port. Compose reads the first and pytest reads the second.

### 3. Run the complete pipeline

> **Resets the CI database:** the runner removes an existing Lab 04 CI environment before it starts, and removes its own at the end.

```powershell
.\labs\lab-04-database-ci\scripts\run-ci-tests.ps1
```

Expected: nine migrations applied and validated, eight tests passed, then `LAB 04 CI RESULT: PASSED`.

### 4. Keep the environment for inspection

```powershell
.\labs\lab-04-database-ci\scripts\run-ci-tests.ps1 -KeepEnvironment
```

The database stays available for steps 5 and 6.

### 5. Run the tests separately

```powershell
python -m pytest .\labs\lab-04-database-ci\tests -v
```

The database must be running with all nine migrations applied.

### 6. Run Flyway separately

```powershell
docker compose -f $CiCompose run --rm flyway info
docker compose -f $CiCompose run --rm flyway validate
```

To build the database without the runner:

```powershell
docker compose -f $CiCompose up -d --wait db
docker compose -f $CiCompose run --rm flyway migrate
```

On a database that is already at V9, `migrate` changes nothing.

### 7. Prepare the failure environment

> **Resets the fixtures and the failure database:** the script replaces the `.sql` files in `fixtures/failure-migrations/`, and `down` deletes an existing `lab04_failure_db`.

```powershell
.\labs\lab-04-database-ci\scripts\prepare-failure-fixtures.ps1

docker compose -f $FailureCompose down
docker compose -f $FailureCompose up -d --wait db
```

Expected: `Prepared 9 migration fixtures.` and a healthy database.

### 8. Experiment A — Invalid SQL

Add the fault and migrate:

```powershell
$V9 = ".\labs\lab-04-database-ci\fixtures\failure-migrations\V9__backfill_customer_email_domains.sql"
Add-Content -Path $V9 -Value "`nTHIS IS DELIBERATELY INVALID SQL;"

docker compose -f $FailureCompose run --rm flyway migrate
```

Expected: V1–V8 are applied, and V9 fails with SQLSTATE `42601`. Check the rollback in PostgreSQL:

```powershell
docker compose -f $FailureCompose exec -T db `
    psql -X -U lab04_user -d lab04_failure_db `
    -c "SELECT version, success FROM flyway_schema_history ORDER BY installed_rank;" `
    -c "SELECT COUNT(*) AS column_count FROM information_schema.columns WHERE table_name = 'customers' AND column_name = 'email_domain';" `
    -c "SELECT COUNT(*) AS customer_count FROM customers;"
```

Expected: a history that ends at V8, a column count of 0 and a customer count of 5. Restore all fixtures from Lab 03 and retry on the same database:

```powershell
.\labs\lab-04-database-ci\scripts\prepare-failure-fixtures.ps1

docker compose -f $FailureCompose run --rm flyway migrate
```

Expected: only V9 is applied.

### 9. Experiment B — Checksum mismatch

Continue with the database from step 8. Edit the applied V8 and validate:

```powershell
$V8 = ".\labs\lab-04-database-ci\fixtures\failure-migrations\V8__enforce_case_insensitive_email_uniqueness.sql"
Add-Content -Path $V8 -Value "`n-- Deliberate checksum mismatch experiment"

docker compose -f $FailureCompose run --rm flyway validate
```

Expected: a checksum mismatch for version 8. Restore the fixtures and validate again:

```powershell
.\labs\lab-04-database-ci\scripts\prepare-failure-fixtures.ps1

docker compose -f $FailureCompose run --rm flyway validate
```

Expected: `Successfully validated 9 migrations`.

Steps 8 and 9 restore the files with the preparation script, which also compares their hashes. The original experiments used a separate backup file for each migration; the [failure report](./docs/failure-reports/lab-04-migration-failure-experiments.md) describes that procedure.

### 10. Clean up

> **Deletes both Lab 04 databases.** The migration files and the other labs are not affected.

```powershell
docker compose -f $CiCompose down
docker compose -f $FailureCompose down
```

## Scope and Limitations

**CI**

- The workflow has passed for a pull request. The push and manual triggers, the cancellation of outdated runs and the cleanup after a failed job have not been tested.
- No failure has been injected in GitHub Actions.
- Branch protection and required status checks are not configured by this lab.
- The Python packages use version ranges without a lock file, and the workflow uses major-version tags for its actions and `ubuntu-latest`. Only the two container images are pinned exactly.

**Tests**

- The tests check column names, order and nullability, but not data types, defaults or the index on `account_status`.
- The pipeline tests only a new installation with five sample customers. It does not test an upgrade of a database with existing data.
- Validation runs on a new database, so it does not detect edits to migrations that were deployed elsewhere.

**Failure experiments**

- They were run by hand and are not repeated by the pipeline.
- Transactional rollback was shown for these migrations on PostgreSQL 17.12. Some PostgreSQL statements, such as `CREATE INDEX CONCURRENTLY`, cannot run in a transaction block, and other engines may behave differently.

**Operations**

- No production deployment, and no rolling or blue/green deployment, was tested.
- No other database engine or PostgreSQL version was tested.
- Backup, restore and point-in-time recovery were not tested. The databases are stored in memory and are not recoverable.
- Large tables, lock duration and concurrent traffic were not tested.

### Possible extensions

These are not part of the lab: running the failure experiments automatically, testing an upgrade from an earlier version with existing data, validating against a database that keeps its history, and requiring the check before merging.

## Lab Completion Summary

- [x] Pinned the PostgreSQL and Flyway images by digest
- [x] Created a temporary PostgreSQL database for each run
- [x] Applied the nine Lab 03 migrations to an empty database
- [x] Validated the migrations with Flyway
- [x] Passed eight automated tests in the recorded local run
- [x] Built a local runner with exit-code checks and cleanup
- [x] Wrote the GitHub Actions workflow
- [x] Separated the failure environment from the main CI environment
- [x] Detected invalid SQL, confirmed the rollback and retried successfully
- [x] Detected an edited migration and restored it, confirmed by hash
- [x] Documented the failure experiments in one report
- [x] Passed the first GitHub Actions run on a pull request

The most important outcome is not that the pipeline runs migrations. It is that each run starts from nothing, checks the database independently of the tool that changed it, and has been shown to detect two kinds of failure.
