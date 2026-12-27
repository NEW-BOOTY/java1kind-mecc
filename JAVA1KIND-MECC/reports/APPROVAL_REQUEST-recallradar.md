# EXECUTION AUTHORIZATION REQUEST — PENDING

Copyright © Devin B. Royal. All Rights Reserved.

**Status: PENDING. This document authorizes nothing.** No approval
record has been created, no approval token exists, and
`execution.discovered_projects` remains BLOCKED in the capability
registry. Granting this request requires Devin B. Royal's explicit,
separate decision. Machine-readable form:
`reports/approval-request-recallradar-latest.json`.

## The request

| Field | Value |
|---|---|
| Project | RecallRadar — `/home/hatch/workspace/recallradar` |
| Operation | `test` (pytest, via the python.pytest adapter) |
| Source digest (original, at snapshot) | `7fcef17e13346c9a8d45de3a6c5b3182279921e3a5d152ae76769af824dc5950` |
| Snapshot digest | `f22f190f9feac4626dc41e98e0c8f20726058fca6596521d7a7b205058e86d30` |
| Snapshot location | `JAVA1KIND-MECC/build/snapshots/f22f190f9feac462` (46 files, verified) |
| Executed tree | the snapshot's `tree/` — mounted read-only at `/project`; the original is never mounted |
| Exact command (in sandbox) | `/mecc/venv/bin/python -m pytest -p no:cacheprovider /project` |
| Working directory | `/work` (designated writable work dir; the only writable path) |
| Runtime environment | PATH=/usr/local/bin:/usr/bin:/bin:/mecc/venv/bin, HOME=/work, LANG=C.UTF-8 (exhaustive — nothing else is passed) |
| Network policy | none — dedicated network namespace, loopback down |
| Filesystem policy | snapshot read-only at /project; /work writable; host filesystem not present in the chroot rootfs; only the MECC venv exposed (read-only, at /mecc/venv) |
| Resource limits | concurrency 1 · host memory floor 256 MB · estimated need 256 MB · disk floor 1.0 GB · timeout 600 s |
| Plan digest (if approved as prepared) | `0b98ef9c5f336f82065cb60ea7e563ae3d5442281ecd1a9f44abf84a34826f48` |

## Expected outputs

- pytest results on captured stdout, stored in the execution evidence
  bundle (RecallRadar's suite: `tests/test_core.py` with fixtures;
  22 tests were reported passing in the project's own environment —
  the sandbox result is whatever it measurably is, including failures
  caused by the absent network).
- Any files the tests write are confined to the work directory.
- One evidence bundle under `JAVA1KIND-MECC/artifacts/evidence/`.

## Security risks

- First real project code to execute inside MECC. The sandbox is
  assessed and hardened (Phase 3 assessment + Phase 4 hardening
  tests), but it is supervised by a root process on a shared VM — it
  is not a separate machine.
- `src/recallradar/ingest.py` targets an external API in production
  paths; with no network it fails safely, but test behavior may differ
  from the project's own environment for that reason.
- Memory is monitored (peak RSS in the evidence bundle), not
  kernel-capped; the run is bounded by the host floor, the estimate
  gate, and the 600 s timeout.
- The approval, if granted, binds to the snapshot above: any later
  change to the original does not alter what runs — and any change to
  the plan or snapshot invalidates the approval.

## Rollback procedure

1. Delete the execution work directory
   (`JAVA1KIND-MECC/build/sandbox-work/<approval-id>`) — it is the only
   place execution can write.
2. Optionally delete the snapshot
   (`JAVA1KIND-MECC/build/snapshots/f22f190f9feac462`).
3. Nothing else exists to roll back: the original project is
   byte-identical (source-digest verified), and no configuration,
   service, or deployment state is touched.

## What granting means

If you approve, I will create the plan-bound approval record for
exactly this plan digest (single-use, 60-minute expiry), execute it
once through the Phase 3 path, and report the evidence bundle —
results, peak RSS, artifacts — whatever they show.

Copyright © Devin B. Royal. All Rights Reserved.
