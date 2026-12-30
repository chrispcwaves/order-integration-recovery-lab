"""Idempotent order-settlement ingestion with per-event transactional audit."""
import hashlib
import json
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"

def initialize(database, orders):
    # Caller selects a fresh database. Never implicitly destroys existing data.
    conn = sqlite3.connect(database)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        with conn:
            conn.executemany("INSERT INTO orders VALUES (:order_id,:expected_cents,:currency)", orders)
    except Exception:
        conn.close()
        raise
    return conn

def valid_id(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 128

def fingerprint(event):
    canonical = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()

def ingest(conn, phase, event):
    # Serialize competing writers before checking the ledger. A crash rolls back
    # both the receipt and settlement; accepted rows cannot be partially posted.
    event = event if isinstance(event, dict) else {}
    event_id = event.get("event_id")
    order_id = event.get("order_id")
    amount = event.get("amount_cents")
    digest = fingerprint(event)
    key = event_id if valid_id(event_id) else None
    order = order_id if valid_id(order_id) else None
    numeric_amount = amount if type(amount) is int and -(2**63) <= amount < 2**63 else None
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute("SELECT * FROM event_receipts WHERE event_id=?", (key,)).fetchone() if key else None
        if not key:
            outcome, reason = "rejected", "invalid_event_id"
        elif previous:
            if previous["payload_hash"] == digest:
                outcome, reason = "duplicate", "exact_redelivery"
            else:
                outcome, reason = "rejected", "event_id_conflict"
        else:
            expected = conn.execute("SELECT * FROM orders WHERE order_id=?", (order,)).fetchone()
            if not order or numeric_amount is None or numeric_amount <= 0:
                outcome, reason = "rejected", "invalid_payload"
            elif event.get("event_type") != "settlement" or event.get("currency") != "USD":
                outcome, reason = "rejected", "invalid_payload"
            elif expected is None:
                outcome, reason = "rejected", "unknown_order"
            elif numeric_amount != expected["expected_cents"]:
                outcome, reason = "rejected", "amount_mismatch"
            elif conn.execute("SELECT 1 FROM settlements WHERE order_id=?", (order,)).fetchone():
                outcome, reason = "rejected", "already_settled"
            else:
                outcome, reason = "accepted", "posted"
            conn.execute("INSERT INTO event_receipts VALUES (?,?,?,?,?)",
                         (key, digest, order, outcome, reason))
            if outcome == "accepted":
                conn.execute("INSERT INTO settlements VALUES (?,?,?,?)",
                             (order, key, numeric_amount, event["currency"]))
        conn.execute("INSERT INTO attempts(phase,event_id,order_id,amount_cents,outcome,reason) VALUES (?,?,?,?,?,?)",
                     (phase, key, order, numeric_amount, outcome, reason))
    return outcome, reason

def process(conn, phase, events):
    for event in events:
        ingest(conn, phase, event)

def snapshot(conn, phase):
    attempts = [dict(row) for row in conn.execute(
        "SELECT event_id,order_id,amount_cents,outcome,reason FROM attempts WHERE phase=? ORDER BY attempt_id", (phase,))]
    orders = [dict(row) for row in conn.execute("SELECT * FROM reconciliation ORDER BY order_id")]
    counts = {name: sum(a["outcome"] == name for a in attempts) for name in ("accepted","duplicate","rejected")}
    reasons = {}
    for a in attempts:
        reasons[a["reason"]] = reasons.get(a["reason"], 0) + 1
    expected_cents = sum(row["expected_cents"] for row in orders)
    settled_cents = sum(row["settled_cents"] or 0 for row in orders)
    matched = sum(row["status"] == "matched" for row in orders)
    pending = sum(row["status"] == "pending" for row in orders)
    mismatch = sum(row["status"] == "mismatch" for row in orders)
    return {
        "phase": phase, "attempt_count": len(attempts), "counts": counts,
        "reasons": reasons, "orders_total": len(orders), "matched": matched,
        "pending": pending, "mismatch": mismatch, "expected_cents": expected_cents,
        "settled_cents": settled_cents, "gap_cents": expected_cents-settled_cents,
        "orders": orders, "attempts": attempts,
    }
