ALTER TABLE orders
ADD COLUMN status VARCHAR(30)
NOT NULL DEFAULT 'PENDING';

ALTER TABLE orders
ADD CONSTRAINT chk_orders_status
CHECK (
    status IN (
        'PENDING',
        'PROCESSING',
        'COMPLETED',
        'CANCELLED'
    )
);