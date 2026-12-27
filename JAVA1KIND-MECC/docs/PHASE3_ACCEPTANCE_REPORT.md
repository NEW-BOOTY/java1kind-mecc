# JAVA1KIND MECC — Phase 3 Acceptance Report

Copyright © Devin B. Royal. All Rights Reserved.

- **Date:** 2026-10-27
- **Scope (directive §11):** execution infrastructure developed and
  tested on **synthetic fixtures only**. No discovered project was
  executed, approved, or modified. No tools installed, no system
  configuration changed, no network services deployed, no security
  policy relaxed.
- **Verdict: PHASE 3 ACCEPTANCE — PASS** for the Phase 3 scope, with
  the isolation verdict stated precisely below. This is not a
  production-readiness claim.

## Baseline (directive §1)

24/24 tests, inventory identical to pins, capability registry present
(21 entries), resource engine probed live (impossible floor and
non-allowlisted executable both BLOCKED). Integrity vs the Phase 2
baseline: manifests and both git statuses identical; one attributed
addition — the owner's parallel `java1kind-global-advertising-v1`
workstream directory. Fresh Phase 3 baseline recorded
(`reports/PHASE3_BASELINE.md`). At Phase 3 close, projects are
verified **unchanged against the Phase 3 baseline** (manifests, both
git statuses, top-level listing all identical).

## Isolation verification results

Full detail: `reports/ISOLATION_ASSESSMENT.md`. Demonstrated on
synthetic fixtures: network unreachable inside the sandbox (Errno
101); project bind-mounted read-only (writes EROFS, host fixture
byte-identical afterwards); host filesystem not visible inside the
chroot rootfs; host processes cannot be signalled from the pid
namespace; designated work dir writable with artifacts persisting for
evidence hashing. Limitations, recorded not hidden: fresh /proc mount
is denied (the sandbox ships no /proc contents instead); cgroup
`memory.max` writes are denied, so memory enforcement is engine-level
(floor + estimate + monitored peak RSS + timeout), not a kernel cap;
the sandbox exposes host /usr, /lib, /lib64 read-only.

**Two real bugs were found and fixed by testing, not assumed away:**
(1) `unshare` without `--fork` makes the first child PID 1 of the new
pid namespace — when it exits, the namespace dies and subsequent forks
fail with ENOMEM; the backend now always forks. (2) The merged-usr
layout requires /bin and /sbin symlinks inside the rootfs, added to
the rootfs builder. A third find: scanner JSON outgrew the executor's
20 KB log-oriented capture cap and truncated into "unparseable" output
— managed scanner runs now get a 2 MB capture budget.

## What was built

- **Execution authorization** (`approvals.py`): plans bind project,
  operation, exact executable+args, cwd, allowlisted environment
  (values hashed in the record), fs/network policy, resource limits,
  timeout, and a content digest of the project tree. Approval records
  are expiring, single-use by default, stored under
  `security/approvals/`, and validated again at execution time; any
  plan or source change invalidates them.
- **Sandbox backend** (`sandbox.py` + `build/sandbox_exec.sh`):
  user+mount+network+pid namespaces + chroot rootfs, project ro at
  /project, one writable /work, only the MECC venv exposed at
  /mecc/venv, scrubbed environment. Runtime probe precedes every
  execution; probe failure means BLOCKED, never a fallback.
- **Adapters** (`adapters.py`): python.pytest (ACTIVE_SANDBOX),
  node.npm_test (ACTIVE_SANDBOX with node_modules present, else
  PLANNING_ONLY), typescript.tsc (project-local only, else
  NOT_AVAILABLE), java maven/gradle, rust cargo, go — planning and
  detection, NOT_AVAILABLE because those toolchains are not installed
  and installing them is not authorized.
- **Scheduler upgrades** (`executor.py`): preflight resource
  estimation, disk-space protection (configurable floor, production
  1.0 GB), runtime process-tree RSS monitoring with peak recorded,
  and a hash-chained operation journal (`java1kind audit` verifies it;
  tampering is detected by test).
- **Evidence bundles** (`evidence.py`): per-execution JSON under
  `artifacts/evidence/` with digests, authorization reference,
  toolchain versions, timestamps, exit status, resource utilization,
  and SHA-256 artifact inventory — labelled inside the bundle as
  locally generated hashes, **not** signed attestations.
- **Security gates** (`gates.py`, `config/security_gates.json`):
  policy-driven verdicts; a required NOT_AVAILABLE check yields a
  NOT_AVAILABLE gate, never PASS. Current gate over MECC evidence:
  **WARNING** (bandit LOW only; Tier B absent and not required by the
  current policy).
