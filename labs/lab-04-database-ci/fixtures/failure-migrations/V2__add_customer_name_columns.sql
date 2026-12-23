-- V2: Expand customer name schema
-- Purpose: Introduce replacement columns without breaking
-- applications that still depend on full_name.

ALTER TABLE customers
    ADD COLUMN first_name VARCHAR(100);

ALTER TABLE customers
    ADD COLUMN last_name VARCHAR(100);

-- Intentionally nullable.
-- Existing application versions still write full_name.
