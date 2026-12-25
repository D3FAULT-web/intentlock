"""Linux-only offline witness service for synthetic IntentLock reviews."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

from intentlock import read_file
from ledger import require, run
from policy import LIMIT, canon, unique, valid_id

FRAME = 9216
POSITION = ("lineage", "seq", "tip")


def position(record):
    return {k: record[k] for k in POSITION}


def dispatch(pair, msg):
    require(type(msg) is dict and msg.get("op") in ("check", "sync"), "OP")
    cur = msg["cursor"]
    require(type(cur) is dict and set(cur) == set(POSITION), "CURSOR")
    if msg["op"] == "sync":
        require(set(msg) == {"op", "cursor"}, "FIELDS")
        return run(*pair, "sync", cursor=cur)
    require(set(msg) == {"op", "cursor", "id", "request", "hex"}, "FIELDS")
    name, key, raw = msg["id"], msg["request"], msg["hex"]
    require(valid_id(name) and valid_id(key) and len(key) <= 43, "BAD_REQUEST")
    require(isinstance(raw, str) and 0 < len(raw) <= LIMIT*2, "SIZE")
    data = bytes.fromhex(raw)
    require(raw == data.hex(), "HEX")
    return run(*pair, "check", name, "desk-" + key, data, cursor=cur)


def failure(exc):
    reason = str(exc)
    safe = {"DESK_STALE", "STALE", "LINEAGE", "FORK", "AHEAD", "CONFLICT",
            "CAPACITY", "DIVERGED", "PEER", "OP", "SIZE", "FIELDS", "BAD_REQUEST"}
    return dict(result="STOP", reason=reason if reason in safe else "UNAVAILABLE_OR_INVALID")


def authorize(owner, desk, lab):
    require(owner == os.geteuid() and owner > 0, "PEER")
    if lab:
        require(desk == owner, "PEER")
    else:
        require(desk > 0 and desk != owner and os.getenv("SUDO_UID") == str(desk), "PEER")


def serve(pair, owner, desk, lab):
    authorize(owner, desk, lab)
    # Exit on a stalled writer before opening a transaction.
    signal.alarm(3)
    data = sys.stdin.buffer.read(FRAME + 1)
    signal.alarm(0)
    require(len(data) <= FRAME, "SIZE")
    return dispatch(pair, json.loads(data.decode("ascii"), object_pairs_hook=unique))


def exchange(msg, pair=None):
    if pair:
        uid = str(os.geteuid())
        cmd = [sys.executable, str(Path(__file__).resolve()), "serve", uid, uid,
               *pair, "--lab-same-user"]
    else:
        cmd = ["/usr/bin/sudo", "-n", "-u", "ilvault", "--", "/opt/intentlock/review"]
    frame = canon(msg).encode()
    require(len(frame) <= FRAME, "SIZE")
    cp = subprocess.run(cmd, input=frame, capture_output=True, timeout=10, check=True)
    require(len(cp.stdout) <= FRAME, "SIZE")
    return json.loads(cp.stdout, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="op", required=True)
    server = commands.add_parser("serve")
    server.add_argument("owner_uid", type=int)
    server.add_argument("desk_uid", type=int)
    server.add_argument("replica")
    server.add_argument("authority")
    server.add_argument("--lab-same-user", action="store_true")
    for op in ("sync", "check"):
        sub = commands.add_parser(op)
        sub.add_argument("--lab-pair", nargs=2, metavar=("REPLICA", "AUTHORITY"))
        sub.add_argument("receipt")
        if op == "check":
            sub.add_argument("request")
            sub.add_argument("approval")
            sub.add_argument("psbt")
    args = parser.parse_args()
    if args.op == "serve":
        try:
            reply = serve((args.replica, args.authority), args.owner_uid,
                          args.desk_uid, args.lab_same_user)
        except Exception as exc:
            reply = failure(exc)
        print(canon(reply))
        return 0  # transport success, including policy STOP
    receipt = json.loads(read_file(args.receipt, 2048), object_pairs_hook=unique)
    msg = dict(op=args.op, cursor=position(receipt))
    if args.op == "check":
        msg.update(request=args.request, id=args.approval,
                   hex=read_file(args.psbt, LIMIT).hex())
    result = exchange(msg, args.lab_pair)
    print(canon(result))
    status = result["result"]
    return 2 if status == "STOP" else int(status not in ("MATCH", "SYNCED"))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(canon(failure(exc)))
        sys.exit(2)
