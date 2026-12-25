from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import custody as c
from fixtures import APPROVAL as P, candidate
import ledger


class Custody(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pair = tuple(Path(tmp.name)/n for n in ("a", "b"))
        ledger.initialize(*self.pair)
        self.pos = c.position(ledger.run(*self.pair, "install", P["id"], "open", P))
        self.msg = dict(op="check", id=P["id"], request="job", cursor=self.pos,
                        hex=candidate().hex())

    def call(self, **kwargs):
        return c.exchange({**self.msg, **kwargs}, self.pair)

    def audit(self):
        return ledger.run(*self.pair, "audit")

    def test_desk_cannot_administer(self):
        for op in ("install", "revoke", "recover", "audit", "init"):
            self.assertEqual(self.call(op=op)["reason"], "OP")
        self.assertEqual(self.call(policy=P)["reason"], "FIELDS")
        self.assertEqual(self.audit()["seq"], 1)

    def test_cursor(self):
        for key, v, why in [("seq", 2, "AHEAD"), ("seq", True, "AHEAD"),
                            ("lineage", "other", "LINEAGE"), ("tip", "0"*64, "FORK")]:
            self.assertEqual(self.call(cursor={**self.pos, key:v})["reason"], why)
        self.assertEqual(self.audit()["seq"], 1)

    def test_wrong_operator(self):
        uid = os.geteuid()
        with patch.dict(os.environ, {"SUDO_UID":str(uid+1)}):
            c.authorize(uid, uid+1, False)
            for args in [(uid, uid, False), (uid, uid+2, False), (uid+1, uid, False)]:
                with self.assertRaisesRegex(ValueError, "PEER"):
                    c.authorize(*args)

    def test_untrusted_frame(self):
        uid = str(os.geteuid())
        for raw in (b"["*2000, b"x"*(c.FRAME+1), b'{"op":"sync","op":"check"}', b""):
            cp = subprocess.run([sys.executable, "custody.py", "serve", uid, uid,
                                 *self.pair, "--lab-same-user"], input=raw,
                                capture_output=True, check=True)
            self.assertEqual(json.loads(cp.stdout)["result"], "STOP")
        self.assertEqual(self.audit()["seq"], 1)

    def test_lost_reply(self):
        self.call()
        self.assertEqual(self.call()["reason"], "DESK_STALE")
        new = c.exchange(dict(op="sync", cursor=self.pos), self.pair)
        self.assertEqual(new["advanced"], 1)
        pos = c.position(new)
        self.assertEqual(self.call(cursor=pos)["result"], "DUPLICATE")
        self.assertEqual(self.call(cursor=pos, hex="00")["reason"], "CONFLICT")
        self.assertEqual(self.audit()["seq"], 2)

    def test_revocation(self):
        p = ledger.run(*self.pair, "revoke", P["id"], "admin")
        self.assertEqual(self.call()["reason"], "DESK_STALE")
        self.assertEqual(self.call(cursor=c.position(p))["result"], "REVOKED")

    def test_competing_processes(self):
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda i: self.call(request=str(i)), range(6)))
        self.assertEqual(sorted(r.get("reason", r["result"]) for r in results),
                         ["DESK_STALE"]*5 + ["MATCH"])
        self.assertEqual(self.audit()["seq"], 2)

    def test_missing_authority(self):
        self.pair[1].unlink()
        self.assertEqual(self.call()["result"], "STOP")
        self.assertFalse(self.pair[1].exists())

    def test_pending_recovery(self):
        self.call()
        with ledger.transaction(self.pair[0]) as db:
            db.execute("DELETE FROM events WHERE seq=2")
        self.assertEqual(c.exchange(dict(op="sync", cursor=self.pos), self.pair)["reason"],
                         "STALE")
        self.assertEqual(ledger.run(*self.pair, "recover")["restored"], 1)
