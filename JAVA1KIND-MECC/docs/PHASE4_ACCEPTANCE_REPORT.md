# JAVA1KIND MECC — Phase 4 Acceptance Report

Copyright © Devin B. Royal. All Rights Reserved.

- **Date:** 2026-10-27
- **Scope:** qualification planning, snapshot mechanism, isolation
  hardening, synthetic verification. Per the directive, **no
  discovered project was executed**, no approval token was generated
  or consumed, and `execution.discovered_projects` remains **BLOCKED**.
- **Verdict: PHASE 4 ACCEPTANCE — PASS.** MECC stops at the
  authorization boundary, as instructed. This is not a
  production-readiness claim.

## 1. Phase 4 baseline results

36/36 tests; recovery idempotent (doctor VERIFIED); registry intact
with discovered-project execution BLOCKED; isolation probe positive;
authorization controls probed (impossible floor → BLOCKED,
non-allowlisted executable → BLOCKED); config limits confirmed
(concurrency 1, floor 256 MB, disk 1.0 GB); integrity **fully
identical** to the Phase 3 baseline — no concurrent-work deltas this
phase. Recorded in `reports/PHASE4_BASELINE.md`.

## 2. Candidate project ranking

Full analysis: `reports/CANDIDATE_EVALUATION.md` (measured table of
all 8 Python projects). Ranking by execution safety, then
reproducibility:

1. **recallradar** — 0 dependencies, stdlib-only engine, 46 files /
   920 KB, fixture-based tests, no credential hints, no external
   services. Reproducible by construction.
2. **nexus-7** — smallest (17 files), one dependency — but pydantic
   is verified absent from the sandbox venv, so its run would fail at
   import without a separate environment decision.
3. **auricore-enterprise** — 0 root deps, 20 test files, but a nested
   manifest (no root-level adapter), a security-sensitive domain, and
   a larger tree.

## 3. Isolation hardening results

New synthetic tests (all passing) extend Phase 3 coverage:
- **Inherited file descriptors:** two-stage finding — pytest's own
  capture fds are created *inside* the sandbox and are not leaks; a
  clean interpreter at sandbox entry sees **zero** fds beyond stdio
  (asserted in-sandbox via a close_fds child, and probed directly).
- **Mount propagation:** sandbox setup now forces `mount
  --make-rprivate /`; a tmpfs mounted inside a fixture run leaves no
  content and no mount on the host.
- **Host process access:** `/proc` inside the rootfs is empty,
  including from child processes.
- **Path traversal:** host paths (`/etc/passwd`, the workspace) do not
  exist inside the chroot; `../` escapes from /project fail.
- **Resource exhaustion:** estimate/floor/disk preflight blocks are
  asserted; a 120 MB in-sandbox allocation produced monitored peak-RSS
  evidence (≥ 60 MB recorded) — monitoring evidence, explicitly not a
  kernel cap.
- **Interrupted execution:** journal recovery re-asserted for
  execution operations.
- **Snapshot modification attempts:** see §4.

## 4. Snapshot verification results

Mechanism (`snapshots.py`): deterministic manifest digest over
content hashes, sizes, and permission bits; capture **fails** on
escaping symlinks, hardlinked files (st_nlink > 1), and special
files; internal symlinks are preserved; verification recomputes the
full tree digest. One real environment finding, handled deliberately:
on the workspace filesystem, chmod strips special mode bits
(setgid measured: 0o2770 → 0o770 under the workspace, preserved under
/tmp), so snapshots record permission bits only and normalize special
bits out of capture and verification (documented in the module and in
each manifest) — a snapshot can never claim a special bit it lacks.
Fixture tests cover determinism, reuse, tamper detection, all three
rejections, internal symlink preservation, mode preservation, and
original-untouched proof.

**Candidate snapshot (created and verified, original untouched):**
RecallRadar → `build/snapshots/f22f190f9feac462`, 46 files,
snapshot digest `f22f190f9feac462…`, source digest `7fcef17e13…`.
At Phase 4 close the original's source digest still equals the
snapshot's — zero drift.

## 5. Resource assessment

