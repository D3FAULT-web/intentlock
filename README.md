# IntentLock • Who can rewind a review?

**2026-12-26-B · Oky Prasetyo · Linux engineering prototype**

A treasury desk restores its last backup after a successful synthetic PSBT review. Can it obtain another match? The new CLI puts both journals behind a custodian account and leaves a small receipt on the desk. It checks that receipt inside the ledger transaction. The desk can request a review or catch up. It cannot issue an approval through this interface.

**Fixture use only.** No keys, funds, signing, network queries or broadcast. MATCH is an observation. Never wire it to a signer. The demo runs two processes under one user. For the separate-account design and its limits, read the [operator guide](CUSTODY.md).

```sh
# Clean checkout on Linux, unprivileged CPython 3.12
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip check
python custody_demo.py
```

For the offline kit use `python -m pip install --no-index --no-cache-dir --find-links ../wheels --require-hashes -r requirements.txt` in place of the network install. The [demo transcript](results/custody-demo.txt) ends with a deliberate loss of the authority. The expected final STOP is checked by the demo.

![Desk recovery after a lost decision](custody.svg)

*AI-assisted technical diagram rendered from [Graphviz source](custody.dot).*

### Second MATCH by restore boundary

| Restored before retry | One desk DB | Two desk DBs | Custodian pair + desk receipt |
|---|---:|---:|---:|
| Nothing | 0/40 | 0/40 | 0/40 |
| Desk | 40/40 | 40/40 | 0/40 |
| Custodian only | 0/40 | 0/40 | 0/40 |
| Everything | 40/40 | 40/40 | 40/40 |

Desk recovery stopped all 40 attempts, then returned REUSED after a successful sync in each case. A vault rollback with a current receipt stopped both check and sync. **Restoring all evidence still defeats the control.** The two comparators have no vault. Moving the restore boundary is the intervention. Repeated fixtures establish behavior for these traces only.

```sh
python -m unittest -v
python custody_report.py | diff -u results/custody.json -
# In a disposable copy, regenerate the raw CSV and recompute
python custody_bench.py
python custody_report.py
```

See [tests](results/custody-tests.txt), [raw observations](results/custody.csv), [summary](results/custody.json) and [claims](claims.md). The older drill below places only one file outside a local restore. Its joint restore is equivalent to restoring the entire desk in the two-DB comparator above.

---

# IntentLock · restore drill

**2026-12-25-B · Oky Prasetyo · Offline engineering prototype**

What happens when a treasury workstation restores yesterday's copy of an approval that was used today? This CLI tests a specific defense. Keep the complete decision journal outside the working copy's restore scope. Refuse reviews until the two histories agree. Recover missing events only from a verified extension of the same history.

**Synthetic Bitcoin PSBTs only.** Never supply wallet data, keys, production approvals or funds. No signing, node queries or broadcast. A MATCH records a lab policy decision. It confers no authority to transfer value.

![Recovery paths after a local restore](diagram.svg)

## Run on an isolated Linux host

Start in this directory with CPython 3.12.16 and venv. The private handoff includes a sibling wheels directory for offline installation. If using a source-only checkout, stage the matching audited wheel first or install the pinned source on a connected build host with `python -m pip install --require-hashes -r requirements.txt`. The source build toolchain is outside the offline lock.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --no-cache-dir --find-links ../wheels --require-hashes -r requirements.txt
python -m pip check
python demo.py
```

The one-command demo runs the CLI in a temporary directory, installs a separate approval, saves a cold copy, matches, rolls back the working file and expects STOP / STALE. It then recovers one event, checks the duplicate request and rejects a fresh request for the same approval. See [captured output](results/demo.txt).

## Operate a persistent drill

Use new, private directories on trusted local storage. Example in Bash, from the same activated environment. Keep paths fixed in the operator's wrapper and outside the submitted data.

```bash
umask 077
root=$(mktemp -d)
mkdir "$root/desk" "$root/custody"
gate=(python intentlock.py --local "$root/desk/work.db" --witness "$root/custody/log.db")
"${gate[@]}" init
"${gate[@]}" install open-1 examples/approval.json
"${gate[@]}" revoke cancel-1 batch12
"${gate[@]}" check review-1 batch12 examples/example.psbt || test "$?" = 1
"${gate[@]}" audit
"${gate[@]}" recover
```

Expect CANCELLED then REVOKED. Recovery on a current replica copies zero rows. Use an unused request ID for each new action. Reusing an identical command returns DUPLICATE, never a second MATCH. Conflicting content under that ID stops. IDs are case-sensitive ASCII letters, digits, underscore or hyphen, 1–48 characters. Revocation closes one installed ID, not its outpoint or future IDs. Installation cannot replace an existing approval.

For integration, invoke one command per process with a trusted argument array. Read a single JSON record and require successful process exit **and** top-level result MATCH for a fresh check. Code 0 also covers successful maintenance. Code 1 means no release. Code 2 means stop, including argument errors that may print usage instead of JSON. Treat timeouts, missing replies and any other outcome as uncertain. Inspect audit by request ID before retrying. Historical outcomes are never fresh decisions. Never connect this lab to a signer.

## Evidence

```sh
python -m unittest -v
python analyze.py | diff -u results/summary.json -
# In a disposable copy only, replace measurement files
python bench.py
python analyze.py
```

| State before second submission | Parsed again | Single store MATCH again | Paired MATCH again |
|---|---:|---:|---:|
| Current | 40/40 | 0/40 | 0/40 |
| Working file restored | 40/40 | 40/40 | 0/40 |
| Both files restored together | 40/40 | 40/40 | 40/40 |

Parsing means decodable only. All 40 local rollbacks stopped before recovery and returned REUSED on retry. **Joint rollback defeats this design.** These are deliberately repeated scenarios. No population rates are estimated. At 128 prior denials median first-check duration was 8.1276 ms paired and 1.0352 ms single. The paired version also recomputes policy and writes two files. This comparison does not isolate the cost of storage alone.

Read [design and runbook](DESIGN.md), [evidence map](claims.md), [test record](results/tests.txt), [raw trials](results/trials.csv) and [summary](results/summary.json). The December 24 single-store implementation is retained only as a fixture comparator in comparison/single.py without its CLI. Old databases are incompatible. No history migration is implied.
