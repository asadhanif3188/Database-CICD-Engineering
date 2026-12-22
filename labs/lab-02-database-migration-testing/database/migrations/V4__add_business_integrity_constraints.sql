-- V4: Add business integrity constraints.

-- Product catalogue integrity.
ALTER TABLE products
    ADD CONSTRAINT uq_products_sku UNIQUE (sku),
    ADD CONSTRAINT chk_products_unit_price
        CHECK (unit_price >= 0),
    ADD CONSTRAINT chk_products_stock_quantity
        CHECK (stock_quantity >= 0),
    ADD CONSTRAINT chk_products_reorder_threshold
        CHECK (reorder_threshold >= 0);

-- Order item integrity.
ALTER TABLE order_items
    ADD CONSTRAINT chk_order_items_quantity
        CHECK (quantity > 0),
    ADD CONSTRAINT chk_order_items_unit_price
        CHECK (unit_price >= 0);

-- Order status integrity.
ALTER TABLE orders
    ADD CONSTRAINT chk_orders_status
        CHECK (
            order_status IN (
                'PENDING',
                'CONFIRMED',
                'SHIPPED',
                'DELIVERED',
                'CANCELLED'
            )
        );