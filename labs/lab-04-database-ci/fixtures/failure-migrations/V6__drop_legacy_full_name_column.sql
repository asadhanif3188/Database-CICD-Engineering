-- V6: Drop legacy customer name column
-- Purpose: Complete the expand-and-contract migration.
-- Prerequisite: All old and bridge application instances
-- have been retired. Only the new application remains.

ALTER TABLE customers
    DROP COLUMN full_name;
