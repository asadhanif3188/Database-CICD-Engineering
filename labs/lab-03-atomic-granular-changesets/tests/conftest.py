import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv


LAB_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(LAB_ROOT / ".env")


@pytest.fixture
def connect_db():
    """
    Return a connection factory for the Lab 03 databases.

    All test connections use read-only transactions to prevent
    automated tests from changing experimental database state.
    """

    required_settings = [
        "POSTGRES_USER",
        "DB_PASSWORD",
    ]

    missing = [
        setting
        for setting in required_settings
        if not os.getenv(setting)
    ]

    if missing:
        pytest.fail(
            f"Missing database environment settings: {', '.join(missing)}"
        )

    def _connect(database_name: str):
        connection = psycopg.connect(
            host="127.0.0.1",
            port=int(os.getenv("POSTGRES_PORT", "5432")),
            dbname=database_name,
            user=os.environ["POSTGRES_USER"],
            password=os.environ["DB_PASSWORD"],
            connect_timeout=5,
        )

        connection.execute("SET TRANSACTION READ ONLY")

        return connection

    return _connect
