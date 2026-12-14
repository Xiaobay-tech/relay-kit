"""Offline ledger regression cases. No root, live data, Xray or network access."""
import importlib.util
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class LedgerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        src = Path(__file__).resolve().parents[1] / "bin" / "traffic.py"
        spec = importlib.util.spec_from_file_location("ledger_under_test", src)
        mod = self.t = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.STATE = self.root / "state.json"
        mod.DB = self.root / "traffic.db"
        mod.MARK = self.root / "enabled"
        self.state = {"users": {"alice": {}, "bob": {}, "_selftest": {}}}
        mod.STATE.write_text(json.dumps(self.state))
        self.month = "2026-12"
        self.generation = "first"
        self.totals = {"uplink": 30, "downlink": 90}
        mod.now = lambda: self.month + "-01T00:00:01+08:00"
        mod.instance = lambda: self.generation
        mod.api = lambda *args: {"stat": [
            {"name": f"user>>>alice@reality>>>traffic>>>{key}", "value": str(value)}
            for key, value in self.totals.items()]}
        mod.initialize(self.state["users"])
        mod.change("quota", "alice", 100)

    def rows(self):
        with closing(self.t.connect()) as db:
            return self.t.rows(db, self.month)

    def test_overrun_and_strict_topup(self):
        t = self.t
        t.sample()
        t.sample()
        self.assertEqual(t.allowed(self.state), {"bob"})
        t.change("topup", "alice", 10)
        self.assertEqual(t.allowed(self.state), {"bob"})
        t.change("topup", "alice", 40)
        self.assertEqual(t.remaining(self.rows()["alice"]), 30)
        t.change("reset", "alice")
        row = self.rows()["alice"]
        self.assertEqual((row["up"], row["down"], t.remaining(row)), (30, 90, 150))

    def test_pause_and_month_boundary(self):
        t = self.t
        t.sample()
        t.change("disable", "bob")
        t.change("topup", "alice", 10)
        self.month = "2027-01"
        self.totals["uplink"] += 8
        t.sample()
        self.assertEqual(t.remaining(self.rows()["alice"]), 92)
        self.assertEqual(t.allowed(self.state), {"alice"})
        self.generation = "second"
        self.totals = {"uplink": 2, "downlink": 3}
        t.sample()
        t.sample()
        self.assertEqual(t.remaining(self.rows()["alice"]), 87)

    def test_deleted_account_and_stale_counters(self):
        t = self.t
        t.sample()
        del self.state["users"]["alice"]
        t.STATE.write_text(json.dumps(self.state))
        t.change("del", "alice")
        self.month = "2027-01"
        t.sample()
        self.assertEqual(set(self.rows()), {"bob"})
        self.month = "2026-12"
        self.assertEqual(self.rows()["alice"]["down"], 90)

    def test_backup_never_overwrites_existing_ledger(self):
        t = self.t
        t.sample()
        snapshot = self.root / "backup.db"
        t.export(snapshot)
        with self.assertRaises(t.Error):
            t.import_new(snapshot)
        t.DB = self.root / "new.db"
        t.MARK = self.root / "new.enabled"
        t.import_new(snapshot)
        self.assertEqual(self.rows()["alice"]["up"], 30)
        with closing(t.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM counters").fetchone()[0], 0)

    def test_units(self):
        self.assertEqual(self.t.amount("1.5G"), 1500000000)
        self.assertIsNone(self.t.amount("unlimited"))
        for value in ("0G", "-1T", "0.0001K", "unlimited"):
            with self.assertRaises(self.t.Error):
                self.t.amount(value, unlimited=False)


if __name__ == "__main__":
    unittest.main()
