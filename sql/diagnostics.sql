-- Read-only incident analysis. Run with sqlite3 runtime/reconciliation.db < sql/diagnostics.sql
.headers on
.mode column
SELECT phase, outcome, reason, COUNT(*) AS deliveries
FROM attempts GROUP BY phase, outcome, reason ORDER BY MIN(attempt_id);

SELECT status, COUNT(*) AS orders, SUM(expected_cents) AS expected_cents,
       SUM(COALESCE(settled_cents,0)) AS settled_cents
FROM reconciliation GROUP BY status;

-- Inspect rejected deliveries and the later recovery for a single order.
SELECT attempt_id, phase, event_id, amount_cents, outcome, reason
FROM attempts WHERE order_id='ORD-0111' ORDER BY attempt_id;

-- Both integrity checks should be zero.
SELECT COUNT(*) AS duplicate_settlement_keys FROM (
  SELECT order_id FROM settlements GROUP BY order_id HAVING COUNT(*)>1
);
SELECT COUNT(*) AS mismatched_settlements FROM reconciliation WHERE status='mismatch';
