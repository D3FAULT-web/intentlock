"""Exercise the public CLI, including a stale backup and a lost reply."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def demo():
    with tempfile.TemporaryDirectory() as tmp:
        local, witness, old = (Path(tmp)/x for x in ("work.db", "witness.db", "old.db"))

        def call(expected, code, *args):
            cmd = [sys.executable, "intentlock.py", "--local", local, "--witness", witness]
            cp = subprocess.run(cmd + list(args), capture_output=True, text=True)
            response = json.loads(cp.stderr if cp.returncode == 2 else cp.stdout)
            actual = response["result"]
            if cp.returncode != code or actual != expected:
                raise RuntimeError((args, response))
            print(f"{' '.join(args[:2]):22} {actual:13} {response.get('reason', '')}")
            return response

        call("INITIALIZED", 0, "init")
        call("INSTALLED", 0, "install", "open", "examples/approval.json")
        shutil.copy2(local, old)  # All processes closed, no WAL.
        item = ("batch12", "examples/example.psbt")
        first = call("MATCH", 0, "check", "review", *item)
        shutil.copy2(old, local)
        call("STOP", 2, "check", "retry", *item)
        restored = call("SYNCED", 0, "recover")
        if restored["tip"] != first["tip"] or restored["restored"] != 1:
            raise RuntimeError("Incorrect recovery")
        call("DUPLICATE", 1, "check", "review", *item)
        call("REUSED", 1, "check", "retry", *item)
        audit = call("VERIFIED", 0, "audit")
        if [e["outcome"] for e in audit["events"]] != ["INSTALLED", "MATCH", "REUSED"]:
            raise RuntimeError("Unexpected history")
        print("Restored one event. Verified one original match and no new release.")


if __name__ == "__main__":
    demo()
