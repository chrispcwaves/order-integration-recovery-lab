# Validation

## Completed in the packaging environment

- Python unittest: 12 tests passed, covering deterministic fixtures, idempotency, conflicts, input validation, correctable mismatches, database uniqueness, atomic rollback, concurrent redelivery, incident/recovery/replay, legacy defect reproduction, and sample report/dashboard reproducibility.
- Node.js: dashboard script passed logic and DOM-mock tests for stage switching, searching, filters, pagination, and empty states.
- End-to-end Python execution: created a new SQLite database and a reproducible report with 126 initial, 20 recovery, and 146 replay attempts.

The browser script was exercised using a DOM test harness. A real Chromium render could not be performed because the packaging environment's installed Chromium launcher points to a missing binary. Open the HTML locally to verify the visual display and interactions before publishing. GitHub Actions is included but must run after upload to verify its hosted workflow.

## Reproduce locally

```sh
python3 -m unittest discover -s tests -v
node tests/test_dashboard.cjs
python3 run_lab.py --output runtime/verification
cmp runtime/verification/index.html index.html
cmp runtime/verification/report.json data/report.json
open runtime/verification/index.html
```

A successful `cmp` produces no output. Use a fresh directory for later runs.

No actual payment service, cloud resources, or production data were used.
