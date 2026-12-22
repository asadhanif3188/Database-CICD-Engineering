# Lab 01 — Legacy Database Adoption and Flyway Baselining

**Environment:** Flyway OSS 11.20.3, PostgreSQL 17.12, Docker Compose. Lab run on 2026-12-22.

**Result:** A manually built database, `legacy_appdb`, was baselined at version 5. Flyway then applied V6 and V7 to it. The three sample rows were unchanged, and the V1–V7 history of `appdb` showed no trace of the legacy workflow.

All observed results come from the terminal output of the lab run, unless marked as a repository check. Flyway timestamps are shown as printed by `flyway info`. Checksum, SQL failure and container recreation tests are covered separately in [lab-01-failure-analysis.md](./lab-01-failure-analysis.md).

## 1. Objective

Many databases exist before migration tooling is introduced. Their schemas were built by hand, by scripts or by an application framework, and there is no reliable record of which changes were applied. Bringing them under migration management gives every later change a version, a review path and a recorded history.

The difficulty is that such a database already holds schema and data:

- Running the full migration sequence would try to create objects that already exist.
- Rebuilding the database from V1 would discard its data.
- Flyway has no history table to tell it which migrations the schema already reflects.

This exercise tests one solution: declare the existing schema to be at a known version with `flyway baseline`, then apply only the later migrations.

## 2. Initial Architecture

Both databases run in the same PostgreSQL container, `db-cicd-lab-postgres`. Each has its own Flyway service, migration directory and `flyway_schema_history` table.

```mermaid
flowchart LR
    M["database/migrations/<br/>V1–V7"] --> F["flyway"]
    L["database/legacy-migrations/<br/>copies of V6, V7"] --> FL["flyway-legacy"]
    subgraph PG["db: PostgreSQL 17.12"]
        A[("appdb<br/>history: V1–V7")]
        B[("legacy_appdb<br/>history: baseline 5, V6, V7")]
    end
    F --> A
    FL --> B
```

| | Original path | Legacy path |
|---|---|---|
| Database | `appdb` | `legacy_appdb` |
| Compose service | `flyway` | `flyway-legacy` |
| Migration directory | `database/migrations/` | `database/legacy-migrations/` |
| Directory contents | V1–V7 (canonical) | Copies of V6 and V7 only |
| How the V5 schema was created | Flyway ran V1–V5 | Manual DDL in `psql` |

Both services use the `flyway/flyway:11` image and mount their directory read-only at `/flyway/sql`. They differ only in the target database and the mounted directory.

`legacy-migrations/` introduces no new versions. A repository check confirmed that its V6 and V7 files are byte-identical to the canonical files.

The separation is logical, not physical. Both databases share one server, one `pgdata` volume and one database user.

## 3. Legacy Database Preparation

