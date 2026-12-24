"""One temporary store per independent scenario. Never use live payments."""
import csv
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sqlite3
import statistics
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from embit.psbt import PSBT
from fixtures import APPROVAL, CASES, candidate
from intentlock import connect,history,initialize,install,review


def comparisons(raw):
    try:
        obj = PSBT.parse(raw)
    except Exception:
        return False,False
    pay = obj.tx.vout[0]
    return True,(pay.script_pubkey.data.hex()==APPROVAL["payee"] and pay.value==APPROVAL["pay_sat"])


def measure(folder):
    observations = []
    for index,(name,label,kw) in enumerate(CASES+[("repeat",False,{}),("other_id",False,{})]):
        raw = candidate(**kw) if kw is not None else b"psbt"
        db = folder/f"case{index}.db"
        initialize(db)
        install(db,APPROVAL)
        approval = APPROVAL["id"]
        if name in ("repeat","other_id"):
            if review(db,approval,raw)["result"]!="MATCH":
                raise RuntimeError("Precondition failed")
            if name=="other_id":
                approval = "batch13"
                install(db,{**APPROVAL,"id":approval})
        parsed,payee = comparisons(raw)
        start = perf_counter_ns()
        rec = review(db,approval,raw)
        elapsed = perf_counter_ns()-start
        with connect(db) as con:
            events,tip = history(con)
            if rec["chain_tip"]!=tip or events[-1]["result"]!=rec["result"]:
                raise RuntimeError("Audit mismatch")
        observations.append(dict(case=name,expect=int(label),parse=int(parsed),recipient=int(payee),
                                 policy=int(rec["result"]=="MATCH"),reason=rec["result"],
                                 review_ns=elapsed,candidate_sha256=rec["psbt_sha256"]))
    return observations


def main(folder):
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory() as tmp:
        rows = measure(Path(tmp))
    with (folder/"observations.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    summary = {key:dict(false_accept=sum(r[key]>r["expect"] for r in rows),
                        false_reject=sum(r[key]<r["expect"] for r in rows))
               for key in ("parse","recipient","policy")}
    summary.update(cases=len(rows),expected_pass=sum(r["expect"] for r in rows),
                   median_review_ns=statistics.median(r["review_ns"] for r in rows),
                   embit=version("embit"),sqlite=sqlite3.sqlite_version,
                   runtime=f"{platform.python_version()} {platform.system()} {platform.machine()}")
    print(json.dumps(summary,indent=2))
    (folder/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    (folder/"approval.json").write_text(json.dumps(APPROVAL,indent=2)+"\n")
    (folder/"example.psbt").write_bytes(candidate())
    if any(summary["policy"].values()):
        raise SystemExit("Policy regression")


if __name__=="__main__":
    main(Path(sys.argv[1] if len(sys.argv)>1 else "demo-out"))
