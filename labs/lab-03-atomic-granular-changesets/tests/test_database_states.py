
def get_current_version(connection):
    row = connection.execute(
        """
        SELECT version
        FROM flyway_schema_history
        WHERE success = TRUE
        ORDER BY installed_rank DESC
        LIMIT 1
        """
    ).fetchone()

    return int(row[0])


def column_exists(connection, column_name):
    row = connection.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'customers'
              AND column_name = %s
        )
        """,
        (column_name,),
    ).fetchone()

    return row[0]


def test_main_database_is_at_v6(connect_db):
    with connect_db("lab03_db") as connection:
        assert get_current_version(connection) == 6


def test_main_database_has_new_name_schema(connect_db):
    with connect_db("lab03_db") as connection:
        assert column_exists(connection, "first_name")
        assert column_exists(connection, "last_name")
        assert not column_exists(connection, "full_name")

        nullable_columns = connection.execute(
            """
            SELECT column_name, is_nullable
            FROM information_schema.columns
            WHERE table_name = 'customers'
              AND column_name IN ('first_name', 'last_name')
            """
        ).fetchall()

        assert len(nullable_columns) == 2
        assert all(row[1] == "NO" for row in nullable_columns)


def test_main_database_preserves_customer_data(connect_db):
    with connect_db("lab03_db") as connection:
        result = connection.execute(
            """
            SELECT
                COUNT(*),
                COUNT(*) FILTER (
                    WHERE first_name IS NULL OR last_name IS NULL
                )
            FROM customers
            """
        ).fetchone()

        assert result[0] == 9
        assert result[1] == 0


def test_failure_database_is_at_v9(connect_db):
    with connect_db("lab03_failure_db") as connection:
        assert get_current_version(connection) == 9


def test_case_insensitive_email_index_exists(connect_db):
    with connect_db("lab03_failure_db") as connection:
        index = connection.execute(
            """
            SELECT indexdef
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'customers'
              AND indexname = 'uq_customers_email_lower'
            """
        ).fetchone()

        assert index is not None
        assert "UNIQUE" in index[0].upper()
        assert "LOWER" in index[0].upper()


def test_email_domain_backfill_is_complete(connect_db):
    with connect_db("lab03_failure_db") as connection:
        assert column_exists(connection, "email_domain")

        result = connection.execute(
            """
            SELECT
                COUNT(*),
                COUNT(*) FILTER (
                    WHERE email_domain IS NULL
                       OR btrim(email_domain) = ''
                ),
                COUNT(*) FILTER (
                    WHERE email_domain <> 'example.test'
                )
            FROM customers
            """
        ).fetchone()

        assert result[0] == 7
        assert result[1] == 0
        assert result[2] == 0


def test_failure_database_preserves_both_test_customers(connect_db):
    with connect_db("lab03_failure_db") as connection:
        customers = connection.execute(
            """
            SELECT customer_id
            FROM customers
            WHERE customer_id IN (6, 7)
            ORDER BY customer_id
            """
        ).fetchall()

        assert [row[0] for row in customers] == [6, 7]


def test_contract_database_is_at_v6(connect_db):
    with connect_db("lab03_contract_db") as connection:
        assert get_current_version(connection) == 6
        assert not column_exists(connection, "full_name")
        assert column_exists(connection, "first_name")
        assert column_exists(connection, "last_name")

        customer_count = connection.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()[0]

        assert customer_count == 5



def test_email_domain_is_not_nullable(connect_db):
    with connect_db("lab03_failure_db") as connection:
        result = connection.execute(
            """
            SELECT is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'customers'
              AND column_name = 'email_domain'
            """
        ).fetchone()

        assert result is not None
        assert result[0] == "NO"


def test_no_case_insensitive_email_duplicates(connect_db):
    with connect_db("lab03_failure_db") as connection:
        duplicates = connection.execute(
            """
            SELECT lower(email)
            FROM customers
            GROUP BY lower(email)
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        assert duplicates == []