- **Synergy extension**: shared_deployment, shared_build_system, and
  api_contract_proposed edges added on their own evidence, with an
  explicit rule that shared dependencies alone do not prove
  compatibility. Current graph: 50 projects.
- **Release qualification** (`release-check`): technical readiness
  criteria separated from market demand, which is always NOT_TESTED —
  and test/security evidence for discovered projects is NOT_TESTED
  because none has been authorized to run.

## Files created

`src/java1kind_mecc/{adapters,approvals,sandbox,execute,evidence,gates}.py`,
`build/sandbox_exec.sh`, `config/security_gates.json`,
`tests/test_phase3.py`, `reports/{PHASE3_BASELINE,ISOLATION_ASSESSMENT,RECOVERY_VERIFICATION_PHASE3}.md`,
plus generated state (approvals/evidence from fixture tests,
`build/sandbox-rootfs/` skeleton, `build/sandbox-work/`).

## Files modified

`src/java1kind_mecc/{executor,cli,capabilities,synergy,readiness,security_scan}.py`
(capture-budget fix), `config/mecc.json` (version 0.3.0-phase3,
min_disk_free_gb), `tests/test_phase2.py` (two executor calls updated
for the Phase 3 disk-guard parameter — the control itself unchanged),
`README.md`.

## Tests

**36/36 PASS** in the live tree (11 Phase 1 + 13 Phase 2 + 12 Phase 3)
and **36/36 PASS** in the restored recovery copy. Phase 3 tests cover:
approval lifecycle/expiry/single-use, source- and plan-modification
invalidation, symlink-escape flagging, unknown-approval BLOCKED,
sandboxed end-to-end execution with in-sandbox isolation assertions
(project read-only, network blocked, host invisible, work writable),
sandbox timeout with process-tree termination, journal hash-chain
integrity and tamper detection, RSS/disk/estimate preflight evidence,
adapter activation rules, gate verdict rules, release-qualification
honesty, and synergy deployment edges.

## Security findings

MECC self-scan after Phase 3: overall **WARNING** — bandit 14 LOW
subprocess notices (new modules included; 0 HIGH/MEDIUM), pip-audit
PASS, secret scan PASS (0 findings in 211 files). Tier B scanners
remain NOT_AVAILABLE (not installed in this phase, per directive §7).

## Resource measurements

MemAvailable ranged ~0.55–1.0 GB during Phase 3 work (floor 256 MB
never breached; concurrency 1 throughout). Disk free ~138 GB on the
workspace volume. Fixture sandbox run peak RSS is recorded per
execution in its evidence bundle. MECC tree: 67→68 MB.

## Capability registry changes

21 → **26 capabilities**. New: execution.authorization (VERIFIED),
execution.sandbox (VERIFIED, fixtures), execution.discovered_projects
(AVAILABLE backend / authorization **BLOCKED** / NOT_TESTED),
security.gates (VERIFIED), evidence.bundles (VERIFIED).

## Execution capabilities

- **Enabled:** plan-bound, approval-gated, sandboxed execution —
  exercised only on synthetic fixtures in this phase.
- **Still blocked:** execution of any of the 50 discovered projects
  (requires your separate per-project approval); java/go/rust
  toolchains; dependency installation and project lifecycle hooks;
  Tier B scanners; Bridge writes (unchanged).

## Known limitations

Engine-level (not kernel) memory enforcement; /proc cannot be freshly
mounted (mitigated by shipping an empty /proc in the rootfs); sandbox
rootfs exposes system libraries read-only; evidence hashes are
unsigned; single-process concurrency lock (unchanged by design).

## Recommended Phase 4 priorities

1. Your decision on the first real project execution approval — the
   machinery now exists to bind it exactly (project + operation +
   digest) when you choose one.
2. Tier B scanner decision (unchanged from Phase 3 §7 constraint).
3. Kernel-level resource limits if the runtime ever grants cgroup
   controller delegation.
4. Verify api_contract_proposed synergy edges against the actual
   OpenAPI documents before any integration work.
5. Optional: signed evidence (requires an authorized signing key
   decision — until then, bundles stay honestly unsigned).

## Reproducible verification commands

```sh
cd /home/hatch/workspace/JAVA1KIND-MECC
bin/java1kind test                 # 36/36 expected
bin/java1kind audit                # journal INTACT expected
bin/java1kind capabilities         # 26 capabilities
bin/java1kind security && bin/java1kind gate   # WARNING / WARNING
bin/java1kind exec-plan nexus-7    # planning only — no execution
bin/java1kind release-check recallradar
bash automation/init_mecc.sh       # idempotent recovery
```

Copyright © Devin B. Royal. All Rights Reserved.
