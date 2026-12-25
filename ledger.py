"""Fixture-only event sourcing. Authority commits before the working copy."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat

from policy import LIMIT, canon, digest, evaluate, valid_id, validate

MAX_EVENTS = 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def private(path, directory=False):
    s = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(s.st_mode) and s.st_uid == os.geteuid() and not s.st_mode & 0o077
            and (directory or s.st_nlink == 1), "UNSAFE_PATH")


@contextmanager
def transaction(path):
    private(path.parent, True)
    private(path)
    uri = path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=3)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def initialize(local, witness):
    ident = secrets.token_hex(16)
    for path, role in ((witness, "authority"), (local, "replica")):
        private(path.parent, True)
        require(not path.exists(), "EXISTS")
    require(local.resolve() != witness.resolve(), "ALIAS")
    for path, role in ((witness, "authority"), (local, "replica")):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with transaction(path) as db:
            db.execute("CREATE TABLE meta(role TEXT, lineage TEXT)")
            db.execute("INSERT INTO meta VALUES(?,?)", (role, ident))
            db.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY, body TEXT, tip TEXT)")
    return dict(result="INITIALIZED", lineage=ident)


class State:
    def __init__(self):
        self.policies = {}
        self.closed = {}
        self.spent = set()
        self.requests = {}

    def apply(self, req):
        op, name, key = req["op"], req["id"], req["request"]
        require(valid_id(name) and valid_id(key) and key not in self.requests, "BAD_REQUEST")
        self.requests[key] = canon(req)
        p = self.policies.get(name)
        if op == "install":
            validate(req["policy"])
            require(req["policy"]["id"] == name, "BAD_POLICY")
            if p:
                return "EXISTS"
            self.policies[name] = req["policy"]
            return "INSTALLED"
        require(op in ("check", "revoke"), "BAD_OPERATION")
        if not p:
            return "NO_APPROVAL"
        if name in self.closed:
            return self.closed[name]
        if op == "revoke":
            self.closed[name] = "REVOKED"
            return "CANCELLED"
        ref = (p["txid"], p["index"])
        if ref in self.spent:
            return "REUSED"
        result = evaluate(bytes.fromhex(req["hex"]), p)
        if result == "MATCH":
            self.closed[name] = "REUSED"
            self.spent.add(ref)
        return result


def load(db, role):
    meta = db.execute("SELECT role,lineage FROM meta LIMIT 2").fetchall()
    require(len(meta) == 1 and meta[0][0] == role, "ROLE")
    ident = meta[0][1]
    rows = db.execute("SELECT seq,body,tip FROM events ORDER BY seq LIMIT ?",
                      (MAX_EVENTS + 1,)).fetchall()
    require(len(rows) <= MAX_EVENTS, "CAPACITY")
    return ident, rows


def replay(ident, rows):
    state = State()
    tip = digest(("intentlock-v2/" + ident).encode())
    for n, (seq, body, link) in enumerate(rows, 1):
        require(seq == n and len(body) <= 10000, "SEQUENCE")
        tip = digest((tip + body).encode())
        require(link == tip, "CHAIN")
        event = json.loads(body)
        require(event["result"] == state.apply(event["input"]), "DECISION")
    return state, tip


def append(db, rows):
    db.executemany("INSERT INTO events VALUES(?,?,?)", rows)


def run(local, witness, op, name=None, key=None, data=None, *, cursor=None):
    local, witness = Path(local), Path(witness)
    require(not local.samefile(witness), "ALIAS")
    # Exiting the inner context commits the witness first. The outer write
    # lock prevents another caller on this replica observing a partial copy.
    with transaction(local) as work, transaction(witness) as authority:
        ident, rows = load(authority, "authority")
        other, copy = load(work, "replica")
        require(ident == other, "LINEAGE")
        state, tip = replay(ident, rows)
        require(copy == rows[:len(copy)], "DIVERGED")
        gap = len(rows) - len(copy)
        info = dict(lineage=ident, seq=len(rows), tip=tip)
        # Validate the desk position under the same locks as the decision.
        if cursor is not None:
            require(ident == cursor["lineage"], "LINEAGE")
            pos = cursor["seq"]
            require(type(pos) is int and 0 <= pos <= len(rows), "AHEAD")
            anchor = rows[pos-1][2] if pos else digest(("intentlock-v2/" + ident).encode())
            require(cursor["tip"] == anchor, "FORK")
            require(not gap, "STALE")
            if op == "sync":
                return dict(result="SYNCED", advanced=len(rows)-pos, **info)
            require(pos == len(rows), "DESK_STALE")
        if op == "recover":
            append(work, rows[len(copy):])
            require(load(work, "replica") == (ident, rows), "WRITE_FAILED")
            return dict(result="SYNCED", restored=gap, **info)
        require(not gap, "STALE")
        if op == "audit":
            # No fresh authorization is encoded in an audit response.
            events = [dict(seq=i, request=e["input"]["request"], id=e["input"]["id"],
                           op=e["input"]["op"], outcome=e["result"],
                           input_sha256=digest(canon(e["input"]).encode()), tip=t)
                      for i, body, t in rows for e in [json.loads(body)]]
            return dict(result="VERIFIED", events=events, **info)
        req = dict(op=op, id=name, request=key)
        if op == "check":
            require(isinstance(data, bytes) and len(data) <= LIMIT, "SIZE")
            req["hex"] = data.hex()
        elif op == "install":
            req["policy"] = data
        if key in state.requests:
            require(state.requests[key] == canon(req), "CONFLICT")
            return dict(result="DUPLICATE", request=key, **info)
        require(len(rows) < MAX_EVENTS, "CAPACITY")
        result = state.apply(req)
        body = canon(dict(input=req, result=result))
        seq = len(rows) + 1
        link = digest((tip + body).encode())
        row = [(seq, body, link)]
        append(authority, row)
        append(work, row)
        require(load(work, "replica")[1] == load(authority, "authority")[1] == rows + row,
                "WRITE_FAILED")
        return dict(result=result, request=key, seq=seq, tip=link, lineage=ident)
