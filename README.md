# Order Integration Recovery Lab

A local software and data integration troubleshooting exercise. Reproduce an intentionally introduced duplicate-delivery defect, build a transactional settlement ingestion pipeline, investigate malformed or conflicting records, reconcile orders, and verify recovery with automated regression tests.

All orders and settlement amounts are synthetic. This project neither connects to a payment processor nor makes or refunds payments. No cloud account, Docker, external API, or paid hosting is required.

## Interactive demo

Open [index.html](index.html) directly in a browser, or publish it via GitHub Pages. Switch between the **Initial incident**, **Recovery**, and **Replay verification** stages. Filter and search delivery exceptions and individual order reconciliation records. The dashboard embeds a deterministic report produced by the Python/SQLite pipeline; it does not use a live production database.

## Local quick start

Requires Python 3.10+; all Python dependencies are from the standard library. Node.js is optional for the JavaScript logic test.

```sh
python3 -m unittest discover -s tests -v
python3 run_lab.py
open runtime/index.html
```

This creates a new SQLite database, report JSON, and dashboard in the gitignored `runtime/` directory. On subsequent runs choose a new output directory rather than overwriting the audit trail:

```sh
python3 run_lab.py --output runtime/second-run
open runtime/second-run/index.html
node tests/test_dashboard.cjs
```

To inspect the actual SQL records (if the SQLite CLI is installed):

```sh
sqlite3 runtime/reconciliation.db < sql/diagnostics.sql
```

The SQLite CLI is optional. The Python engine uses the standard-library SQLite client.

## Architecture

```mermaid
flowchart LR
  A[Orders CSV] --> E[Python ingestion engine]
  B[Initial JSONL deliveries] --> E
  C[Recovery JSONL deliveries] --> E
  E --> D[(SQLite transaction)]
  D --> R[Event receipt ledger]
  D --> S[One settlement per order]
  D --> T[Delivery audit]
  S --> Q[SQL reconciliation view]
  R --> Q
  T --> P[JSON report]
  Q --> P
  P --> H[Static interactive dashboard]
```

## Incident and verified recovery

| Stage | Attempts | Accepted | Exact redelivery | Rejected | Cumulative matched |
|---|---:|---:|---:|---:|---:|
| Initial incident | 126 | 100 | 5 | 21 | 100/120 |
| Corrected and missing records | 20 | 20 | 0 | 0 | 120/120 |
| Replay all deliveries | 146 | 0 | 142 | 4 | 120/120 |

The initial settlement gap was **$2,335.90** in synthetic order value. Recovery closed all 20 pending orders and reduced the gap to **$0.00**. Replay did not modify any posted settlement.

The 21 initial rejections are 6 incorrect amounts, 4 invalid payloads, 4 conflicting event IDs, 3 unknown orders, and 4 second settlement attempts. A rejected exact payload is also remembered: replaying an already-adjudicated rejection is classified as an exact redelivery, not a new rejection. Four conflicting payloads stay rejected because they reuse event IDs with changed content.

### Regression: duplicate-delivery overstatement

A deliberately faulty, isolated legacy function sums delivery amounts as though every delivery were unique. It is **not** used in the guarded ingestion path.

| Metric | Before: legacy logic | After: guarded engine |
|---|---:|---:|
| Input deliveries | 105 | 105 |
| Unique valid events | 100 | 100 |
| Recorded synthetic settlement value | $13,596.35 | $13,299.50 |

The guarded implementation eliminates **$296.85** of duplicate-delivery overstatement in this controlled reproduction.

### Design controls

- Integer cents instead of floating-point monetary values.
- Event ID + SHA-256 canonical payload fingerprint distinguishes exact redelivery from event-ID conflicts.
- Primary key on settlement order ID prevents a second settlement even when its event ID differs.
- Parameterized SQL, validation of types and amounts, and a foreign-key-constrained ledger.
- One transaction for receipt, settlement and audit; rollback tested with an injected database error.
- Serialized concurrent ingestion using `BEGIN IMMEDIATE`; two concurrent copies of one event result in one posting.
- A correction is a new event ID linked through the same order ID. Existing receipts are never overwritten.

## Troubleshooting walkthrough

See [the incident runbook](docs/incident-runbook.md) for the investigation, queries, exception categories and recovery procedure, and [validation notes](docs/validation.md) for what was exercised.

## Repository structure

| Path | Purpose |
|---|---|
| lab/engine.py | Transactional ingestion and audit reporting |
| lab/fixtures.py | Deterministic synthetic dataset |
| lab/regression.py | Isolated legacy duplicate-delivery reproduction |
| sql/schema.sql | Database constraints and reconciliation view |
| sql/diagnostics.sql | Troubleshooting queries |
| run_lab.py | End-to-end scenario runner and dashboard generator |
| data/ | Committed synthetic orders, deliveries, and generated report |
| index.html | Standalone interactive replay |
| tests/ | Python regression and JavaScript dashboard tests |
| .github/workflows/ci.yml | GitHub Actions test and reproducibility checks |

## Scope and limitations

This is a local, single-currency, single-settlement-per-order model; partial payments, refunds, chargebacks, real transaction processing, distributed queues, and external message brokers are out of scope. SQLite serializes writes; the concurrency test is not a distributed performance benchmark. Recovery inputs are controlled fixture records, not a claim of resolving a real production defect. The committed dashboard replays a recorded synthetic run rather than streaming live traffic.

## Local Validation and Dashboard Evidence

All 12 Python tests and JavaScript dashboard tests passed on macOS.

### Initial Incident
100 of 120 orders reconciled, with a simulated settlement gap of $2,335.90.

![Initial Incident](docs/screenshots/initial-incident.png)

### Successful Recovery
All 120 orders reconciled, reducing the simulated settlement gap to $0.00.

![Successful Recovery](docs/screenshots/successful-recovery.png)

### Replay Verification
Reprocessed 146 deliveries without creating any additional settlements.

![Replay Verification](docs/screenshots/replay-verification.png)

