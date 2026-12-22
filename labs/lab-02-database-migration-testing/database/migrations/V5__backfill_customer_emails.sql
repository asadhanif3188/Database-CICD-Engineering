-- V5: Backfill missing customer emails and enforce email integrity.

-- Generate deterministic placeholder emails for existing customers.
UPDATE customers
SET email = 'customer-' || customer_id || '@example.test'
WHERE email IS NULL;

-- Every customer must now have an email address.
ALTER TABLE customers
    ALTER COLUMN email SET NOT NULL;

-- Email addresses must be unique.
ALTER TABLE customers
    ADD CONSTRAINT uq_customers_email UNIQUE (email);