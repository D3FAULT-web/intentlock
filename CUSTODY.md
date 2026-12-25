# Custody guide • 2026-12-26-B

## Decision and scope

A treasury reviewer needs a definitive answer after losing a reply. Yesterday's client could rewind both SQLite files with one backup operation. A format parser cannot detect this. Single-store and paired local ledgers are the controls. Success requires zero second matches on desk restore, explicit catch-up, refusal on a fork or a missing vault and one winner under contention. A complete rewind is retained as a known failure. This is a synthetic prototype. A pilot requires independently retained freshness evidence and deployment review. Production validation is absent.

The desk holds an unsigned receipt (lineage, sequence, tip). The custodian owns the only authoritative pair. Only the trusted custodian administers approvals through intentlock.py. The desk submits one JSON frame on stdin through a fixed command. No paths, policy, executable names or caller claims come from the frame. The service accepts check and sync only. Linux account isolation and pinned application files are the boundary. SUDO_UID is a consistency check under that launcher. Anyone already running as the custodian can fabricate it.

## Decision path

1. Validate owner and invoking UID, read at most 9,217 bytes including the overflow sentinel, reject duplicate fields, unknown operations and extra keys. The input deadline is three seconds. A timeout or any missing response means stop.
2. Lock replica then authority with BEGIN IMMEDIATE. Replay and recompute decisions, verify the replica prefix, compare lineage and the supplied tip at its exact position. No unlock occurs between position validation and writing. AHEAD, FORK and LINEAGE require investigation. A stale replica needs custodian recovery before even a desk sync.
3. A check requires equality with the current position. A shorter valid prefix can only sync. Sync returns a position without replaying an approval to the caller. A check commits the authority before the replica. A crash can leave a gap. No successful check response precedes both commits.
4. Use stable request IDs of up to 43 ASCII letters, digits, underscores or hyphens. Reserve the desk- prefix in the admin namespace. Collisions cause a conflict or duplicate. Checks consume a maximum of 4,096 input bytes. The allowed profile is the narrow 159-byte PSBTv0 in policy.py. It assumes the approved input value and scripts are trustworthy. No chain state, ownership or actual spend is verified.

The desk can choose older receipts, suppress replies, exhaust resources or consume valid synthetic approvals. It cannot reopen a spent approval while the authoritative history survives. A dishonest desk can hide a vault rewind by presenting a matching old receipt. A malicious administrator, compromised OS, replacement of all evidence or a forged UI is outside coverage. Hash links provide consistency only. There is no remote witness or independently authenticated receipt.

## Self-host in an isolated disposable Linux lab

Use two distinct non-root accounts, ildesk and ilvault. Keep code, venv and all parents under administrator control, readable and executable by both but writable by neither. Use an isolated CPython 3.12 environment with the README lock. Keep the vault on trusted local disk outside desk backups. Give ilvault a 0700 directory at /var/lib/intentlock. No shared writable ancestors, network mounts or inherited privileged groups. Disable network for the lab. Do not deploy this example on a treasury host.

As ilvault from the trusted project directory with its venv active, initialize **once** on empty fixture storage.

```bash
umask 077
gate=(python intentlock.py --local /var/lib/intentlock/desk.db --witness /var/lib/intentlock/log.db)
"${gate[@]}" init
"${gate[@]}" install admin1 examples/approval.json > /var/lib/intentlock/start.json
```

Provision the start receipt separately to ildesk as start.json. For a trusted existing v2 pair, freeze writers, verify both files and compare the audit tip with previously retained evidence before moving them together. Use only lineage, seq and tip from the verified audit for provisioning. Do not initialize over a gap or downgrade to the single-store schema.

An administrator can stage this fixed executable at /opt/intentlock/review, mode 0755, root owned. Replace 2101 and 2102 with the verified numeric IDs of ilvault and ildesk respectively. Use a read-only install at /opt/intentlock with .venv under it. The isolated interpreter adds only the trusted project directory to the front of its import path.

```sh
#!/bin/sh
set -eu
cd /
umask 077
exec /opt/intentlock/.venv/bin/python -IB -c 'import sys; sys.path.insert(0,"/opt/intentlock"); import custody; sys.exit(custody.main())' serve 2101 2102 /var/lib/intentlock/desk.db /var/lib/intentlock/log.db
```

Example sudoers entry for review by the lab administrator. Require env_reset, no SETENV grants, no wildcard rules, interpreter access or other routes to ilvault. Validate with visudo and test the effective permissions on the target host. The empty argument string matters.

```text
ildesk ALL=(ilvault) NOPASSWD: NOSETENV: /opt/intentlock/review ""
```

From a private ildesk directory, with trusted paths and synthetic examples, run the following individually. Inspect every response. Preserve earlier receipts separately. Never overwrite a receipt with a STOP.

```sh
umask 077
python /opt/intentlock/custody.py check start.json r1 batch12 /opt/intentlock/examples/example.psbt > first.json
python /opt/intentlock/custody.py sync start.json > current.json
python /opt/intentlock/custody.py check current.json r1 batch12 /opt/intentlock/examples/example.psbt
```

Client exit 0 indicates MATCH or SYNCED. Exit 1 includes DUPLICATE, REUSED and policy denials. Exit 2 indicates STOP or usage failure. The internal serve command exits zero for delivered JSON including STOP. Never infer approval from a process exit alone. Persist the latest position from valid responses by writing a new private file, flushing and atomically renaming it. Serialize desk writers. The example retains separate files. After an uncertain reply, sync from the last known position and retry the identical request. Inspect the privileged audit to resolve DUPLICATE. A new request must not be used to infer the outcome of the first.

## Operations and verification

- Inspect the privileged audit with `"${gate[@]}" audit`. It provides request, result, input digest and tip. Failed envelope checks and syncs do not write journal events. Count those from the caller and sudo logs separately. Restrict log access and exclude raw inputs. Alarm on any divergence, missing file, recurring stale result or unexpected REUSED.
- Set per-account process, CPU, memory and disk limits externally. Rate-limit access before any pilot. There is no built-in quota across processes. SQLite waits up to three seconds per lock and the desk waits ten seconds for the subprocess. An interrupted command can still commit. Full replay is linear, capped at 1,024 events. Warn at 800 and freeze new work before the limit. No pruning, automatic rotation or cross-lineage replay protection exists.
- Stop all writers for cold backups. Preserve both files together and retain a current tip separately from both restore domains. Compare the last known position before resuming. For a lagging replica only, verify the authority independently, run `"${gate[@]}" recover` and audit again. For vault loss, ahead receipt, fork or missing proof, quarantine and reconcile externally. Never reset to regain availability.
- To roll back software, freeze access, copy the current pair, verify the audit and disable desk access until a compatible reviewed version is available. Never roll back the databases with the binary. Review parser releases monthly, rerun all fixtures on dependency or policy changes and rehearse recovery quarterly. No signing integration.
- CI uses a disposable second UID via sudo in uid_drill.py to check plain file access, caller matching and a transported review. The runner has broader privileges than a desk. This does not install or validate a site's sudoers policy. The local demo and timing trials use --lab-pair under one UID. Never grant sudo access to the lab mode. No containers are required.
