-- V1: Initial customer schema
-- Purpose: Establish the original customer data model.

CREATE TABLE customers (
    customer_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR(200) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Representative customer records for future migration experiments.

INSERT INTO customers (full_name, email)
VALUES
    ('Asad Hanif', 'asad.hanif@example.test'),
    ('Muhammad Asad Hanif', 'muhammad.asad@example.test'),
    ('Ali Raza', 'ali.raza@example.test'),
    ('Madonna', 'madonna@example.test'),
    ('  Ali  Raza  ', 'ali.whitespace@example.test');
