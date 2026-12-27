# MECC — Build & Deploy Report
Copyright © 2026 Devin B. Royal. All Rights Reserved.

## Live platform
- URL: https://mecc.java1kind.xyz/
- Worker: `j1k-mecc`, route `mecc.java1kind.xyz/*`, proxied AAAA DNS
  (deploy state in `deploy-state.json`).
- Storage deviation (evidence-forced, parent-confirmed): creating a
  dedicated `j1k-mecc` D1 failed with Cloudflare API 403, error 7406
  "System limit reached: databases per account (10)". No D1 was deleted.
  MECC binds the shared `j1k-ai-bridge` D1
  (58d33597-3961-4ebb-9952-b5b03ff490b4) using ONLY `mecc_`-prefixed
  tables (`mecc_users`, `mecc_sessions`, `mecc_records`,
  `mecc_audit_log`), isolated from the host platform's tables.
  Deployed via `deploy_mecc.py` (mirrors `deploy_platform.py` otherwise).
  Migrate to a dedicated D1 if a slot frees up.

## Workflow (real, safe)
Client creates an orchestration plan (steps + dependencies + optional
approval gates), approves/rejects gates, and runs SAFE built-in static
checks as persisted jobs with history: plan validation, dependency
cycle detection, topological order, critical path, gate/blocked-step
analysis, risky-step gating scan, readiness scoring (0–100).
No client code execution; every job result carries `executedCode: false`.
Auth: PBKDF2, hashed session tokens, HttpOnly Secure SameSite=Lax
cookie, CSRF on mutations, login throttling, tenant isolation by
user_id on every query. Unique black/gold/silver + red gated-graph hero.

## Truthful status
MECC Phases 3–4 proven on synthetic fixtures only; no discovered
project executed or modified; discovered-project execution BLOCKED.
Stated on the landing page and in `/health`
(`mode: static-checks-only`, `discoveredProjectExecution: BLOCKED`).
See `AUDIT.md`.

## Evidence
- Tests: `node tests.mjs` — 9/9 pass (valid gated plan, cycle,
  pending/rejected gates, risky ungated step, missing owner/estimate,
  structural errors, branching DAG critical path, gate normalization,
  password hashing).
- Live journey (2026-12-12, against the deployed worker + real D1):
  VM egress could not reach the new hostname (curl HTTP 000 / empty
  reply for ~10 min, TLS handshake dies at the egress proxy) while
  external fetch returned /health 200 — the known new-hostname egress
  artifact. The journey therefore ran through a temporary token-gated
  in-worker self-test that invoked the real HTTP handlers and D1, and
  was then removed and the clean worker redeployed (self-test URL
  verified 404 afterward; /health and landing re-verified live).
  Results: register 200; create plan 201; run checks with gate pending
  200 (readiness 85/100, not ready); gate approve 200; run checks
  approved 200 (90/100, all gates approved, acyclic, no code executed);
  second plan gate reject 200; run rejected 200 (75/100, error finding);
  cycle plan 200 (55/100, cycle a -> b -> a); unknown-dependency 400;
  non-gate step decision 400; bad CSRF 403; logout 200; records while
  logged out 401; login again 200; persistence: 2 plans + 4 check jobs
  with gate states approved/rejected intact; audit trail present;
  second client: 0 records, running/gating first client's plan 404
  (tenant isolation). Test accounts are @example.com self-test users.
- /health live: {"status":"ok","service":"mecc","platform":"MECC",
  "mode":"static-checks-only","discoveredProjectExecution":"BLOCKED"}

## Package
- ZIP: `~/workspace/functional-platforms-20261212/zips/mecc.zip`
- SHA-256: recorded in the project REPORT.md after packaging (this file).

## Limitations
- Static checks only; a passing check is not a build/test/deploy result.
- Shared host D1 (prefixed-table isolation) until a D1 slot frees up.
- $0 spend; no external sends; main site untouched.

Copyright © 2026 Devin B. Royal. All Rights Reserved.

ZIP SHA-256 (packaged 2026-12-12): 185281d43fb0bee49533baab40cb601258366869383e2098ee29c83b4355d681
