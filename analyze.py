"""Recompute verdict counts and latency from raw trials. No gate imports."""
import csv
from itertools import product
import json
from statistics import median
import sys

expected = {
    "current": ("REUSED", "REUSED", "", ""),
    "local_restore": ("MATCH", "STOP_STALE", "SYNCED", "REUSED"),
    "joint_restore": ("MATCH", "MATCH", "", ""),
}
depths = [0, 8, 32, 128]
with open(sys.argv[1] if len(sys.argv) > 1 else "results/trials.csv") as f:
    rows = list(csv.DictReader(f))
keys = sorted((int(r["depth"]), r["case"], int(r["trial"])) for r in rows)
if keys != sorted(product(depths, expected, range(10))):
    raise ValueError("Missing, unexpected or duplicate trial")
for r in rows:
    if [r[k] for k in ("parse1", "parse2", "single1", "pair1")] != ["PARSED"]*2 + ["MATCH"]*2:
        raise ValueError("Control failure")
    if tuple(r[k] for k in ("single2", "pair2", "recovery", "retry")) != expected[r["case"]]:
        raise ValueError("Unexpected rollback outcome")
    for k, v in r.items():
        if k.endswith("_ns") and (bool(r[k[:-3]]) != bool(v) or v and int(v) <= 0):
            raise ValueError("Invalid timing")

summary = {}
for case in expected:
    group = [r for r in rows if r["case"] == case]
    summary[case] = {"n": len(group)}
    for field, outcome in (("parse2", "PARSED"), ("single2", "MATCH"), ("pair2", "MATCH"),
                           ("pair2", "STOP_STALE"), ("retry", "REUSED")):
        summary[case][field + "_" + outcome] = sum(r[field] == outcome for r in group)
summary["median_ms"] = {
    depth: {k: round(median(int(r[k + "_ns"]) for r in rows
                           if int(r["depth"]) == depth and r[k]) / 1e6, 4)
            for k in ("single1", "pair1", "recovery")} for depth in depths}
print(json.dumps(summary, indent=2))
