# Evidence map

All references checked on 2026-12-24. All quantitative claims refer to the synthetic lab.

- [BIP 174](https://github.com/bitcoin/bips/blob/master/bip-0174.mediawiki), Specification, global unsigned transaction and input maps. The standardized container carries transaction data. Recipient approvals, fee caps and reuse policy are specific to this project.
- [embit 0.8.0](https://pypi.org/project/embit/0.8.0/), release files and installed embit/psbt.py, PSBT.parse, tx and write_to. Parsing and canonical reconstruction use the library. The local policy deliberately admits fewer cases than the standard.
- [SQLite transaction language](https://www.sqlite.org/lang_transaction.html), section 2.2, and [Atomic Commit in SQLite](https://www.sqlite.org/atomiccommit.html), introduction. Write acquisition can fail. Local rollback was exercised by an aborting trigger. Power loss, filesystem faults and distributed storage were not tested.
- Run `python demo.py`. Labels live in fixtures.py and demo.py. results/observations.csv lines 2–4 are the positive cases, 5–21 the other single submissions, and 22–23 the two prior-use cases. Compare expect against parse, recipient and policy. The summary reports median review time for 22 local calls including SQLite commit, excluding setup. The sample is unsuitable for throughput forecasting.
- Run `python -m unittest -v`. test_concurrent_reviews, test_rollback_after_spend_before_audit and test_corrupt_history_stops_review test single-store exclusion, atomic rollback and a changed audit record. The design assumes a trusted store and funding snapshot. It provides no on-chain verification or proof of authorization in the wider organization.
