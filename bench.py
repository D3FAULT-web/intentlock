"""Local rollback matrix. No external input, no signing."""
import csv
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from embit.psbt import PSBT
from comparison import single
from fixtures import APPROVAL as P, candidate
import ledger

DEPTHS = (0, 8, 32, 128)
SCENARIOS = ("current", "local_restore", "joint_restore")
REPEATS = 10


def measure(out, fn, *args):
    start = perf_counter_ns()
    try:
        verdict = fn(*args)["result"]
    except ValueError as error:
        if str(error) != "STALE":
            raise
        verdict = "STOP_STALE"
    out.extend([verdict, perf_counter_ns() - start])
    return verdict


def trial(folder, depth, scenario, i):
    old, local, witness = [folder/x for x in ("single", "local", "authority")]
    for name in (old, local, witness):
        shutil.copy2(folder/(name.name + ".seed"), name)
    raw = candidate()
    row = [depth, scenario, i]
    PSBT.parse(raw)
    row.append("PARSED")
    measure(row, single.review, old, P["id"], raw)
    measure(row, ledger.run, local, witness, "check", P["id"], "first", raw)
    if scenario != "current":
        for path in (old, local, witness) if scenario == "joint_restore" else (old, local):
            shutil.copy2(folder/(path.name + ".seed"), path)
    PSBT.parse(raw)
    row.append("PARSED")
    measure(row, single.review, old, P["id"], raw)
    second = measure(row, ledger.run, local, witness, "check", P["id"], "again", raw)
    if second == "STOP_STALE":
        measure(row, ledger.run, local, witness, "recover")
        measure(row, ledger.run, local, witness, "check", P["id"], "again", raw)
    else:
        row.extend(["", "", "", ""])
    return row


def main():
    with open("results/trials.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("depth case trial parse1 single1 single1_ns pair1 pair1_ns parse2 "
                         "single2 single2_ns pair2 pair2_ns recovery recovery_ns retry retry_ns").split())
        for depth in DEPTHS:
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                old, local, witness = [folder/x for x in ("single.seed", "local.seed", "authority.seed")]
                single.initialize(old)
                single.install(old, P)
                ledger.initialize(local, witness)
                ledger.run(local, witness, "install", P["id"], "open", P)
                for j in range(depth):
                    bad = candidate(payee=7)
                    if (single.review(old, P["id"], bad)["result"] != "RECIPIENT" or
                            ledger.run(local, witness, "check", P["id"], str(j), bad)["result"] != "RECIPIENT"):
                        raise RuntimeError("bad seed history")
                for scenario in SCENARIOS:
                    for i in range(REPEATS):
                        writer.writerow(trial(folder, depth, scenario, i))


if __name__ == "__main__":
    main()