`legacy_appdb` was created with `CREATE DATABASE`, and its tables were created by hand in `psql`. **Flyway did not create any of the objects in this section.** The full DDL is in [section 9](#9-reproducibility).

The manual schema combines the effects of V1–V5. For example, `orders.status` was part of the original `CREATE TABLE`, whereas V3 adds it with `ALTER TABLE`.

| Table | Columns | Named constraints and indexes | Canonical source |
|---|---|---|---|
| `users` | `id`, `full_name VARCHAR(150)`, `email VARCHAR(255)`, `created_at` | Index `idx_users_email` | V1, V5 |
| `orders` | `id`, `user_id`, `total_amount NUMERIC(12,2)`, `created_at`, `status VARCHAR(30)` | `fk_orders_users`, `chk_orders_total_amount`, `chk_orders_status`; indexes `idx_orders_user_id`, `idx_orders_status` | V2, V3, V5 |
| `products` | `id`, `name VARCHAR(150)`, `price NUMERIC(12,2)`, `created_at` | `chk_products_price` | V4 |

Each table also has an identity primary key on `id`, and `users.email` has an unnamed `UNIQUE` constraint.

One row was inserted into each table to stand in for existing data:

| Table | Row | `created_at` |
|---|---|---|
| `users` | `1`, `Legacy User`, `legacy.user@example.com` | `2026-12-22 08:49:30.316195+00` |
| `orders` | `1`, user `1`, `1250.00`, `COMPLETED` | `2026-12-22 08:49:30.338601+00` |
| `products` | `1`, `Legacy Product`, `1250.00` | `2026-12-22 08:49:30.903332+00` |

The manual DDL matches V1–V5 when the files are read side by side. No catalog-level schema comparison against a database migrated to V5 was supplied.

## 4. Flyway Baselining

### Command and result

```powershell
docker compose run --rm flyway-legacy baseline -baselineVersion=5
```

```text
Database: jdbc:postgresql://db:5432/legacy_appdb (PostgreSQL 17.12)
Creating Schema History table "public"."flyway_schema_history" with baseline ...
Successfully baselined schema with version: 5
```

The command created the history table and inserted one marker row. It did not run migration SQL, change the application tables or inspect whether the schema really matches V5. Version 5 is a statement made by the operator, and Flyway accepts it as given.

### State before migrating

`flyway info` then reported schema version 5:

| Version | Description | Type | State |
|---|---|---|---|
| 5 | `<< Flyway Baseline >>` | BASELINE | Baseline |
| 6 | increase users full name length | SQL | Pending |
| 7 | create categories | SQL | Pending |

### Why V1–V5 were not executed

Two independent conditions prevented it:

1. The baseline tells `migrate` to ignore versioned migrations up to and including version 5.
2. `legacy-migrations/` does not contain V1–V5, so Flyway could not see them.

Because both applied, this exercise does not show the first condition working on its own. That would require running `flyway-legacy` against the canonical directory, which was not tested. By design, a baseline alone is sufficient to skip V1–V5.

### Baseline marker compared with an executed migration

| | Baseline marker | Executed migration |
|---|---|---|
| History type | `BASELINE` | `SQL` |
| State in `flyway info` | `Baseline` | `Success` |
| SQL run against the schema | None | The migration file |
| What it shows | An operator declared this version | Flyway ran this file successfully |

The marker has `success = t` in `flyway_schema_history`. This means that the marker was recorded, not that V1–V5 were run.

### `baseline` command compared with a baseline migration

Flyway uses the word "baseline" for two different features:

- **`baseline` command** (used here): adds a marker to the history of an existing database. It contains no schema SQL.
- **Baseline migration** (not used here): a versioned script with the `B` prefix, such as `B5__baseline.sql`. It contains the cumulative schema up to that version, so a new, empty database can start from it instead of replaying the earlier migrations.

The command adopts a database that already has the schema. A baseline migration builds the schema where it does not exist.

## 5. Post-Baseline Migration Execution

```powershell
docker compose run --rm flyway-legacy migrate
```

```text
Successfully validated 3 migrations (execution time 00:00.194s)
Current version of schema "public": 5
Migrating schema "public" to version "6 - increase users full name length"
Migrating schema "public" to version "7 - create categories"
Successfully applied 2 migrations to schema "public", now at version v7 (execution time 00:00.104s)
```

Flyway counted three migrations but applied two. The third is the baseline entry.

- **V6** changed `users.full_name` to `VARCHAR(200)`.
- **V7** created the `categories` table.

A separate `validate` run afterwards also passed: `Successfully validated 3 migrations (execution time 00:00.117s)`.

### Resulting history of `legacy_appdb`

This table combines the output of `flyway info` with a direct query of `flyway_schema_history`.

| Rank | Version | Description | Type | Installed on | State | `success` |
|---|---|---|---|---|---|---|
| 1 | 5 | `<< Flyway Baseline >>` | BASELINE | 2026-12-22 08:50:02 | Baseline | `t` |
| 2 | 6 | increase users full name length | SQL | 2026-12-22 08:53:28 | Success | `t` |
| 3 | 7 | create categories | SQL | 2026-12-22 08:53:28 | Success | `t` |

There are no rows for V1–V4, and version 5 appears only as a baseline.

## 6. Verification

| Check | Expected | Observed | Evidence |
|---|---|---|---|
| Schema version | 7 | 7 | `flyway-legacy info` |
| `users.full_name` length | 200 after V6 | 200 | `information_schema.columns` |
| `categories` table | Exists after V7 | Exists | `to_regclass('public.categories')` returned `categories` |
| Sample data | Unchanged | Same row in all three tables, including `created_at` | `SELECT *` before and after |
| `appdb` history | V1–V7, no baseline | V1–V7, all `SQL` and `Success` | `flyway info` |

**Column change.** The starting length of 150 comes from the manual `CREATE TABLE` statement. It was not queried from the catalog before V6 ran.

**New table.** The check proves that `categories` exists. Its columns were not queried.

**Data preservation.** The comparison covers one row in each of three tables. It shows that these migrations kept the sample data, but not how they would behave with large tables or concurrent traffic.

**Isolation of `appdb`.** After the legacy migration, `appdb` reported schema version 7 with this history:

| Versions | Installed on | Type | State |
|---|---|---|---|
| V1–V5 | 2026-12-22 08:05:48 | SQL | Success |
| V6 | 2026-12-22 08:11:20 | SQL | Success |
| V7 | 2026-12-22 08:13:54 | SQL | Success |

Every entry predates the legacy baseline at 08:50:02, and there is no `BASELINE` row. This supports isolation at the migration-history level. The tables and data in `appdb` were not compared before and after the exercise.

## 7. Failure Scenarios and Risks

No failure was deliberately triggered in this exercise. It tested only the successful path.

### Outcomes checked

| Risk | What was observed | Limit of the evidence |
|---|---|---|
| Replay of V1–V5 | Only V6 and V7 were applied | V1–V5 were also absent from the directory |
| Data loss | All three sample rows were unchanged | Three rows only |
| Baselining the wrong database | Output named `legacy_appdb`; `appdb` has no baseline row | No wrong target was attempted |

### Risks discussed analytically

None of these scenarios was tested.

| Risk | Consequence | Mitigation |
|---|---|---|
| Baseline version too high | Migrations the schema still needs are skipped without an error | Compare the schema with a reference database before choosing the version |
| Baseline version too low | Flyway tries to run changes that already exist. With V1–V5 missing from `legacy-migrations/`, the mistake could go unnoticed here | Same comparison; keep the full sequence visible to Flyway |
| `-baselineVersion` omitted | Flyway uses its default version, 1 | Always set the version explicitly and check `info` before `migrate` |
| Baseline applied to the wrong database | A misleading history is created in a database that was not meant to be adopted | Check the JDBC URL in the output; use separate credentials for each target |
| Schema does not match the declared version | `baseline` and `validate` still pass, and a later migration may fail or build on a wrong assumption | Compare schemas before baselining |
| Missing or inconsistent legacy objects | A missing index or constraint stays missing, because its migration is never run | Compare constraints, indexes, types and defaults, not only table names |
| Version or filename conflicts | Two files with the same version in one location stop Flyway. Copies in separate directories can diverge without either service detecting it | Use one canonical directory, or compare the copies in CI |
| Unexpected schema changes | A type change can fail, take a blocking lock or rewrite a table | Rehearse on a restored copy and take a tested backup first |

The most important risk is a mismatch between the schema and its declared version. V6 needs only `users.full_name`, and V7 needs only that `categories` does not exist. Both would have succeeded even if, for example, an index from V5 had been missing. **Their success does not prove that the legacy schema matched V5.**

## 8. Engineering Lessons

- **Adoption is mainly a verification task.** The baseline is a single command. The real work is proving which version the existing schema represents.
- **A baseline initializes history but does not reconstruct it.** The record of `legacy_appdb` starts at version 5. How the schema reached that point must be documented elsewhere.
- **Version alignment is assumed, not enforced.** `validate` compares migration files with the history table. It does not compare the live schema with either.
- **Separate targets make commands easier to control.** Dedicated services tie each directory to one database, so an operator does not have to override a URL by hand.
- **Separate directories have a maintenance cost.** Each future migration must be copied to `legacy-migrations/` or the two databases will diverge. Since a baseline already excludes earlier versions, a shared canonical directory is the simpler long-term design.
- **Safe onboarding needs a gate between steps.** A CI/CD process should compare the schema, back up, baseline, review `info`, migrate and then verify. In this lab, `info` was reviewed between `baseline` and `migrate`.

## 9. Reproducibility

Run all PowerShell commands from `labs/lab-01-database-versioning/`, with a local `.env` file based on `.env.example`. The commands below assume the lab's database user, `app`.

These steps require that `legacy_appdb` does not already exist. The adoption steps match the lab run. Step 1 is a prerequisite whose output was not part of the supplied evidence.

**1. Start PostgreSQL and bring `appdb` to V7**

```powershell
docker compose up -d db
docker compose run --rm flyway migrate
```

**2. Prepare the legacy migration directory**

The files are already present in the working tree. To recreate them:

```powershell
New-Item -ItemType Directory -Force .\database\legacy-migrations
Copy-Item .\database\migrations\V6__increase_users_full_name_length.sql .\database\legacy-migrations\
Copy-Item .\database\migrations\V7__create_categories.sql .\database\legacy-migrations\
Get-ChildItem .\database\legacy-migrations
```

**3. Create the legacy database**

```powershell
docker compose exec db psql -U app -d postgres
```

In the `psql` session:

```sql
CREATE DATABASE legacy_appdb;
\c legacy_appdb

CREATE TABLE users (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE orders (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_orders_users FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT chk_orders_total_amount CHECK (total_amount >= 0),
    status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    CONSTRAINT chk_orders_status CHECK (
        status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'CANCELLED')
    )
);

CREATE TABLE products (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    price NUMERIC(12, 2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_products_price CHECK (price >= 0)
);

CREATE INDEX idx_orders_user_id ON orders(user_id);
CREATE INDEX idx_orders_status ON orders(status);
CREATE INDEX idx_users_email ON users(email);

INSERT INTO users (full_name, email)
VALUES ('Legacy User', 'legacy.user@example.com');

INSERT INTO orders (user_id, total_amount, status)
VALUES (1, 1250.00, 'COMPLETED');

INSERT INTO products (name, price)
VALUES ('Legacy Product', 1250.00);

SELECT * FROM users;
SELECT * FROM orders;
SELECT * FROM products;
\q
```

**4. Baseline, review, migrate and validate**

```powershell
docker compose run --rm flyway-legacy baseline -baselineVersion=5
docker compose run --rm flyway-legacy info
docker compose run --rm flyway-legacy migrate
docker compose run --rm flyway-legacy validate
docker compose run --rm flyway-legacy info
```

Expected: the first `info` shows version 5 with V6 and V7 pending. The second shows version 7 with V6 and V7 successful.

**5. Verify the schema and data**

```powershell
docker compose exec db psql -U app -d legacy_appdb
```

```sql
SELECT installed_rank, version, description, type, success
FROM flyway_schema_history
ORDER BY installed_rank;

SELECT character_maximum_length
FROM information_schema.columns
WHERE table_name = 'users'
  AND column_name = 'full_name';

SELECT to_regclass('public.categories');

SELECT * FROM users;
SELECT * FROM orders;
SELECT * FROM products;
\q
```

**6. Confirm that `appdb` is unaffected**

```powershell
docker compose run --rm flyway info
docker compose run --rm flyway-legacy info
```

`docker compose config` was also used in the lab to inspect the resolved configuration. Its output includes the database password in plain text, so do not paste it into reports or CI logs.

## 10. Conclusion

An existing database was brought under Flyway management without rebuilding it or replaying V1–V5. `legacy_appdb` and `appdb` now both report version 7, but their histories differ: `appdb` records seven executed migrations, while `legacy_appdb` records a baseline and two.

Remaining limitations:

- The match between the legacy schema and V5 was not verified with a catalog-level comparison.
- The effect of the baseline was not tested with V1–V5 visible to Flyway.
- No failure scenario, backup, restore or rollback was tested.
- The data set was three rows, with no concurrent activity.

The exercise demonstrates the baselining mechanism. It does not establish production readiness or recovery capability. The most useful next step is an automated comparison of the legacy schema with a reference database migrated to V5, run before any baseline.
