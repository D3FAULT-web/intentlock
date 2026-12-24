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
