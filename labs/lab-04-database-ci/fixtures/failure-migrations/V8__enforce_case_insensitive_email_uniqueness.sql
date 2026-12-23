-- V8: Enforce case-insensitive email uniqueness
-- Purpose: Prevent customer emails that differ only by case.
-- This migration is expected to fail while duplicate normalized
-- email values exist in the database.

CREATE UNIQUE INDEX uq_customers_email_lower
    ON customers (lower(email));
