# IntentLock

**Offline PSBT preflight · 2026-12-24-B · Fixture-only prototype**

Compare a proposed payment with an independently installed spending intent. Reserve an approval and its outpoint together, or save neither. Designed for a treasury engineering team rehearsing review controls. It has no private keys, wallet integration, signing interface, network listener or broadcast path.

![Offline review transaction](diagram.svg)

## Run the lab

Use Python 3.12 with a fresh environment. Install dependencies in a staging environment before disconnecting. All test scripts generate local data.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
python -m unittest -v
```

The single demo command `python demo.py` runs all 22 labeled cases in temporary stores, checks the resulting audit trail and writes to `demo-out/`. No live assets are involved. To inspect the local CLI using one new disposable database, run the following from this directory.

```sh
python intentlock.py --db lab.db init
python intentlock.py --db lab.db install demo-out/approval.json
python intentlock.py --db lab.db check batch12 demo-out/example.psbt
python intentlock.py --db lab.db audit
```

Repeat the check with the same store to see REUSED. A check consumes its reservation on MATCH. Exit 0 means a completed command or policy match, 1 a recorded refusal, and 2 an input or store error. Treat any ambiguous outcome as a stop. Inspect the ledger before a retry. Never translate a match into automatic permission to sign.

## Scope

The policy lives in a trusted local store. Its outpoint, input value and script, recipient script and amount, change script and absolute fee cap come from a separate trusted operator. The prototype neither authenticates that operator nor verifies chain state. A candidate can never supply its own approval through the check command.

Only a narrow, canonical unsigned PSBT v0 with implicit version, one input, one witness UTXO, exactly two ordered outputs, version 2 transaction, final sequence, zero locktime and no extra fields is eligible. The three distinct script roles each use a 20-byte witness-v0 program. All values use whole satoshis. The fee must be positive and within the cap. Unsupported but valid wallet formats can be rejected. The cap is absolute. Dust, feerate, ownership, confirmations, actual spendability, policy expiration and upstream compromise are outside this experiment.

## Results

| Control | False accepts out of 19 | False rejects out of 3 |
|---|---:|---:|
| Parse only | 18 | 0 |
| First recipient and amount | 16 | 0 |
| IntentLock | 0 | 0 |

See [observations](results/observations.csv), [summary](results/summary.json), [design](DESIGN.md) and [evidence](claims.md). Labels describe this specific profile. Two cases start with an existing reservation. The synthetic corpus is intentionally weighted toward violations. In a separate race test, 16 check calls across eight workers produced one match and 15 refusals. An injected database error between reservation and audit rolled back both writes.

## Operations and limitations

- Run on one local host under an isolated OS account with a private directory. Use a separate store per exercise. The installer and reviewer share this trust boundary. Keep candidates separate from trusted JSON. Restrict file inputs to ordinary lab files. The CLI bounds reads and uses a five-second SQLite connection timeout. Isolate parsing under process limits for any future untrusted workload.
- The transaction starts with BEGIN IMMEDIATE. A uniqueness constraint covers both approval ID and outpoint. Each decision links the previous digest and the canonical record. Payload and policy fingerprints support reconciliation. The audit log contains approval identifiers and outpoints. Keep it private. A linked local log cannot prove integrity against a store administrator or a restored snapshot. Verification costs grow linearly per check.
- Monitor refusals by reason, write contention, disk space, integrity errors and unexpected repeats. Stop ingestion on uncertainty. Take a consistent SQLite backup offline, store its last sequence and chain tip independently, rehearse restoration in isolation and reconcile reservations before reuse. Never blindly roll back to an earlier store. Roll back code separately after a compatibility test.
- Before any pilot, add authenticated approvals, independent reconciliation, external audit checkpoints, expiration and revocation, resource isolation, additional wallet compatibility fixtures and independent review. Retest dependency changes and the crash path. Treat a new acceptance format as a new policy version. No production or real-fund use.

Generated fixture data only. No third-party assets are bundled. embit 0.8.0 is installed separately under its own MIT license.
