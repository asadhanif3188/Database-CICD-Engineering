# Lab 02 — Duplicate Email Migration Failure and Recovery

## 1. Incident Summary

**Experiment:** V5 customer email backfill failure
**Database:** `migration_test_failure`
**Database engine:** PostgreSQL 17.12
**Migration tool:** Flyway OSS 11.20.3
**Migration:** `V5__backfill_customer_emails.sql`
**Outcome:** Failure reproduced, transactional rollback verified, data repaired, migration recovered successfully.

The experiment intentionally introduced duplicate customer email addresses before applying V5. The migration was expected to fail when PostgreSQL attempted to create the unique email constraint.

## 2. Initial Database State

The database was migrated through V4.

Three customer records were inserted:

| Customer ID | Customer | Email |
|---|---|---|
| 1 | Duplicate Customer One | duplicate@example.test |
| 2 | Duplicate Customer Two | duplicate@example.test |
| 3 | Legacy Customer Three | NULL |

Two records shared the same email address. The third record required email backfilling.

## 3. Failure Injection

Flyway was executed against the database to apply the pending V5 migration.

The migration performed:

1. Backfill missing customer emails.
2. Enforce NOT NULL on the email column.
3. Create the unique email constraint.

PostgreSQL rejected the unique constraint creation.

**Observed SQLSTATE:** `23505`

**Error:**

`ERROR: could not create unique index "uq_customers_email"`

`Detail: Key (email)=(duplicate@example.test) is duplicated.`

Flyway reported:

`Migration ... failed! Changes successfully rolled back.`

## 4. Transactional Rollback Verification

After the failure, the following checks were performed:

| Verification | Observed result |
|---|---|
| Legacy customer's email | Still NULL |
| Email column nullable | YES |
| Unique email constraint | Absent |
| Flyway migration history | V1–V4 only |
| Original duplicate records | Preserved |

This confirmed that PostgreSQL rolled back the earlier V5 statements when the unique constraint creation failed.

No partial V5 schema changes remained.

**Flyway history observation:** Flyway OSS 11.20.3 did not leave a failed V5 history record in this PostgreSQL experiment. The history contained only the four successful migrations.

## 5. Root Cause

The migration assumed that all existing non-NULL customer email addresses were unique.

That assumption was incorrect.

The backfill statement only handled NULL email values. It did not resolve pre-existing duplicate email addresses.

Consequently, PostgreSQL could not create the unique constraint.

## 6. Recovery Procedure

The duplicate email records were identified using:

```sql
SELECT
    email,
    COUNT(*) AS duplicate_count,
    ARRAY_AGG(customer_id ORDER BY customer_id) AS customer_ids
FROM customers
WHERE email IS NOT NULL
GROUP BY email
HAVING COUNT(*) > 1;
```

The conflicting records were corrected without deleting either customer:

```sql
UPDATE customers
SET email = 'duplicate-customer-2@example.test'
WHERE customer_id = 2;
```

A second duplicate-detection query returned zero rows.

Flyway was then executed again.

V5 applied successfully, and the database advanced from V4 to V5.

No `flyway repair` operation was required because the failed migration had not left a failed history record.

## 7. Post-Recovery Verification

The resulting customer records were:

| Customer ID | Email |
|---|---|
| 1 | duplicate@example.test |
| 2 | duplicate-customer-2@example.test |
| 3 | customer-3@example.test |

Additional verification confirmed:

- Email column is NOT NULL.
- Unique constraint `uq_customers_email` exists.
- Flyway history contains V1–V5.
- All five migration records have `success = true`.

## 8. Engineering Lessons

1. Existing data must be profiled before introducing new constraints.
2. A migration can be syntactically valid but fail against real production data.
3. PostgreSQL transactional DDL can protect a migration from partial schema changes.
4. A failed migration does not necessarily produce a failed Flyway history record.
5. Recovery should correct the underlying data-quality issue rather than weaken the intended constraint.
6. Migration testing should include deliberately invalid legacy data.
7. Migration execution success and business-data correctness must be verified separately.

## 9. Final Outcome

**Status: Recovered successfully.**

The experiment demonstrated a complete failure-injection and recovery workflow:

- Failure reproduced.
- Root cause identified.
- Transactional rollback independently verified.
- Duplicate data corrected.
- Migration retried successfully.
- Final schema, data, and Flyway history verified.
