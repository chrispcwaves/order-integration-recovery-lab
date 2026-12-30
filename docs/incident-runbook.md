# Incident runbook: settlement integration discrepancy

## 1. Recognize the incident

Expected: a unique, valid settlement for each of the 120 synthetic orders. Initial ingestion matches 100, with 20 pending. Separate the number of messages delivered from the number of settlement records posted: retries are not new financial records.

Run `python3 run_lab.py` from the project root to obtain the audit, database and replay. Use the initial phase in the dashboard to limit investigation to the initial incident.

## 2. Investigate the evidence

```sql
SELECT outcome, reason, COUNT(*) AS deliveries
FROM attempts
WHERE phase = 'initial'
GROUP BY outcome, reason;
```

| Reason | Interpretation | Response |
|---|---|---|
| exact_redelivery | Same event ID and same canonical content | Acknowledge but do not repost |
| event_id_conflict | Existing event ID with changed content | Quarantine; investigate upstream identity |
| amount_mismatch | Amount differs from source order | Obtain corrected data; issue new event ID |
| invalid_payload | Invalid amount, type, currency or event type | Correct the sender's record |
| unknown_order | No known source order | Investigate sender/reference; do not invent orders |
| already_settled | Different event ID for already-settled order | Reject second settlement; investigate upstream |

Review order ORD-0111 (one amount mismatch later corrected):

```sql
SELECT attempt_id, phase, event_id, amount_cents, outcome, reason
FROM attempts WHERE order_id = 'ORD-0111'
ORDER BY attempt_id;
```

Find missing and mismatched orders:

```sql
SELECT * FROM reconciliation WHERE status <> 'matched';
```

The last query returns no records after the full run; the dashboard stores intermediate reconciliation snapshots, so select the initial phase to see its 20 pending records.

## 3. Reproduce the defect separately

The legacy function in `lab/regression.py` sums 105 deliveries without deduplication, including 5 repeats. The resulting $13,596.35 total is $296.85 above the correct $13,299.50. Test the engineered fix with `test_legacy_bug_is_real_and_fixed`. This is an intentionally introduced defect, not a real historical production bug.

## 4. Recover without corrupting the ledger

Process the 20 corrected or newly available events with distinct IDs. Keep event receipts and audit records intact; do not delete history to force retries. Reconcile each order against the source amount.

Recovery must produce 120 matched orders, zero pending or mismatched orders, and zero aggregate gap.

## 5. Verify replay safety

Reprocess the original and recovery batches. Expected: no new settlements, 142 exact redeliveries, and 4 conflicting payloads rejected again. Verify that the settlement table is logically unchanged (the test compares ordered tuples of all settlement rows).

```sql
SELECT order_id, COUNT(*) AS n
FROM settlements
GROUP BY order_id HAVING n > 1;
```

Expected: zero rows. Verify integrity across the complete run:

```sql
SELECT status, COUNT(*) AS orders
FROM reconciliation GROUP BY status;

SELECT SUM(expected_cents) - SUM(COALESCE(settled_cents,0)) AS gap_cents
FROM reconciliation;
```

Expected: 120 matched orders, gap 0.

## 6. Document and close

Capture the initial and replay dashboards, preserve the generated report and test output, and note the synthetic nature of the scenario. In a real environment, evidence would be captured in the organization's incident management process, with customer data and transaction identifiers handled according to policy.
