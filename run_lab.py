#!/usr/bin/env python3
"""Reproduce a duplicate-delivery bug, ingest synthetic incidents, reconcile and replay."""
import argparse
import json
from pathlib import Path
from lab.fixtures import fixture, load_fixtures, write_fixtures
from lab.engine import initialize, process, snapshot
from lab.regression import exact_duplicate_reproduction

ROOT = Path(__file__).resolve().parent

def run(directory, database):
    orders, initial, recovery = load_fixtures(directory)
    # Isolate exactly the valid initial deliveries for the independent legacy
    # reproduction. Conflicting payloads and other exceptions are excluded.
    expected = {r["order_id"]: r["expected_cents"] for r in orders}
    valid_base = [e for e in initial if e["event_id"].startswith("base-")
                  and e["amount_cents"] == expected.get(e["order_id"])]
    regression = exact_duplicate_reproduction(valid_base)
    conn = initialize(database, orders)
    try:
        process(conn, "initial", initial)
        first = snapshot(conn, "initial")
        process(conn, "recovery", recovery)
        second = snapshot(conn, "recovery")
        process(conn, "replay", initial + recovery)
        third = snapshot(conn, "replay")
        regression["guarded_cents"] = first["settled_cents"]
        regression["passed"] = (regression["guarded_cents"] == regression["expected_cents"]
                                and regression["legacy_cents"] > regression["guarded_cents"])
        return {"schema_version": 1, "dataset": "Synthetic order settlements",
                "regression": regression, "phases": [first, second, third]}
    finally:
        conn.close()

def build_dashboard(report, template, output):
    serialized = json.dumps(report, separators=(",", ":"), ensure_ascii=True).replace("<", "\\u003c")
    text = Path(template).read_text(encoding="utf-8")
    assert text.count("__REPORT_JSON__") == 1
    Path(output).write_text(text.replace("__REPORT_JSON__", serialized), encoding="utf-8")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", default="runtime", help="Directory for fresh report, SQL database and replay HTML")
    p.add_argument("--generate-fixtures", action="store_true", help="Regenerate the committed deterministic dataset")
    a = p.parse_args()
    if a.generate_fixtures:
        write_fixtures(ROOT / "data")
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    database = out / "reconciliation.db"
    if database.exists():
        p.error(f"{database} already exists. Use a new --output directory to preserve the previous audit.")
    report = run(ROOT/"data", str(database))
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    build_dashboard(report, ROOT/"dashboard.template.html", out/"index.html")
    for phase in report["phases"]:
        print(f"{phase['phase']:8s} attempts={phase['attempt_count']:3d} accepted={phase['counts']['accepted']:3d} "
              f"duplicate={phase['counts']['duplicate']:3d} rejected={phase['counts']['rejected']:3d} "
              f"matched={phase['matched']}/{phase['orders_total']} gap=${phase['gap_cents']/100:,.2f}")
    print("Regression:", "PASS" if report["regression"]["passed"] else "FAIL")
    print(f"Report and dashboard: {out.resolve()}")
    if not report["regression"]["passed"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
