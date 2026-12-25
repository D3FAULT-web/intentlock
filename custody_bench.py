"""Three storage layouts, one cold restore boundary per scenario."""
import csv
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from bench import DEPTHS, REPEATS, single, ledger, P, candidate
from custody import exchange, position

SCENARIOS = ("current", "desk", "vault", "all")
COLUMNS = ("depth case trial single1 pair1 vault1 single2 pair2 vault2 reason "
           "sync retry first_ns second_ns").split()


def seeds(root, depth):
    one, a, b = [root/n for n in ("one", "a", "b")]
    single.initialize(one)
    single.install(one, P)
    ledger.initialize(a, b)
    receipt = ledger.run(a, b, "install", P["id"], "open", P)
    for i in range(depth):
        bad = candidate(payee=7)
        receipt = ledger.run(a, b, "check", P["id"], str(i), bad)
        if (single.review(one, P["id"], bad)["result"], receipt["result"]) != (
                "RECIPIENT", "RECIPIENT"):
            raise RuntimeError("seed")
    return position(receipt)


def trial(root, initial, case):
    one, a, b, c, d = paths = [root/n for n in ("s", "l", "w", "v", "j")]
    sources = ["one", "a", "b", "a", "b"]

    def restore(indices):
        for i in indices:
            copy2(root/sources[i], paths[i])

    def submit(cur, key):
        msg = dict(op="check", cursor=cur, request=key, id=P["id"], hex=raw.hex())
        start = perf_counter_ns()
        reply = exchange(msg, (c, d))
        return reply, perf_counter_ns() - start

    restore(range(5))
    raw = candidate()
    first = single.review(one, P["id"], raw)["result"]
    pair = ledger.run(a, b, "check", P["id"], "first", raw)["result"]
    reply, t1 = submit(initial, "first")
    cur = position(reply)
    if case in ("desk", "all"):
        restore(range(3))
        cur = initial
    if case in ("vault", "all"):
        restore([3, 4])
    second = single.review(one, P["id"], raw)["result"]
    again = ledger.run(a, b, "check", P["id"], "next", raw)["result"]
    out, t2 = submit(cur, "next")
    sync = retry = ""
    if out["result"] == "STOP":
        recovered = exchange(dict(op="sync", cursor=cur), (c, d))
        sync = recovered.get("reason", recovered["result"])
        if sync == "SYNCED":
            retry = submit(position(recovered), "next")[0]["result"]
    return [first, pair, reply["result"], second, again, out["result"],
            out.get("reason", ""), sync, retry, t1, t2]


if __name__ == "__main__":
    with open("results/custody.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(COLUMNS)
        for depth in DEPTHS:
            with TemporaryDirectory() as folder:
                root = Path(folder)
                initial = seeds(root, depth)
                for case in SCENARIOS:
                    for i in range(REPEATS):
                        writer.writerow([depth, case, i, *trial(root, initial, case)])
