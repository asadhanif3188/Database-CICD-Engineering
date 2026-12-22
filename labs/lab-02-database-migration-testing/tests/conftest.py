import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv


# Resolve Lab 02 root directory.
LAB_ROOT = Path(__file__).resolve().parent.parent

# Load environment variables from Lab 02's local .env file.
load_dotenv(LAB_ROOT / ".env")


@pytest.fixture(scope="session")
def db_connection():
    """
    Provides a PostgreSQL connection for the test session.
    """

    connection = psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["DB_PASSWORD"],
    )

    yield connection

    connection.close()



@pytest.fixture(scope="session")
def incremental_db_connection():
    """
    Provides a connection to the database used for incremental
    migration testing.
    """

    connection = psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname="migration_test_incremental",
        user=os.environ["POSTGRES_USER"],
        password=os.environ["DB_PASSWORD"],
    )

    yield connection

    connection.close()


@pytest.fixture
def incremental_db_transaction(incremental_db_connection):
    """
    Provides an isolated transaction for each incremental
    migration test. All test changes are rolled back.
    """

    try:
        yield incremental_db_connection
    finally:
        incremental_db_connection.rollback()



@pytest.fixture
def db_transaction(db_connection):
    """
    Provides an isolated transaction for each test.

    All database changes are rolled back after the test.
    """

    try:
        yield db_connection
    finally:
        db_connection.rollback()