
-- V9: Backfill customer email domains
-- Purpose: Extract email domains into a dedicated column.
-- The migration must fail if any customer has an invalid
-- email address that produces a NULL domain.

ALTER TABLE customers
    ADD COLUMN email_domain VARCHAR(255);

UPDATE customers
SET email_domain = NULLIF(split_part(email, '@', 2), '');

ALTER TABLE customers
    ALTER COLUMN email_domain SET NOT NULL;
