# JAVA1KIND™ MECC — Muse Engineering Command Center

Copyright © Devin B. Royal. All Rights Reserved.

Phase 1: a modular, resource-aware engineering command center for the
JAVA1KIND ecosystem on this Linux VM. Stdlib-only CLI core; the only
third-party code lives in the MECC venv (pytest, coverage, bandit,
pip-audit — exact pins in `config/requirements-pinned.txt`).

## Quick start (no Docker)

```sh
cd /home/hatch/workspace/JAVA1KIND-MECC
bash automation/init_mecc.sh     # idempotent setup + doctor smoke check
bin/java1kind help
bin/java1kind doctor             # environment health
bin/java1kind projects           # read-only project discovery -> projects/registry.json
bin/java1kind analyze recallradar
bin/java1kind test               # MECC self-tests
bin/java1kind security           # bandit + pip-audit + secret scan (MECC itself)
bin/java1kind sbom               # CycloneDX SBOM of the MECC venv -> artifacts/
bin/java1kind report             # aggregated engineering report -> reports/
```

Phase 2 additions:

```sh
bin/java1kind resources          # memory/CPU/disk, floor, recovery scan
bin/java1kind capabilities       # capability registry -> config/capabilities.json
bin/java1kind plan <project>     # proposed test plan — never executes
bin/java1kind readiness <project>   # enterprise readiness (evidence-based)
bin/java1kind commercial <project>  # commercialization readiness (evidence-based)
bin/java1kind synergy            # proposed platform integration graph
bin/java1kind sbom <project>     # manifest-derived inventory (INCOMPLETE_RESOLUTION)
bin/java1kind analyze <project>  # now includes build/CI/container/license facets
```

Security evidence now reports PASS / FAIL / WARNING / NOT_TESTED /
NOT_AVAILABLE / BLOCKED per check — a missing scanner can never yield a
PASS. All subprocess work runs through the resource-aware execution
engine (`src/java1kind_mecc/executor.py`): memory floor, concurrency 1,
timeouts with process-group cancellation, allowlisted executables only,
and an operation journal (`logs/operations.jsonl`) with interrupted-run
recovery.

Phase 3 additions (controlled execution — synthetic fixtures only in
this phase; discovered projects are NOT executed):

```sh
bin/java1kind exec-plan <path>   # adapter-bound execution plan + digest
bin/java1kind approve <path>     # issue a plan-bound, expiring, single-use approval
bin/java1kind execute --approval <id>   # sandboxed execution + evidence bundle
bin/java1kind gate               # security gate policy over latest evidence
bin/java1kind release-check <path>      # commercial release qualification
bin/java1kind audit              # verify the hash-chained operation journal
```

Approvals bind project, operation, exact command, environment,
filesystem/network policy, resource limits, and the project's source
digest — changing the plan or any source file invalidates them.
Execution runs only inside the assessed sandbox (namespaces + chroot
rootfs, project read-only, network namespace with no connectivity;
see `reports/ISOLATION_ASSESSMENT.md`). Evidence bundles carry locally
generated SHA-256 hashes and state plainly that they are not signed
attestations.

Phase 4 additions (qualification preparation — discovered projects
are still NOT executed):

```sh
bin/java1kind snapshot <path>          # immutable, verified source snapshot
bin/java1kind qualify-request <snapshot-dir>
                                       # PENDING authorization request —
                                       # creates no approval, authorizes nothing
```

Snapshots live under `build/snapshots/<digest>/`: deterministic
content digest, permission bits preserved, unsafe symlinks,
hardlinks, and special files rejected at capture. Plans built from a
snapshot bind to the snapshot digest, so the exact approved bytes are
the bytes the sandbox would mount — later changes to the original
project are drift, visible in the digests, never silently executed.

## Rules baked into the code

- Concurrency limit **1** (`config/mecc.json`) — the VM has 2 vCPU / ~8 GB RAM, no swap.
- Discovered projects are **never** modified, built, or executed in Phase 1:
  `build`, `package`, and `test <project>` return BLOCKED (exit 3).
- Invalid input returns exit 2; a missing required tool returns exit 4.
  Nothing silently succeeds.
- Every invocation appends a structured JSON line to `logs/mecc.log`;
  arguments pass through a secret redactor first.
- The VM runs as root: path restrictions here are procedural discipline,
  not isolation. Third-party build scripts are treated as untrusted.

## Layout

`bin/` CLI entry · `src/java1kind_mecc/` modules (doctor, discovery,
analyze, security_scan, resources, logutil, cli) · `config/` settings +
pinned requirements · `projects/` registry · `tests/` self-tests ·
`reports/` JSON/Markdown evidence · `artifacts/` SBOM · `logs/` audit log ·
`docs/` installation manifest, recovery, qualification report ·
`automation/` init/recovery script · `venv/`, `cache/` disposable.

See `docs/PHASE1_QUALIFICATION_REPORT.md` for acceptance evidence.

Copyright © Devin B. Royal. All Rights Reserved.
