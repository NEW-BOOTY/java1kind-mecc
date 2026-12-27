# MECC — Functional Client Platform
Copyright © 2026 Devin B. Royal. All Rights Reserved.

Live: https://mecc.java1kind.xyz/ (Cloudflare Worker `j1k-mecc`; storage in isolated `mecc_`-prefixed D1 tables — the account is at its 10-database D1 limit, see REPORT.md)

MECC (Muse Engineering Command Center) as a client platform:
orchestration **plans** with steps/dependencies, **approval gates**
(approve/reject), and **safe built-in static checks** run as persisted
jobs with history — plan validation, dependency cycle detection,
topological order, critical path, gate/blocked-step analysis,
risky-step gating scan, and readiness scoring.

**Truthful limits:** MECC Phases 3–4 were proven on synthetic fixtures
only; no discovered project has been executed or modified, and
discovered-project execution remains BLOCKED. This platform never
executes client code or shell commands. A passing check is not a
build/test/deployment result. See `AUDIT.md`.

## API
- `GET /health` — status, `mode: static-checks-only`,
  `discoveredProjectExecution: BLOCKED`
- `POST /api/register|login|logout`, `GET /api/me`
  (PBKDF2 hashing, hashed session tokens, HttpOnly Secure SameSite=Lax
  cookie, CSRF header on mutations, login throttling)
- `GET /api/records` — your plans + check jobs (tenant-isolated)
- `POST /api/records` (alias `POST /api/plans`) — create a plan:
  `{"name":"...","description":"...","steps":[{"id":"a","title":"...","dependsOn":[],"owner":"...","estimateMinutes":10,"gate":true}]}`
- `POST /api/plans/:id/gate` — `{"stepId":"a","decision":"approved"|"rejected","note":"..."}`
- `POST /api/run` — `{"planId":123}` (or an inline plan) runs static
  checks and persists the job; result includes `executedCode: false`
- `GET /api/audit` — your audit trail

## Run locally (no Docker required)
```sh
node tests.mjs     # plain-node test suite
bash start.sh      # npx wrangler dev with local D1 (creates schema)
```
Docker is optional and never required.

## Deploy
```sh
python3 deploy_mecc.py   # adapted deploy: D1 account limit blocks a dedicated j1k-mecc DB (see REPORT.md)
```

Support: Java1kind@programmer.net

Copyright © 2026 Devin B. Royal. All Rights Reserved.
