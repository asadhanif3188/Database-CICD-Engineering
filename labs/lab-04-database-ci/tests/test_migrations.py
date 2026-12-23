import psycopg
import pytest


def test_all_nine_migrations_applied_successfully(db_connection):
    with db_connection.cursor() as cur:
        cur.execute("""
            SELECT version, success
            FROM flyway_schema_history
            WHERE type = 'SQL'
            ORDER BY installed_rank;
        """)
        rows = cur.fetchall()

    assert len(rows) == 9
    assert [row[0] for row in rows] == [str(i) for i in range(1, 10)]
    assert all(row[1] for row in rows)


def test_final_customer_schema_matches_contract(db_connection):
    with db_connection.cursor() as cur:
        cur.execute("""
            SELECT column_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'customers'
            ORDER BY ordinal_position;
        """)
        columns = cur.fetchall()

    assert columns == [
        ("customer_id", "NO"),
        ("email", "NO"),
        ("created_at", "NO"),
        ("first_name", "NO"),
        ("last_name", "NO"),
        ("account_status", "NO"),
        ("email_domain", "NO"),
    ]


def test_legacy_full_name_column_was_removed(db_connection):
    with db_connection.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*)
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'customers'
              AND column_name = 'full_name';
        """)
        count = cur.fetchone()[0]

    assert count == 0


def test_original_customer_records_survived_migrations(db_connection):
    with db_connection.cursor() as cur:
        cur.execute("""
            SELECT customer_id, first_name, last_name
            FROM customers
            ORDER BY customer_id;
        """)
        rows = cur.fetchall()

    assert rows == [
        (1, "Asad", "Hanif"),
        (2, "Muhammad", "Asad Hanif"),
        (3, "Ali", "Raza"),
        (4, "Madonna", ""),
        (5, "Ali", "Raza"),
    ]


def test_customer_email_domains_are_consistent(db_connection):
    with db_connection.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*)
            FROM customers
            WHERE email_domain <> split_part(email, '@', 2)
               OR email_domain = '';
        """)
        invalid_count = cur.fetchone()[0]

    assert invalid_count == 0


def test_account_status_constraint_rejects_invalid_values(db_connection):
    with pytest.raises(psycopg.errors.CheckViolation):
        with db_connection.transaction():
            with db_connection.transaction():
                with db_connection.cursor() as cur:
                    cur.execute("""
                        INSERT INTO customers (
                            email, created_at,
                            first_name, last_name,
                            account_status, email_domain
                        )
                        VALUES (
                            'ci-invalid-status@example.test',
                            CURRENT_TIMESTAMP, 'CI', 'Test',
                            'unknown', 'example.test'
                        );
                    """)


def test_case_insensitive_email_uniqueness_is_enforced(db_connection):
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db_connection.transaction():
            with db_connection.transaction():
                with db_connection.cursor() as cur:
                    cur.execute("""
                        INSERT INTO customers (
                            email, created_at,
                            first_name, last_name,
                            account_status, email_domain
                        )
                        VALUES (
                            'ASAD.HANIF@EXAMPLE.TEST',
                            CURRENT_TIMESTAMP, 'Duplicate', 'Customer',
                            'active', 'example.test'
                        );
                    """)


def test_customer_first_name_cannot_be_null(db_connection):
    with pytest.raises(psycopg.errors.NotNullViolation):
        with db_connection.transaction():
            with db_connection.transaction():
                with db_connection.cursor() as cur:
                    cur.execute("""
                        INSERT INTO customers (
                            email, created_at,
                            first_name, last_name,
                            account_status, email_domain
                        )
                        VALUES (
                            'ci-null-name@example.test',
                            CURRENT_TIMESTAMP, NULL, 'Test',
                            'active', 'example.test'
                        );
                    """)
