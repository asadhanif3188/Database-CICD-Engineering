
# Lab 01 — Failure Analysis Report

**Environment:** Flyway OSS 11.20.3, PostgreSQL 17.12, Docker Compose. Lab run on 2026-12-22.

## Failure 01: Migration Checksum Mismatch
- Scenario: `V1__create_users.sql` was modified after it had already been applied to the database, then `flyway validate` was run.
- Expected behavior: Flyway detects that the file no longer matches the applied version and fails validation.
- Actual behavior: As expected. `validate` failed with `Migration checksum mismatch for migration version 1`.
- Detection: `docker compose run --rm flyway validate` reported two different checksums:
  - Applied to database: `2122919608`
  - Resolved locally: `1090448744`
- Root cause: Flyway stores a checksum for each applied migration in `flyway_schema_history`. Editing V1 changed its local checksum, so it no longer matched the stored value.
- Recovery: Reverted the file with `git restore database/migrations/V1__create_users.sql`. Running `validate` again passed for all 5 migrations. `flyway repair` was not used, because the edit was unwanted and `repair` would have accepted it into the history without changing the schema.
- Prevention: Never edit an applied migration. Commit migrations to Git, run `flyway validate` in CI, and make each schema change in a new version. V6 (`increase users full name length`) followed this rule: it changed the `users` table without touching V1.
- Engineering conclusion: Applied migrations are immutable. The checksum exposes drift between the repository and the database, and Git provides the original file needed to recover.

## Failure 02: Invalid SQL Migration
- Scenario: `V7__create_categories.sql` was run with an invalid SQL statement, starting with `INVALID`, on line 6.
- Expected behavior: The migration fails, no partial changes remain, and the schema stays at version 6.
- Actual behavior: As expected. Flyway reported `Migration of schema "public" to version "7 - create categories" failed! Changes successfully rolled back.`
- Detection: `flyway migrate` failed with SQL state `42601` (`syntax error at or near "INVALID"`) and identified the file and line. Two queries confirmed the rollback:
  - `SELECT to_regclass('public.categories');` returned no value, so the table did not exist.
  - `flyway_schema_history` contained only versions 1–6, all successful, with no V7 row.
- Root cause: The migration contained invalid SQL. The `validate` step before the migration had passed for all 7 migrations, because it checks migration files against the history and does not check SQL syntax.
- Recovery: Removed the invalid statement from V7 and ran `flyway migrate` again. V7 was applied, the schema moved to version 7, and `validate` passed for all 7 migrations. Editing V7 was safe because it had never been applied successfully. `flyway repair` was not needed because no failed entry was recorded.
- Prevention: Run every migration against a temporary PostgreSQL database in CI before it reaches a shared environment. Keep migrations small, and isolate statements that cannot run in a transaction, such as `CREATE INDEX CONCURRENTLY`.
- Engineering conclusion: PostgreSQL supports transactional DDL, so a failed migration can roll back cleanly and be retried. This does not apply to every database or every statement. Passing `validate` does not prove that a migration will run.

## Failure 03: Container Recreation
- Scenario: The PostgreSQL container was removed with `docker compose down` and recreated with `docker compose up -d db`, to test whether the data would survive.
- Expected behavior: The container and network are removed, but the data and migration history remain.
- Actual behavior: As expected. No data was lost.
- Detection: Compared the database before and after recreation:
  - Before: `SELECT COUNT(*) FROM users;` returned 1.
  - After: `SELECT * FROM users;` returned the same row (`Ali Khan`, created at `2026-12-22 08:07:11 UTC`).
  - After: `flyway info` showed schema version 7, with all 7 migrations in the `Success` state.
- Root cause: This was a controlled test, not a fault. The data survived because it is stored in the named volume `pgdata`, mounted at `/var/lib/postgresql/data`. `docker compose down` does not remove named volumes by default.
- Recovery: `docker compose up -d db` was enough. No restore or migration was needed.
- Prevention: Always store database files in a named volume. Do not run `docker compose down -v` unless the data can be lost, because `-v` deletes the volume. Keep separate backups, since a volume is not a backup.
- Engineering conclusion: Containers are disposable, but database storage is not. Flyway's history is stored in the same database, so the data and its schema version persist together.

## Overall Lessons Learned
- Applied migrations are immutable. Fix or change the schema with a new version, not by editing an old one.
- `flyway validate` detects changed files, not bad SQL. CI needs both `validate` and a real `migrate` against a temporary database.
- Confirm recovery with evidence. Querying the tables and `flyway_schema_history` proved the state of the database after each failure.
