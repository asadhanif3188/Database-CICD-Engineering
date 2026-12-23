-- V3: Backfill customer name columns
-- Purpose: Transform existing full_name values into first_name
-- and last_name while preserving the original full_name column.

WITH normalized_names AS (
    SELECT
        customer_id,
        regexp_replace(
            btrim(full_name),
            '[[:space:]]+',
            ' ',
            'g'
        ) AS normalized_name
    FROM customers
),
parsed_names AS (
    SELECT
        customer_id,
        normalized_name,
        split_part(normalized_name, ' ', 1) AS first_name,
        CASE
            WHEN position(' ' IN normalized_name) > 0
            THEN substring(
                normalized_name
                FROM position(' ' IN normalized_name) + 1
            )
            ELSE ''
        END AS last_name
    FROM normalized_names
)
UPDATE customers AS c
SET
    first_name = p.first_name,
    last_name = p.last_name
FROM parsed_names AS p
WHERE c.customer_id = p.customer_id;

