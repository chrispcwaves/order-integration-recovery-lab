"""Deterministic synthetic order and settlement events; no real payments."""
from pathlib import Path
import csv
import json

def event(n, kind="base", amount=None, order_id=None, event_id=None):
    return {"event_id": event_id or f"{kind}-{n:04d}",
            "order_id": order_id or f"ORD-{n:04d}",
            "amount_cents": cents(n) if amount is None else amount,
            "currency": "USD", "event_type": "settlement"}

def cents(n):
    return 1800 + (n * 1379 % 22800)

def fixture():
    orders = [{"order_id": f"ORD-{n:04d}", "expected_cents": cents(n), "currency": "USD"}
              for n in range(1, 121)]
    clean = [event(n) for n in range(1, 101)]
    duplicates = [dict(e) for e in clean[:5]]
    wrong_amount = [event(n, "bad-amount", cents(n)+250) for n in range(111, 117)]
    malformed = [event(n, "invalid", -100) for n in range(117, 121)]
    conflicts = [dict(clean[n], amount_cents=clean[n]["amount_cents"]+100) for n in range(5, 9)]
    unknown = [event(n, "unknown", order_id=f"UNKNOWN-{n:04d}") for n in range(121, 124)]
    second_settlement = [event(n, "second") for n in range(10, 14)]
    initial = clean + duplicates + wrong_amount + malformed + conflicts + unknown + second_settlement
    recovery = [event(n, "recovered") for n in range(101, 121)]
    return orders, initial, recovery, clean + duplicates

def write_fixtures(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    orders, initial, recovery, _ = fixture()
    with (directory / "orders.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["order_id", "expected_cents", "currency"])
        writer.writeheader()
        writer.writerows(orders)
    for name, events in [("initial.jsonl", initial), ("recovery.jsonl", recovery)]:
        (directory / name).write_text(
            "".join(json.dumps(event, sort_keys=True) + "\n" for event in events), encoding="utf-8")

def load_fixtures(directory):
    directory = Path(directory)
    with (directory / "orders.csv").open(newline="", encoding="utf-8") as file:
        orders = [dict(row, expected_cents=int(row["expected_cents"])) for row in csv.DictReader(file)]
    def read(name):
        return [json.loads(line) for line in (directory / name).read_text(encoding="utf-8").splitlines() if line]
    return orders, read("initial.jsonl"), read("recovery.jsonl")
