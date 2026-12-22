import pytest


@pytest.mark.integration
@pytest.mark.schema
def test_expected_application_tables_exist(db_connection):
    """Verify that all application tables were created."""

    expected_tables = {
        "customers",
        "products",
        "orders",
        "order_items",
    }

    with db_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_type = 'BASE TABLE'
              AND table_name != 'flyway_schema_history';
            """
        )

        actual_tables = {row[0] for row in cursor.fetchall()}

    assert actual_tables == expected_tables


@pytest.mark.integration
@pytest.mark.schema
def test_customer_columns_exist(db_connection):
    """Verify important customer columns."""

    expected_columns = {
        "customer_id",
        "full_name",
        "email",
        "created_at",
        "phone_number",
        "loyalty_tier",
    }

    with db_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'customers';
            """
        )

        actual_columns = {row[0] for row in cursor.fetchall()}

    assert expected_columns.issubset(actual_columns)


@pytest.mark.integration
@pytest.mark.schema
def test_business_constraints_exist(db_connection):
    """Verify important database constraints."""

    expected_constraints = {
        "uq_customers_email",
        "uq_products_sku",
        "chk_products_unit_price",
        "chk_products_stock_quantity",
        "chk_order_items_quantity",
        "chk_orders_status",
    }

    with db_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE connamespace = 'public'::regnamespace;
            """
        )

        actual_constraints = {row[0] for row in cursor.fetchall()}

    assert expected_constraints.issubset(actual_constraints)