-- V4: Enforce customer name requirements
-- Purpose: Require the replacement name columns to be populated.
-- Prerequisite: All old application writers must be retired,
-- and all existing customer records must be reconciled.

ALTER TABLE customers
    ALTER COLUMN first_name SET NOT NULL;

ALTER TABLE customers
    ALTER COLUMN last_name SET NOT NULL;
