"""Offline PSBT preflight for a narrow, unsigned fixture profile."""
import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

from embit.psbt import PSBT

LIMIT = 4096
MAX_SAT = 21_000_000 * 100_000_000
FIELDS = set("id txid index source source_sat payee pay_sat change fee_cap".split())


def canon(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)


def digest(b):
    return sha256(b).hexdigest()


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate field")
    return dict(pairs)


def valid_id(name):
    return isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,48}",name)


def validate(p):
    if not isinstance(p,dict) or set(p) != FIELDS or not valid_id(p["id"]):
        raise ValueError("Invalid approval structure")
    if not isinstance(p["txid"],str) or not re.fullmatch("[0-9a-f]{64}",p["txid"]):
        raise ValueError("Invalid transaction identifier")
    if type(p["index"]) is not int or not 0 <= p["index"] < 0xffffffff:
        raise ValueError("Invalid output index")
    scripts = [p[k] for k in ("source","payee","change")]
    if not all(isinstance(s,str) and re.fullmatch("0014[0-9a-f]{40}",s) for s in scripts):
        raise ValueError("Only native witness-v0 key-hash scripts supported")
    if len(set(scripts)) != 3:
        raise ValueError("Overlapping script roles")
    if any(type(p[k]) is not int or not 0 < p[k] <= MAX_SAT for k in ("source_sat","pay_sat","fee_cap")):
        raise ValueError("Invalid satoshi amount")
    if p["source_sat"] <= p["pay_sat"] + p["fee_cap"]:
        raise ValueError("Insufficient room for positive change")


def evaluate(raw, p):
    """Only a canonical PSBTv0 with exactly one witness UTXO is in scope."""
    if not raw or len(raw)>LIMIT:
        return "SIZE"
    try:
        psbt = PSBT.parse(raw)
        tx = psbt.tx
        if len(tx.vin)!=1 or len(tx.vout)!=2 or psbt.version is not None:
            return "PROFILE"
        coin = psbt.inputs[0].witness_utxo
        if coin is None:
            return "NO_UTXO"
        # Reconstruct only the allowed fields. Reject additional metadata,
        # signatures, alternate encodings and unsupported transaction options.
        clean = PSBT(tx)
        clean.inputs[0].witness_utxo = coin
        if clean.serialize()!=raw:
            return "EXTRA_FIELDS"
        vin = tx.vin[0]
        if (tx.version,tx.locktime,vin.sequence) != (2,0,0xffffffff):
            return "TX_OPTIONS"
        if vin.txid.hex()!=p["txid"] or vin.vout!=p["index"]:
            return "OUTPOINT"
        if (coin.value,coin.script_pubkey.data.hex()) != (p["source_sat"],p["source"]):
            return "UNTRUSTED_INPUT"
        pay, change = tx.vout
        if pay.script_pubkey.data.hex()!=p["payee"]:
            return "RECIPIENT"
        if pay.value != p["pay_sat"]:
            return "AMOUNT"
        if change.script_pubkey.data.hex()!=p["change"] or change.value<=0:
            return "CHANGE"
        if not 0 < p["source_sat"] - pay.value - change.value <= p["fee_cap"]:
            return "FEE"
        return "MATCH"
    except Exception:
        return "INVALID_ENCODING"


@contextmanager
def connect(db):
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=rw",uri=True,
                                 isolation_level=None,timeout=5)) as con:
        con.execute("PRAGMA synchronous=FULL")
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise


def initialize(db):
    # No reset or overwrite. A missing store cannot silently forget earlier uses.
    fd = os.open(db,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    with connect(db) as con:
        con.execute("CREATE TABLE approvals(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        con.execute("CREATE TABLE spent(id TEXT PRIMARY KEY, outpoint TEXT UNIQUE NOT NULL)")
        con.execute("CREATE TABLE audit(seq INTEGER PRIMARY KEY, body TEXT NOT NULL, link TEXT NOT NULL)")


def install(db, p):
    validate(p)
    with connect(db) as con:
        con.execute("INSERT INTO approvals VALUES(?,?)",(p["id"],canon(p)))


def history(con):
    prev = "0"*64
    events = []
    for n,(seq,body,link) in enumerate(con.execute("SELECT * FROM audit ORDER BY seq"),1):
        if seq!=n or digest((prev+body).encode())!=link:
            raise ValueError("Audit history inconsistent")
        prev = link
        events.append(json.loads(body))
    accepted = {(e["id"],e["outpoint"]) for e in events if e["result"]=="MATCH"}
    if accepted != set(con.execute("SELECT id,outpoint FROM spent")):
        raise ValueError("Ledger inconsistent")
    return events,prev


def review(db, name, raw):
    if not valid_id(name) or len(raw)>LIMIT:
        raise ValueError("Invalid request envelope")
    with connect(db) as con:
        events,prev = history(con)
        row = con.execute("SELECT body FROM approvals WHERE id=?",(name,)).fetchone()
        result,ref = "NO_APPROVAL",None
        if row:
            p = json.loads(row[0])
            validate(p)
            if name!=p["id"]:
                raise ValueError("Store ID mismatch")
            ref = p["txid"]+":"+str(p["index"])
            if con.execute("SELECT 1 FROM spent WHERE id=? OR outpoint=?",(name,ref)).fetchone():
                result = "REUSED"
            else:
                result = evaluate(raw,p)
            if result=="MATCH":
                con.execute("INSERT INTO spent VALUES(?,?)",(name,ref))
        record = dict(seq=len(events)+1,id=name,outpoint=ref,result=result,
                      psbt_sha256=digest(raw),policy_sha256=digest(row[0].encode()) if row else None)
        body = canon(record)
        link = digest((prev+body).encode())
        con.execute("INSERT INTO audit VALUES(?,?,?)",(record["seq"],body,link))
    # Issued only AFTER transaction commit.
    return {**record,"chain_tip":link}


def read_small(path, limit):
    with open(path,"rb") as stream:
        data = stream.read(limit+1)
    if len(data)>limit:
        raise ValueError("Input too large")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",required=True)
    subs = parser.add_subparsers(dest="cmd",required=True)
    subs.add_parser("init")
    subs.add_parser("install").add_argument("policy")
    chk = subs.add_parser("check")
    chk.add_argument("approval")
    chk.add_argument("candidate",help="Binary PSBT, fixture profile only")
    subs.add_parser("audit")
    a = parser.parse_args()
    try:
        if a.cmd=="init":
            initialize(a.db)
        elif a.cmd=="install":
            install(a.db,json.loads(read_small(a.policy,8192),object_pairs_hook=unique))
        elif a.cmd=="audit":
            with connect(a.db) as con:
                events,tip = history(con)
            print(canon(dict(events=events,chain_tip=tip)))
        else:
            rec = review(a.db,a.approval,read_small(a.candidate,LIMIT))
            print(canon(rec))
            return 0 if rec["result"]=="MATCH" else 1
    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error) as err:
        print(canon(dict(result="STOP",error=type(err).__name__)),file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    sys.exit(main())
