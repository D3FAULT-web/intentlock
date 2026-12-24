from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from fixtures import APPROVAL, CASES, candidate
import intentlock as gate


class TestReview(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name)/"local.db"
        gate.initialize(self.db)
        gate.install(self.db,APPROVAL)

    def check(self, data, name="batch12"):
        return gate.review(self.db,name,data)["result"]

    def test_labeled_cases(self):
        for name,expected,kw in CASES:
            with self.subTest(case=name):
                raw = candidate(**kw) if kw is not None else b"psbt"
                self.assertEqual(gate.evaluate(raw,APPROVAL)=="MATCH",expected)

    def test_denial_cannot_consume(self):
        self.assertEqual(self.check(candidate(payee=9)),"RECIPIENT")
        self.assertEqual(self.check(candidate()),"MATCH")
        self.assertEqual(self.check(candidate()),"REUSED")

    def test_reused_input(self):
        gate.install(self.db,{**APPROVAL,"id":"other"})
        self.assertEqual(self.check(candidate()),"MATCH")
        self.assertEqual(self.check(candidate(),"other"),"REUSED")

    def test_no_approval_or_oversized(self):
        self.assertEqual(self.check(candidate(),"other"),"NO_APPROVAL")
        with self.assertRaises(ValueError):
            self.check(bytes(gate.LIMIT+1))

    def test_trusted_input_validation(self):
        for bad in ({"pay_sat":True},{"fee_cap":-1},{"source":APPROVAL["payee"]},{"extra":42}):
            with self.assertRaises(ValueError):
                gate.install(self.db,{**APPROVAL,**bad})
        with self.assertRaises(ValueError):
            gate.unique([("a",1),("a",1)])
        with self.assertRaises(FileExistsError):
            gate.initialize(self.db)

    def test_concurrent_reviews(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(self.check,[candidate()]*16))
        self.assertEqual(results.count("MATCH"),1)
        self.assertEqual(results.count("REUSED"),15)
        with gate.connect(self.db) as con:
            self.assertEqual(len(gate.history(con)[0]),16)

    def test_rollback_after_spend_before_audit(self):
        with gate.connect(self.db) as con:
            con.execute("CREATE TRIGGER inject BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT,'lab'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.check(candidate())
        with gate.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM spent").fetchone()[0],0)
            self.assertEqual(len(gate.history(con)[0]),0)
            con.execute("DROP TRIGGER inject")
        self.assertEqual(self.check(candidate()),"MATCH")

    def test_corrupt_history_stops_review(self):
        self.check(candidate(payee=9))
        with gate.connect(self.db) as con:
            con.execute("UPDATE audit SET body='{}'")
        with self.assertRaises(ValueError):
            self.check(candidate())

    def test_cli(self):
        data = self.db.with_suffix(".psbt")
        data.write_bytes(candidate())
        cmd = [sys.executable,"intentlock.py","--db",str(self.db)]
        for code in [0,1]:
            cp = subprocess.run(cmd+["check","batch12",str(data)],capture_output=True)
            self.assertEqual(cp.returncode,code,cp.stderr)
            self.assertIn("chain_tip",json.loads(cp.stdout))
        self.assertEqual(len(json.loads(subprocess.check_output(cmd+["audit"]))["events"]),2)
        data.write_bytes(bytes(gate.LIMIT+1))
        cp = subprocess.run(cmd+["check","batch12",str(data)],capture_output=True)
        self.assertEqual(cp.returncode,2)
