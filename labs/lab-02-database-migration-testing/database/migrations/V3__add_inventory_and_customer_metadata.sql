-- V3: Add inventory management and customer metadata.

ALTER TABLE products
    ADD COLUMN stock_quantity INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN reorder_threshold INTEGER NOT NULL DEFAULT 5;

ALTER TABLE customers
    ADD COLUMN phone_number VARCHAR(30),
    ADD COLUMN loyalty_tier VARCHAR(20) NOT NULL DEFAULT 'STANDARD';