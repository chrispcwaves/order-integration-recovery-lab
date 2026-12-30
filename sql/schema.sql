PRAGMA foreign_keys = ON;
CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    expected_cents INTEGER NOT NULL CHECK(expected_cents > 0),
    currency TEXT NOT NULL CHECK(currency = 'USD')
);
CREATE TABLE event_receipts (
    event_id TEXT PRIMARY KEY,
    payload_hash TEXT NOT NULL,
    order_id TEXT,
    outcome TEXT NOT NULL CHECK(outcome IN ('accepted', 'rejected')),
    reason TEXT NOT NULL
);
CREATE TABLE settlements (
    order_id TEXT PRIMARY KEY REFERENCES orders(order_id),
    event_id TEXT NOT NULL UNIQUE REFERENCES event_receipts(event_id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    currency TEXT NOT NULL CHECK(currency = 'USD')
);
CREATE TABLE attempts (
    attempt_id INTEGER PRIMARY KEY,
    phase TEXT NOT NULL,
    event_id TEXT,
    order_id TEXT,
    amount_cents INTEGER,
    outcome TEXT NOT NULL CHECK(outcome IN ('accepted', 'duplicate', 'rejected')),
    reason TEXT NOT NULL
);
CREATE INDEX attempts_phase ON attempts(phase, outcome);
CREATE INDEX attempts_order ON attempts(order_id, attempt_id);
CREATE VIEW reconciliation AS
SELECT o.order_id, o.expected_cents, s.amount_cents AS settled_cents,
       CASE WHEN s.order_id IS NULL THEN 'pending'
            WHEN s.amount_cents = o.expected_cents AND s.currency = o.currency
            THEN 'matched' ELSE 'mismatch' END AS status
FROM orders o LEFT JOIN settlements s USING(order_id);
