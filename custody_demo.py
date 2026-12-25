"""Black-box CLI restore, loss and retry drill."""
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

from fixtures import APPROVAL
import ledger


def demo():
    with TemporaryDirectory() as tmp:
        a, b, old, current = [Path(tmp)/f for f in ("local", "log", "old", "new")]
        ledger.initialize(a, b)
        old.write_text(json.dumps(ledger.run(a, b, "install", APPROVAL["id"], "open", APPROVAL)))
        cli = [sys.executable, "custody.py"]

        def expect(code, expected, op, receipt, *args):
            cp = run(cli + [op, "--lab-pair", a, b, receipt, *args], capture_output=True, timeout=6)
            out = json.loads(cp.stdout)
            if cp.returncode != code or out.get("reason", out["result"]) != expected:
                raise RuntimeError(out)
            print(op, out["result"], out.get("reason", "seq=" + str(out.get("seq"))))
            if code != 2:
                current.write_bytes(cp.stdout)

        item = ["batch12", "examples/example.psbt"]
        expect(0, "MATCH", "check", old, "original", *item)
        expect(2, "DESK_STALE", "check", old, "again", *item)
        expect(0, "SYNCED", "sync", old)
        expect(1, "DUPLICATE", "check", current, "original", *item)
        expect(1, "REUSED", "check", current, "again", *item)
        b.rename(Path(tmp)/"offline")
        expect(2, "UNAVAILABLE_OR_INVALID", "sync", old)
        (Path(tmp)/"offline").rename(b)
        audit = ledger.run(a, b, "audit")
        if [e["outcome"] for e in audit["events"]] != ["INSTALLED", "MATCH", "REUSED"]:
            raise RuntimeError("audit mismatch")


if __name__ == "__main__":
    demo()
