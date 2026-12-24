"""Offline recovery drill for synthetic PSBTs only."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

from ledger import initialize, require, run
from policy import LIMIT, canon, unique


def read_file(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "FILE_TYPE")
        raw = f.read(limit + 1)
        require(len(raw) <= limit, "SIZE")
        return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("local", "witness"):
        parser.add_argument("--" + arg, type=Path, required=True)
    commands = parser.add_subparsers(dest="op", required=True)
    for op in ("init", "audit", "recover", "install", "check", "revoke"):
        sub = commands.add_parser(op)
        if op in ("install", "revoke", "check"):
            sub.add_argument("request")
        if op in ("check", "revoke"):
            sub.add_argument("approval")
        if op in ("install", "check"):
            sub.add_argument("file")
    args = parser.parse_args()
    try:
        if args.op == "init":
            reply = initialize(args.local, args.witness)
        else:
            name, data = getattr(args, "approval", None), None
            if args.op == "install":
                data = json.loads(read_file(args.file, 8192), object_pairs_hook=unique)
                name = data["id"]
            if args.op == "check":
                data = read_file(args.file, LIMIT)
            reply = run(args.local, args.witness, args.op, name,
                        getattr(args, "request", None), data)
        print(canon(reply))
        return int(reply["result"] not in {
            "INITIALIZED", "INSTALLED", "MATCH", "CANCELLED", "VERIFIED", "SYNCED"})
    except Exception as exc:
        reason = str(exc) if type(exc) is ValueError and str(exc).isupper() else type(exc).__name__
        print(canon(dict(result="STOP", reason=reason)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
