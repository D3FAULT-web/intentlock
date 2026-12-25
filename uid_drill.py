"""Hosted Ubuntu CI only. No policy installation or root child process."""
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
from tempfile import TemporaryDirectory

import embit
from fixtures import APPROVAL, candidate

# Run a throwaway vault under an unprivileged second UID. The runner holds
# broader sudo rights than a real desk. This checks plain DAC and transport.
with TemporaryDirectory(dir="/tmp") as folder:
    root = Path(folder)
    root.chmod(0o755)
    os.umask(0o022)
    for module in ("custody", "intentlock", "ledger", "policy", "fixtures"):
        shutil.copyfile(module+".py", root/(module+".py"))
        (root/(module+".py")).chmod(0o644)
    shutil.copytree(Path(embit.__file__).parent, root/"embit", ignore=shutil.ignore_patterns("__pycache__"))
    uid = pwd.getpwnam("nobody").pw_uid
    desk = os.geteuid()
    if uid == desk or not desk:
        raise RuntimeError("distinct unprivileged accounts required")

    def vault(code, data=b""):
        cmd = ["/usr/bin/sudo", "-n", "-u", "nobody", "--", "/usr/bin/python3", "-IB",
               "-c", "import sys; sys.path.insert(0,sys.argv.pop(1)); " + code, folder]
        return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True,
                              cwd="/", timeout=15).stdout

    db = vault('import tempfile; print(tempfile.mkdtemp(dir="/tmp"))').decode().strip()
    try:
        pair = [db+"/a", db+"/b"]
        cur = json.loads(vault(f"""import json, ledger, custody
from fixtures import APPROVAL as p
from pathlib import Path
pair = list(map(Path, {pair!r}))
ledger.initialize(*pair)
print(json.dumps(custody.position(ledger.run(*pair, "install", p["id"], "open", p))))
"""))
        for file in pair:
            try:
                with open(file, "rb"):
                    raise RuntimeError("vault readable")
            except PermissionError:
                pass
        request = dict(op="check", cursor=cur, request="job", id=APPROVAL["id"],
                       hex=candidate().hex())
        for actor, expected in [(desk+1, "PEER"), (desk, "MATCH"), (desk, "DESK_STALE")]:
            args = ["serve", str(uid), str(actor), *pair]
            result = json.loads(vault(f"import custody; sys.argv[1:]={args!r}; custody.main()",
                                      json.dumps(request).encode()))
            if result.get("reason", result["result"]) != expected:
                raise RuntimeError(result)
        print("Two UIDs: direct reads denied, wrong caller stopped, match then stale")
    finally:
        vault(f"import shutil; shutil.rmtree({db!r})")
