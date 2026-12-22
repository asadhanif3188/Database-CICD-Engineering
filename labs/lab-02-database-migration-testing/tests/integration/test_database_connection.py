import pytest


@pytest.mark.integration
def test_postgres_connection_is_available(db_connection):
    """Verify that the test harness can execute SQL against PostgreSQL."""

    with db_connection.cursor() as cursor:
        cursor.execute("SELECT 1;")
        result = cursor.fetchone()

    assert result == (1,)


@pytest.mark.integration
def test_database_identity(db_connection):
    """Verify that tests connect to the intended database and user."""

    with db_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT current_database(), current_user;
            """
        )
        database, user = cursor.fetchone()

    assert database == "migration_test_db"
    assert user == "lab02_user"


@pytest.mark.integration
def test_postgresql_major_version(db_connection):
    """Verify that the database is running PostgreSQL 17 or later."""

    with db_connection.cursor() as cursor:
        cursor.execute("SHOW server_version_num;")
        version_number = int(cursor.fetchone()[0])

    assert version_number >= 170000