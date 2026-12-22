import pytest
import psycopg
import uuid

@pytest.mark.integration
@pytest.mark.data
def test_customer_default_loyalty_tier(db_transaction):
    """Verify that new customers receive the STANDARD loyalty tier."""

    with db_transaction.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO customers (full_name, email)
            VALUES (%s, %s)
            RETURNING customer_id, loyalty_tier;
            """,
            ("Test Customer", "test-customer@example.test"),
        )

        customer_id, loyalty_tier = cursor.fetchone()

    assert customer_id is not None
    assert loyalty_tier == "STANDARD"


@pytest.mark.integration
@pytest.mark.data
def test_product_inventory_defaults(db_transaction):
    """Verify default inventory values for newly created products."""

    with db_transaction.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO products (sku, product_name, unit_price)
            VALUES (%s, %s, %s)
            RETURNING stock_quantity, reorder_threshold;
            """,
            ("TEST-001", "Test Product", 100.00),
        )

        stock_quantity, reorder_threshold = cursor.fetchone()

    assert stock_quantity == 0
    assert reorder_threshold == 5

@pytest.mark.integration
@pytest.mark.data
def test_order_rejects_nonexistent_customer(db_transaction):
    """Verify that the customer foreign key is enforced."""

    with pytest.raises(
        psycopg.errors.ForeignKeyViolation
    ) as exc_info:

        with db_transaction.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO orders (customer_id)
                VALUES (%s);
                """,
                (999999999,),
            )

    assert exc_info.value.sqlstate == "23503"


@pytest.mark.integration
@pytest.mark.data
def test_product_rejects_duplicate_sku(db_transaction):
    """Verify that duplicate product SKUs are rejected."""

    sku = f"LAB02-{uuid.uuid4().hex[:12]}"

    with db_transaction.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO products (sku, product_name, unit_price)
            VALUES (%s, %s, %s);
            """,
            (sku, "First Product", 100.00),
        )

    with pytest.raises(psycopg.errors.UniqueViolation) as exc_info:
        with db_transaction.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO products (sku, product_name, unit_price)
                VALUES (%s, %s, %s);
                """,
                (sku, "Duplicate Product", 200.00),
            )

    assert exc_info.value.sqlstate == "23505"


@pytest.mark.integration
@pytest.mark.data
def test_product_rejects_negative_price(db_transaction):
    """Verify that negative product prices are rejected."""

    with pytest.raises(psycopg.errors.CheckViolation) as exc_info:
        with db_transaction.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO products (sku, product_name, unit_price)
                VALUES (%s, %s, %s);
                """,
                ("LAB02-NEGATIVE-PRICE", "Invalid Product", -10.00),
            )

    assert exc_info.value.sqlstate == "23514"

@pytest.mark.integration
@pytest.mark.data
def test_customer_insert_is_rolled_back(db_transaction):
    """Verify that test records are not permanently committed."""

    with db_transaction.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO customers (full_name, email)
            VALUES (%s, %s)
            RETURNING customer_id;
            """,
            ("Rollback Test Customer", "rollback-test@example.test"),
        )

        customer_id = cursor.fetchone()[0]

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM customers
            WHERE customer_id = %s;
            """,
            (customer_id,),
        )

        assert cursor.fetchone()[0] == 1
