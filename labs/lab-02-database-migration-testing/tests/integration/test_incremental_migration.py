
import pytest
import psycopg


@pytest.mark.integration
@pytest.mark.migration
@pytest.mark.data
def test_legacy_customer_emails_were_backfilled(incremental_db_transaction):
    """Verify V5 generated deterministic emails for legacy customers."""

    with incremental_db_transaction.cursor() as cursor:
        cursor.execute(
            """
            SELECT customer_id, email
            FROM customers
            WHERE full_name IN (
                'Legacy Customer One',
                'Legacy Customer Two'
            )
            ORDER BY customer_id;
            """
        )

        customers = cursor.fetchall()

    assert customers == [
        (1, "customer-1@example.test"),
        (2, "customer-2@example.test"),
    ]


@pytest.mark.integration
@pytest.mark.migration
@pytest.mark.data
def test_existing_customer_email_was_preserved(incremental_db_transaction):
    """Verify V5 did not overwrite an existing email address."""

    with incremental_db_transaction.cursor() as cursor:
        cursor.execute(
            """
            SELECT email
            FROM customers
            WHERE full_name = %s;
            """,
            ("Existing Email Customer",),
        )

        result = cursor.fetchone()

    assert result is not None
    assert result[0] == "existing-customer@example.test"


@pytest.mark.integration
@pytest.mark.migration
@pytest.mark.schema
def test_customer_email_column_is_not_nullable(incremental_db_transaction):
    """Verify V5 enforced NOT NULL on customers.email."""

    with incremental_db_transaction.cursor() as cursor:
        cursor.execute(
            """
            SELECT is_nullable
            FROM information_schema.columns
            WHERE table_name = 'customers'
              AND column_name = 'email';
            """
        )

        result = cursor.fetchone()

    assert result is not None
    assert result[0] == "NO"


@pytest.mark.integration
@pytest.mark.migration
@pytest.mark.schema
def test_customer_email_unique_constraint_exists(incremental_db_transaction):
    """Verify V5 created the unique email constraint."""

    with incremental_db_transaction.cursor() as cursor:
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM pg_constraint
            WHERE conrelid = 'customers'::regclass
              AND conname = 'uq_customers_email'
              AND contype = 'u';
            """
        )

        constraint_count = cursor.fetchone()[0]

    assert constraint_count == 1


@pytest.mark.integration
@pytest.mark.migration
@pytest.mark.data
def test_customer_rejects_duplicate_email(incremental_db_transaction):
    """Verify V5's unique constraint rejects duplicate email addresses."""

    with incremental_db_transaction.cursor() as cursor:
        cursor.execute(
            """
            SELECT email
            FROM customers
            WHERE customer_id = 3;
            """
        )

        existing_email = cursor.fetchone()[0]

    with pytest.raises(psycopg.errors.UniqueViolation) as exc_info:
        with incremental_db_transaction.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO customers (full_name, email)
                VALUES (%s, %s);
                """,
                ("Duplicate Email Customer", existing_email),
            )

    assert exc_info.value.sqlstate == "23505"
