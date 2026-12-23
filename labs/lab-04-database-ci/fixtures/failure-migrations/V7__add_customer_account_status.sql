-- V7: Add customer account status
-- Purpose: Add account status with an allowed-value constraint
-- and an index for customer account status queries.

ALTER TABLE customers
    ADD COLUMN account_status VARCHAR(20) NOT NULL DEFAULT 'active';

ALTER TABLE customers
    ADD CONSTRAINT chk_customers_account_status
    CHECK (account_status IN ('active', 'inactive', 'suspended'));

CREATE INDEX idx_customers_account_status
    ON customers (account_status);
