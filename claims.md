# Evidence map · 2026-12-25-B

Sources accessed 25 December 2026. Dates below distinguish release dates from access dates.

## External facts

- [BIP 174](https://github.com/bitcoin/bips/blob/master/bip-0174.mediawiki), Specification, global unsigned transaction, per-input witness UTXO and Version 0. The container carries an unsigned transaction and can describe the output being spent. The 159-byte restriction and authorization rules are local choices.
- [embit 0.8.0](https://pypi.org/project/embit/0.8.0/), project description, requirements and release file details, uploaded May 30, 2024. The published source SHA-256 beginning 8bf4b100 matches the cached source archive. The local wheel hash beginning ca02649a is specific to the staged build. Both full values appear in requirements.txt. All 56 wheel entries under embit/ matched source bytes under src/embit/. Reviewed the installed release implementation in base.py (parse) and psbt.py (PSBT, tx, write_to and read_from). The linked documentation homepage did not yield readable API text. No claims depend on that homepage.
- [SQLite transaction language](https://www.sqlite.org/lang_transaction.html), section 2.2, IMMEDIATE acquires write access at transaction start and can encounter contention. Runtime SQLite 3.55.0. The two-file ordering is implemented by ledger.py, with no claim of atomicity across two separate connections.

## Observations and reproduction

The source baseline is private IntentLock-Prototype.zip, SHA-256 5d89b44ae4ef81aa9f3495e2da8fd4606066e9bebbc5fcbf52a14d4ffec12438. Its tree matched local Git base 4b77221ee30dcb8ff6988df321c7203c4b134b61. All nine original tests passed before edits. No remote SHA asserted.

Linux, CPython 3.12.16, pip 26.3, SQLite 3.55.0, embit 0.8.0. Clean source export and empty virtual environment, offline installation with --no-index --no-cache-dir --require-hashes as in README, then pip check, python -m unittest -v, python demo.py, python bench.py and python analyze.py. Human-readable demo output trims trailing whitespace. See results/tests.txt and results/demo.txt. Test labels in fixtures.py precede evaluation. Three allowed and seventeen disallowed standalone candidates cover supported, altered and insufficient inputs. Other tests cover rollback and reuse independently.

bench.py builds deterministic histories with 0, 8, 32 or 128 wrong-recipient denials, then copies closed seed databases for ten trials per depth per scenario. No randomized sampling or seed. The random lineage is only an identity guard. Each of 120 trials submits the same valid fixture twice. Between submissions nothing changes, the working state rewinds, or both files rewind. The single store rewinds in either restore. The parser runs without state. After STALE, recover then resubmit under the previously blocked request ID. Every rollback gap is one event.

results/trials.csv holds observed outcomes and perf_counter_ns intervals for each in-process call, excluding construction, file copying and CLI startup. Blank fields denote unexecuted paths. Fixed call order, warm caches and shared-host noise limit timing interpretation. analyze.py checks the complete matrix, expected outcomes and timing presence, then computes counts and median milliseconds by history depth. Each first-check median uses 30 observations and recovery uses 10. Recompute with python analyze.py and compare to results/summary.json. Times will vary on rerun. The joint rollback outcome is an expected security failure, not an acceptance target for production.

## Inference and hypothesis

An intact authority can preserve the prior decision across tested local rewinds. The interruption test exits a subprocess after witness commit. It does not simulate power loss. The joint restore result rules out using this pair alone as proof of freshness. A separately administered monotonic service might address that failure. This remains untested.

## License review

No project license accompanied the original tree. No redistribution license has been granted here. Obtain the owner's decision before downstream reuse. embit 0.8.0 includes the MIT license in its release and the separate staged wheel. No library binaries or copied documentation are committed. Graphviz 2.42.4 rendered the original flow.dot as diagram.svg with dot -Tsvg flow.dot -o diagram.svg. The renderer is optional.
