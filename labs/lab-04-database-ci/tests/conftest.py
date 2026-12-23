import os

import psycopg
import pytest


@pytest.fixture
def db_connection():
    conn = psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "lab04_ci_db"),
        user=os.getenv("POSTGRES_USER", "lab04_user"),
        password=os.environ["DB_PASSWORD"],
    )

    yield conn
    conn.close()

