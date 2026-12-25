"""Validate the full outcome matrix before aggregating timings."""
import csv
from itertools import product
import json
from statistics import median

EXPECTED = {
    "current": ["REUSED", "REUSED", "REUSED", "", "", ""],
    "desk": ["MATCH", "MATCH", "STOP", "DESK_STALE", "SYNCED", "REUSED"],
    "vault": ["REUSED", "REUSED", "STOP", "AHEAD", "AHEAD", ""],
    "all": ["MATCH", "MATCH", "MATCH", "", "", ""],
}
DEPTH = [0, 8, 32, 128]


def report(rows):
    missing = set(product(DEPTH, EXPECTED, range(10)))
    for r in rows:
        missing.remove((int(r["depth"]), r["case"], int(r["trial"])))
        outcomes = [r[k] for k in "single1 pair1 vault1 single2 pair2 vault2 reason sync retry".split()]
        if outcomes != ["MATCH"]*3 + EXPECTED[r["case"]]:
            raise ValueError(r)
        if min(int(r[k]) for k in ("first_ns", "second_ns")) <= 0:
            raise ValueError("invalid clock")
    if missing:
        raise ValueError("missing observations")
    summary = {"trials": len(rows), "first_median_ms": {}, "cases": {}}
    for depth in DEPTH:
        times = [int(r["first_ns"]) for r in rows if int(r["depth"]) == depth]
        summary["first_median_ms"][depth] = round(median(times)/1e6, 3)
    for name in EXPECTED:
        group = [r for r in rows if r["case"] == name]
        counts = {k: sum(r[k] == "MATCH" for r in group) for k in ("single2", "pair2", "vault2")}
        counts["retry_reused"] = sum(r["retry"] == "REUSED" for r in group)
        counts["stops"] = sum(r["vault2"] == "STOP" for r in group)
        summary["cases"][name] = dict(n=len(group), **counts)
    return summary


if __name__ == "__main__":
    with open("results/custody.csv") as f:
        print(json.dumps(report(list(csv.DictReader(f))), indent=2))
