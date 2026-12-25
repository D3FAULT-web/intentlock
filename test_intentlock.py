from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fixtures import APPROVAL as P, CASES, candidate
import ledger
import policy


class TestGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.l, self.w, self.old = [self.root/x for x in ("l", "w", "old")]
        ledger.initialize(self.l, self.w)
        self.assertEqual(self.go("install", "init", P), "INSTALLED")
        shutil.copy2(self.l, self.old)

    def go(self, op, key=None, data=None, name=P["id"]):
        return ledger.run(self.l, self.w, op, name, key, data)["result"]

    def check(self, key="a", raw=None, name=P["id"]):
        return self.go("check", key, candidate() if raw is None else raw, name)

    def test_labels(self):
        for label, ok, params in CASES:
            with self.subTest(label=label):
                raw = candidate(**params) if params is not None else b"psbt"
                self.assertEqual(policy.evaluate(raw, P) == "MATCH", ok)

    def test_shape(self):
        for i in [0, 7, 12, 49, 54, 63, 94, 122, 133, 158]:
            raw = bytearray(candidate())
            raw[i] ^= 1
            self.assertEqual(policy.evaluate(bytes(raw), P), "PROFILE")

    def test_policy(self):
        for delta in (dict(pay_sat=True), dict(index=-1), dict(change=P["payee"]), dict(x=1)):
            with self.assertRaises(ValueError):
                self.go("install", "bad", P | delta)
        with self.assertRaises(ValueError):
            policy.unique([("x", 1), ("x", 2)])
        with self.assertRaises(ValueError):
            self.check(raw=bytes(4097))
        with self.assertRaises(ValueError):
            self.check("../key")

    def test_denial(self):
        self.assertEqual(self.check("x", name="absent"), "NO_APPROVAL")
        self.assertEqual(self.check("bad", candidate(refund=7)), "CHANGE")
        self.assertEqual(self.check(), "MATCH")

    def test_alternate_approval(self):
        self.assertEqual(self.go("install", "b", P | dict(id="b"), "b"), "INSTALLED")
        self.assertEqual(self.check(), "MATCH")
        self.assertEqual(self.check("c", name="b"), "REUSED")

    def test_cancel_restore(self):
        self.assertEqual(self.go("revoke", "cancel"), "CANCELLED")
        shutil.copy2(self.old, self.l)
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.check()
        self.assertEqual(self.go("recover"), "SYNCED")
        self.assertEqual(self.go("install", "again", P), "EXISTS")
        self.assertEqual(self.check(), "REVOKED")

    def test_request_binding(self):
        self.assertEqual(self.check(), "MATCH")
        self.assertEqual(self.check(), "DUPLICATE")
        with self.assertRaisesRegex(ValueError, "CONFLICT"):
            self.check(raw=candidate(pay=1))
        self.assertEqual(self.go("revoke", "cancel"), "REUSED")
        self.assertEqual(ledger.run(self.l, self.w, "audit")["seq"], 3)

    def test_one_winner(self):
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(self.check, map(str, range(16))))
        self.assertEqual(results.count("MATCH"), 1)
        self.assertEqual(results.count("REUSED"), 15)

    def test_two_replicas(self):
        def compete(path):
            try:
                return ledger.run(path, self.w, "check", P["id"], path.name, candidate())["result"]
            except ValueError as error:
                return str(error)
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(compete, [self.l, self.old]), ["MATCH", "STALE"])

    def test_fail_before_commit(self):
        with ledger.transaction(self.l) as db:
            db.execute("CREATE TRIGGER fault BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'lab'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.check()
        self.assertEqual(ledger.run(self.l, self.w, "audit")["seq"], 1)

    def test_crash_between_commits(self):
        child = """
import os, sys, ledger, fixtures
from contextlib import contextmanager
from pathlib import Path
original = ledger.transaction
@contextmanager
def crash(path):
    with original(path) as db:
        yield db
    if path.name == 'w':
        os._exit(73)
ledger.transaction = crash
ledger.run(Path(sys.argv[1]), Path(sys.argv[2]), 'check', 'batch12', 'a', fixtures.candidate())
"""
        cp = subprocess.run([sys.executable, "-c", child, self.l, self.w], capture_output=True)
        self.assertEqual(cp.returncode, 73, cp.stderr)
        self.assertFalse(cp.stdout)
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.check()
        for gap in (1, 0):
            self.assertEqual(ledger.run(self.l, self.w, "recover")["restored"], gap)
        self.assertEqual(self.check(), "DUPLICATE")
        self.assertEqual(self.check("new"), "REUSED")

    def test_recovery_write_skipped(self):
        self.check()
        shutil.copy2(self.old, self.l)
        with ledger.transaction(self.l) as db:
            db.execute("CREATE TRIGGER skip BEFORE INSERT ON events BEGIN SELECT RAISE(IGNORE); END")
        with self.assertRaisesRegex(ValueError, "WRITE_FAILED"):
            self.go("recover")

    def test_authority_behind(self):
        shutil.copy2(self.w, self.old)
        self.check()
        shutil.copy2(self.old, self.w)
        with self.assertRaisesRegex(ValueError, "DIVERGED"):
            self.go("recover")

    def test_diverged(self):
        with ledger.transaction(self.l) as db:
            db.execute("UPDATE events SET body='{}'")
        with self.assertRaisesRegex(ValueError, "DIVERGED"):
            self.go("recover")

    def test_authority_corrupt(self):
        with ledger.transaction(self.w) as db:
            db.execute("UPDATE events SET tip='0'")
        with self.assertRaisesRegex(ValueError, "CHAIN"):
            self.check()

    def test_lineage_and_role(self):
        other = self.root/"other"
        ledger.initialize(self.root/"second", other)
        with self.assertRaisesRegex(ValueError, "LINEAGE"):
            ledger.run(self.l, other, "recover")
        with self.assertRaisesRegex(ValueError, "ROLE"):
            ledger.run(self.w, self.l, "recover")
        with self.assertRaisesRegex(ValueError, "ALIAS"):
            ledger.run(self.l, self.l, "check")
        with self.assertRaisesRegex(ValueError, "EXISTS"):
            ledger.initialize(self.l, self.w)

    def test_permissions_and_missing(self):
        self.w.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "UNSAFE_PATH"):
            self.check()
        self.w.unlink()
        with self.assertRaises(FileNotFoundError):
            self.check()
        self.assertFalse(self.w.exists())

    def test_capacity(self):
        with patch.object(ledger, "MAX_EVENTS", 1):
            with self.assertRaisesRegex(ValueError, "CAPACITY"):
                self.check()
            self.assertEqual(self.go("audit"), "VERIFIED")

    def test_cli(self):
        subprocess.run([sys.executable, "demo.py"], capture_output=True, check=True)

    def test_joint_rollback_known_limit(self):
        old_w = self.root/"oldw"
        shutil.copy2(self.w, old_w)
        self.assertEqual(self.check(), "MATCH")
        shutil.copy2(self.old, self.l)
        shutil.copy2(old_w, self.w)
        self.assertEqual(self.check("again"), "MATCH")
