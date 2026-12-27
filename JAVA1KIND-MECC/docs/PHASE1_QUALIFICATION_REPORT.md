# JAVA1KIND MECC — Phase 1 Qualification Report

Copyright © Devin B. Royal. All Rights Reserved.

- **Date:** 2026-10-27
- **Scope:** Phase 1 Implementation Authorization only. Nothing outside it was done.
- **Verdict: PHASE 1 ACCEPTANCE — PASS** (all 8 required acceptance tests, evidence below).
  This qualifies the command center for its Phase 1 scope — diagnostics,
  project discovery, analysis, self-testing, security self-assessment, and
  reporting. It is **not** a production-readiness claim for later-phase
  capabilities (build factory, external-project security scanning, release
  packaging), which remain BLOCKED or NOT TESTED by design.

## Deliverables

| Required | Delivered |
|---|---|
| Working MECC CLI | `bin/java1kind` — doctor, projects, analyze, test, security, sbom, verify, report, help; build/package present but BLOCKED (exit 3) |
| Installation manifest | `docs/INSTALLATION_MANIFEST.md` + exact pins in `config/requirements-pinned.txt` (35 packages) |
| Project discovery report | `reports/PROJECT_DISCOVERY_REPORT.md` + `projects/registry.json` (47 projects) |
| Test results | `reports/test-latest.json` — 11/11 PASS via `java1kind test` |
| Security assessment | `reports/security-latest.json` — see Findings |
| Resource utilization report | `docs/RESOURCE_UTILIZATION_REPORT.md` |
| Recovery documentation | `docs/RECOVERY.md` + `automation/init_mecc.sh` (tested, see test 8) |
| Final Phase 1 qualification report | this file |

## Acceptance tests — evidence

1. **CLI commands execute correctly — VERIFIED.** Every command was run
   end-to-end in this session; outputs are in `reports/*-latest.json`.
   Self-test suite: **11/11 pytest tests PASS** (also the acceptance harness
   for items 3–6 below).
2. **Existing projects remain unchanged — VERIFIED.** Aggregate SHA-256 of
   all dependency manifests under `~/workspace` (depth ≤3, MECC excluded) is
   identical before and after Phase 1:
   `7e626a6b6e663bd55c0eb9af209649bd93eac2763d4f6dc2de98915b4014e056`.
   `git status --porcelain` for both git projects (waiverdesk, recallradar)
   is byte-identical to the pre-Phase-1 baseline. The only new top-level
   entry in the workspace is `JAVA1KIND-MECC` itself.
3. **Project detection works — VERIFIED.** Discovery found 47 projects;
   recallradar detected as node+python with tests and git; waiverdesk as
   node with tests and git. Empty directories report 0 files; manifest-less
   projects report `unknown` rather than a guessed type.
4. **Invalid inputs produce controlled errors — VERIFIED.** Missing
   argument, nonexistent path, and out-of-workspace path (`/etc`) all exit 2
   with a structured error; unknown commands exit 2; external
   test/build/package exit 3 (BLOCKED); missing tool exits 4.
5. **Logs contain no credentials — VERIFIED.** `logs/mecc.log` (51+
   structured JSON entries) passes both the built-in secret scan and an
   independent grep for key/token patterns: **0 matches**. Arguments are
   redacted before logging (unit-tested with a fake token, which does not
   appear in the log).
6. **Resource limits are respected — VERIFIED.** Concurrency is 1 in
   config, enforced by sequential execution, and asserted by a unit test.
   Memory was checked before every install (floor 256 MB; readings
   405–874 MB, never breached). No swap created, no background processes
   left running.
7. **Reports accurately reflect executed operations — VERIFIED.** Report
   statuses are copied from the underlying tool runs (test exit codes,
   scanner JSON). The engineering report upgrades nothing: sections read
   VERIFIED only where the underlying report says so, NOT TESTED where no
   report exists.
8. **Restorable after runtime replacement — VERIFIED (simulated).** A copy
   of the tree without `venv/` was placed in /tmp and restored with
   `automation/init_mecc.sh`: the venv was rebuilt from the pinned
   requirements, `doctor` returned VERIFIED, and the self-tests passed
   11/11 in the restored copy. A second init run correctly skipped the
   install (idempotent). The scratch copy was deleted afterwards.

## Security findings (honest)

- **pip-audit:** 36 dependencies checked, **0 vulnerable** — after remediation:
  the venv's bundled pip 24.0 initially showed **12 known vulnerabilities**;
  venv pip was upgraded to pinned **26.2.2** (venv only; system pip
  untouched, not authorized) and the re-scan is clean.
- **bandit (MECC source):** 0 HIGH, 0 MEDIUM, **5 LOW** — all
  B404/B603 subprocess notices in `cli.py` / `security_scan.py`. Accepted
  with rationale: every subprocess call uses a fixed argument list pointing
  at the MECC venv's own tools; there is no `shell=True` and no untrusted
  input is concatenated into a command. Re-review if that ever changes.
- **Secret scan:** 52 MECC files scanned in the final run (src, config,
  docs, logs, reports), **0 findings**.
- **NOT_AVAILABLE scanners:** gitleaks, trivy, syft, semgrep — not installed
  (Tier B was not part of this authorization). Their absence proves nothing
  and is reported as such everywhere.
- **Isolation disclaimer (per authorization):** the VM runs as root, so
  MECC's path restrictions are procedural discipline, not complete
  isolation. Third-party build scripts remain untrusted and are not
  executed in Phase 1.

## Known limitations

- Coverage measurement covers modules imported in-process (90% on those);
  CLI code exercised through subprocesses is verified by behavior (exit
  codes + JSON), and its line coverage is **NOT MEASURED** — reported, not
  hidden.
- Discovery is manifest-based at depth ≤2 with a 20,000-file-per-project
  cap (truncation is flagged in the registry when hit).
- Memory headroom is thin (405–874 MB available of 7.7 GB, no swap) —
  later phases that add heavy tools (e.g. semgrep, Playwright) need a
  fresh resource gate first.

Copyright © Devin B. Royal. All Rights Reserved.
