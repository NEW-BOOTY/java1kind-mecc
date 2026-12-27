# JAVA1KIND MECC — First-Execution Candidate Evaluation (Phase 4)

Copyright © Devin B. Royal. All Rights Reserved.

- **Date:** 2026-10-27. Read-only inspection of the discovered
  inventory (registry + manifest/facet analysis + targeted greps).
  Nothing was executed. Scoring weighs execution safety first, then
  reproducibility.

## Measured inventory (Python projects)

| Project | Files | Size | Declared deps | Network deps | Tests | Cred hints | Ext. services |
|---|---|---|---|---|---|---|---|
| recallradar | 46 | 920 KB | **0** | none | yes (test_core.py + fixtures) | none | none |
| java1kind-ai-bridge-build | 132 | 1.3 MB | 0 | none | yes (9 files) | none | none |
| auricore-enterprise | 191 | 901 KB | 0 (root) | none | yes (20 files) | none | none |
| revenue-sentinel-pkg | 258 | 1.1 MB | 0 | none | yes (10 files) | none | docker-compose |
| java1kind-autofinish-build | 1800 | 38 MB | 0 | none | yes (61 files) | none | none |
| nexus-7 | 17 | 195 KB | 1 (pydantic) | none | yes (1 file) | none | none |
| revenue-sentinel | 376 | 1.7 MB | 9 | fastapi, httpx, uvicorn | yes (10 files) | **.env present** | none |
| find-my-money | 62 | 585 KB | 25 | fastapi, httpx, uvicorn | yes (2 files) | none | docker-compose |

## Ranking

**1. recallradar — recommended first qualification candidate.**
Zero declared dependencies and a stdlib-only engine: there is nothing
to install and nothing to resolve, which removes the largest class of
first-run risk and makes the run reproducible by construction (no
lockfile exists, but with zero dependencies there is nothing for a
lockfile to pin). Small tree, fixture-based tests, no credential
hints, no external-service manifests, no containers. Known risks,
recorded: `src/recallradar/ingest.py` performs network calls in
production paths — inside the sandbox the network namespace has no
connectivity, so any such call fails safely and visibly; the `web/`
Astro subdirectory is inert for a Python test run. Expected memory:
low–medium (adapter estimate 256 MB class); filesystem needs are the
read-only snapshot plus the work directory.

**2. nexus-7 — smallest, but blocked on one dependency.**
17 files / 195 KB and a single-file engine make it the easiest tree
to reason about, and it has tests and no network deps or credential
hints. However its one dependency, pydantic, is **not present in the
MECC sandbox venv** (verified), and MECC installs nothing — its test
run would fail at import unless a separate decision extends the
sandbox environment. That makes it a worse *first* run than a
zero-dependency project despite its size.

**3. auricore-enterprise — strong test count, worse fit.**
Zero root-level declared dependencies and the most test files (20),
but: its real manifest is nested (`AURICORE/pyproject.toml`), so
MECC's root-level adapter detection finds no Python adapter for the
tree as-is; it is a security-sensitive vault product, raising the
consequence of any surprise; and at 191 files its snapshot is larger
to verify. A reasonable second or third qualification, not the first.

Not shortlisted: revenue-sentinel (network server stack plus a live
`.env`), find-my-money (25 dependencies + web stack + compose),
revenue-sentinel-pkg (compose service dependency),
java1kind-autofinish-build (1,800 files / 38 MB — far too large for a
first run), java1kind-ai-bridge-build (operationally sensitive Bridge
build tree; keep the first qualification away from live
infrastructure code).

Copyright © Devin B. Royal. All Rights Reserved.
