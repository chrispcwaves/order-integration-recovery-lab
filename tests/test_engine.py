import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from lab.engine import initialize, ingest, process, snapshot
from lab.fixtures import fixture, load_fixtures, event, cents
from lab.regression import exact_duplicate_reproduction
from run_lab import run, build_dashboard

ROOT = Path(__file__).resolve().parents[1]

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.orders, self.initial, self.recovery, self.legacy = fixture()
        self.conn = initialize(":memory:", self.orders)

    def tearDown(self):
        self.conn.close()

    def test_exact_redelivery_is_idempotent(self):
        payload = event(1)
        self.assertEqual(ingest(self.conn, "test", payload), ("accepted", "posted"))
        self.assertEqual(ingest(self.conn, "test", dict(payload)), ("duplicate", "exact_redelivery"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM settlements").fetchone()[0], 1)

    def test_same_id_with_different_payload_is_quarantined(self):
        payload = event(1)
        ingest(self.conn, "test", payload)
        changed = dict(payload, amount_cents=payload["amount_cents"]+1)
        self.assertEqual(ingest(self.conn, "test", changed), ("rejected", "event_id_conflict"))
        self.assertEqual(self.conn.execute("SELECT amount_cents FROM settlements").fetchone()[0], cents(1))

    def test_second_event_for_same_order_rejected(self):
        ingest(self.conn, "test", event(1))
        self.assertEqual(ingest(self.conn, "test", event(1, "other")), ("rejected", "already_settled"))

    def test_mismatch_then_corrected_event(self):
        self.assertEqual(ingest(self.conn, "test", event(1,"bad",cents(1)+100)), ("rejected","amount_mismatch"))
        self.assertEqual(ingest(self.conn, "test", event(1,"fixed")), ("accepted","posted"))
        self.assertEqual(snapshot(self.conn,"test")["matched"],1)

    def test_bad_payloads_and_unknown_orders(self):
        for i, bad in enumerate([True, 2.5, -1, "1000", 2**80, None],1):
            payload = dict(event(i), amount_cents=bad)
            self.assertEqual(ingest(self.conn,"test",payload),("rejected","invalid_payload"))
        self.assertEqual(ingest(self.conn,"test",dict(event(20),event_id=None)),("rejected","invalid_event_id"))
        self.assertEqual(ingest(self.conn,"test",dict(event(20),currency="EUR")),("rejected","invalid_payload"))
        self.assertEqual(ingest(self.conn,"test",event(200)),("rejected","unknown_order"))
        self.assertEqual(snapshot(self.conn,"test")["matched"],0)

    def test_transaction_rolls_back_receipt_when_settlement_fails(self):
        self.conn.execute("CREATE TRIGGER fault BEFORE INSERT ON settlements BEGIN SELECT RAISE(ABORT, 'simulated fault'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            ingest(self.conn,"test",event(1))
        for table in ("settlements","event_receipts","attempts"):
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],0)
        self.conn.execute("DROP TRIGGER fault")
        self.assertEqual(ingest(self.conn,"test",event(1)),("accepted","posted"))

    def test_database_constraints_and_duplicate_order(self):
        ingest(self.conn,"test",event(1))
        with self.assertRaises(sqlite3.IntegrityError), self.conn:
            self.conn.execute("INSERT INTO settlements VALUES (?,?,?,?)",("ORD-0001","base-0001",1,"USD"))

    def test_full_incident_recovery_replay(self):
        process(self.conn,"initial",self.initial)
        first=snapshot(self.conn,"initial")
        self.assertEqual(first["counts"],{"accepted":100,"duplicate":5,"rejected":21})
        self.assertEqual((first["matched"], first["pending"], first["mismatch"]),(100,20,0))
        process(self.conn,"recovery",self.recovery)
        recovery=snapshot(self.conn,"recovery")
        self.assertEqual((recovery["counts"]["accepted"],recovery["matched"],recovery["gap_cents"]),(20,120,0))
        before=[tuple(r) for r in self.conn.execute("SELECT * FROM settlements ORDER BY order_id")]
        process(self.conn,"replay",self.initial+self.recovery)
        self.assertEqual(snapshot(self.conn,"replay")["counts"],{"accepted":0,"duplicate":142,"rejected":4})
        self.assertEqual(before,[tuple(r) for r in self.conn.execute("SELECT * FROM settlements ORDER BY order_id")])

    def test_legacy_bug_is_real_and_fixed(self):
        result=exact_duplicate_reproduction(self.legacy)
        self.assertEqual(result["deliveries"],105)
        self.assertEqual(result["unique_events"],100)
        self.assertGreater(result["overstatement_cents"],0)
        process(self.conn,"test",self.legacy)
        self.assertEqual(snapshot(self.conn,"test")["settled_cents"],result["expected_cents"])

    def test_concurrent_redelivery_posts_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/"concurrent.db")
            initialize(path,self.orders).close()
            barrier=threading.Barrier(2,timeout=5)
            results=[]
            errors=[]
            def worker():
                conn=sqlite3.connect(path,timeout=5)
                conn.row_factory=sqlite3.Row
                conn.execute("PRAGMA foreign_keys=ON")
                try:
                    barrier.wait()
                    results.append(ingest(conn,"concurrent",event(1)))
                except Exception as e:
                    errors.append(e)
                finally:
                    conn.close()
            threads=[threading.Thread(target=worker) for _ in range(2)]
            for thread in threads: thread.start()
            for thread in threads: thread.join(8)
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertFalse(errors)
            self.assertCountEqual(results,[("accepted","posted"),("duplicate","exact_redelivery")])
            with sqlite3.connect(path) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM settlements").fetchone()[0],1)

class ArtifactTests(unittest.TestCase):
    def test_fixtures_match_generator(self):
        self.assertEqual(load_fixtures(ROOT/"data"),fixture()[:3])

    def test_sample_report_and_dashboard_are_reproducible(self):
        report=run(ROOT/"data",":memory:")
        self.assertEqual(report,json.loads((ROOT/"data"/"report.json").read_text()))
        self.assertTrue(report["regression"]["passed"])
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/"index.html"
            build_dashboard(report,ROOT/"dashboard.template.html",output)
            self.assertEqual(output.read_bytes(),(ROOT/"index.html").read_bytes())

if __name__=="__main__":
    unittest.main()
