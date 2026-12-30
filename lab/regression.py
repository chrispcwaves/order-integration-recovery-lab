"""A small, isolated reproduction of the pre-fix duplicate-delivery defect."""

def legacy_total(events):
    # Deliberately faulty: assumes each delivery is a new financial record.
    # Never used by the real ingestion path.
    return sum(event["amount_cents"] for event in events)

def exact_duplicate_reproduction(events):
    """Use only valid events plus exact retransmissions for a controlled comparison."""
    unique = {event["event_id"]: event for event in events}
    if any(event != unique[event["event_id"]] for event in events):
        raise ValueError("This reproduction accepts only exact duplicates")
    expected = sum(event["amount_cents"] for event in unique.values())
    legacy = legacy_total(events)
    return {"deliveries": len(events), "unique_events": len(unique),
            "legacy_cents": legacy, "expected_cents": expected,
            "overstatement_cents": legacy-expected}