Host floor (256 MB) and concurrency (1) unchanged and probed.
Candidate estimate: 256 MB class (adapter medium), timeout 600 s,
disk floor 1.0 GB — comfortably inside current capacity
(MemAvailable ranged ~0.5–1.04 GB during the phase; disk ~138 GB
free). The standing caveat is repeated in the authorization request:
RSS monitoring is **not** kernel-enforced memory isolation (cgroup
delegation remains unavailable), and no operation whose estimate
exceeds safe capacity will be enabled — the preflight gate enforces
that mechanically.

## 6. Complete test results

**45/45 PASS** in the live tree (11 Phase 1 + 13 Phase 2 + 12 Phase 3
+ 9 Phase 4) and **45/45 PASS** in the scratch recovery copy
(restored from pins; the documented /tmp disk-floor adaptation
applies, as in Phase 3). Operation journal INTACT (140 entries, 119
hash-chained). Discovered projects verified **unchanged** against the
Phase 4 baseline (manifests, both git statuses, top-level listing).

## 7. Security findings

MECC self-scan: overall **WARNING** — bandit 15 LOW (0 HIGH/MEDIUM),
pip-audit PASS, secret scan PASS. Tier B remains NOT_AVAILABLE (not
installed; unchanged policy). Snapshot capture adds a new defensive
property: hardlinks, escaping symlinks, and special files in a source
tree are now refused rather than copied.

## 8. Recommended first execution

**RecallRadar's test suite, from its verified snapshot** — the only
candidate with zero dependencies, fixture-based tests, and no
credential or external-service surface.

## 9. Exact proposed execution command

Inside the sandbox (the only form in which it would run):

```
/mecc/venv/bin/python -m pytest -p no:cacheprovider /project
```

with `/project` bound to the snapshot tree
`build/snapshots/f22f190f9feac462/tree`, cwd `/work`, the scrubbed
3-variable environment, no network, concurrency 1, 600 s timeout,
plan digest `0b98ef9c5f336f82065cb60ea7e563ae3d5442281ecd1a9f44abf84a34826f48`.

## 10. Explicit authorization request

Prepared in full at `reports/APPROVAL_REQUEST-recallradar.md`
(machine-readable: `reports/approval-request-recallradar-latest.json`):
project, source location, source digest, snapshot digest, exact
command, working directory, runtime environment, network policy,
filesystem policy, resource limits, timeout, expected outputs,
security risks, and rollback procedure. **Status: PENDING.** No
approval record exists for RecallRadar (verified by inspection of
`security/approvals/`), and none will be created without your
explicit decision naming this plan.

## Files created / modified

Created: `src/java1kind_mecc/{snapshots,qualify}.py`,
`tests/test_phase4.py`, `reports/{PHASE4_BASELINE,CANDIDATE_EVALUATION,APPROVAL_REQUEST-recallradar}.md`,
the RecallRadar snapshot under `build/snapshots/`, baseline logs.
Modified: `src/java1kind_mecc/{approvals,capabilities,cli}.py`,
`build/sandbox_exec.sh` (rprivate propagation), `config/mecc.json`
(version 0.4.0-phase4), `README.md`. Capability registry: 26 → 28
(snapshot.capture, qualification.requests — both VERIFIED);
`execution.discovered_projects` unchanged: BLOCKED / NOT_TESTED.

## Known limitations & Phase 5 note

Special mode bits are normalized out of snapshots on this
filesystem; kernel memory caps remain unavailable; the sandbox still
exposes system libraries read-only. If the authorization request is
granted, Phase 5 is a single, evidence-reported execution — nothing
in this phase pre-commits it.

## Reproducible verification commands

```sh
cd /home/hatch/workspace/JAVA1KIND-MECC
bin/java1kind test                    # 45/45 expected
bin/java1kind audit                   # journal INTACT
bin/java1kind snapshot recallradar    # VERIFIED, digest f22f190f9feac462…
bin/java1kind qualify-request build/snapshots/f22f190f9feac462
bin/java1kind capabilities            # 28; execution.discovered_projects BLOCKED
bash automation/init_mecc.sh          # idempotent recovery
```

Copyright © Devin B. Royal. All Rights Reserved.
