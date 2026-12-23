-- V5: Allow new application writes
-- Purpose: Retain full_name for bridge compatibility while
-- allowing new application versions to write only the
-- replacement name columns.

ALTER TABLE customers
    ALTER COLUMN full_name DROP NOT NULL;
