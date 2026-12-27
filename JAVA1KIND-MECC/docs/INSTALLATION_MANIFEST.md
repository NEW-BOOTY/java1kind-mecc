# JAVA1KIND MECC — Installation Manifest (Phase 1)

Copyright © Devin B. Royal. All Rights Reserved.

- **Installed:** 2026-10-27 (UTC ~02:30)
- **Location:** `/home/hatch/workspace/JAVA1KIND-MECC/venv/` (58 MB) — dedicated venv; the system Python environment was NOT modified.
- **Python:** 3.12.3 (system interpreter, venv-isolated site-packages)
- **venv pip:** upgraded 24.0 → **26.2.2 (pinned)** during Phase 1, after pip-audit flagged the ensurepip-bundled pip 24.0 with 12 known vulnerabilities. This change is inside the MECC venv only; the system pip (also 24.0) was NOT touched, as changing it was not authorized. After the upgrade, pip-audit re-run: 36 dependencies checked, **0 vulnerable**.
- **Source for all packages:** PyPI — https://pypi.org (official index, reached via the VM egress proxy)
- **Method:** `python3 -m venv` + one sequential `pip install` invocation (concurrency 1). No remote install scripts, no `--break-system-packages`, no apt changes.
- **Resource gate before install:** MemAvailable 597,528 kB (floor 256 MB — PASS), disk 89 GB free. After install: MemAvailable 555,452 kB, disk unchanged at 89 GB free (rounded).

## Direct installs (version-pinned, as authorized)

| Package | Pinned | Verified `--version` |
|---|---|---|
| pytest | 9.1.1 | pytest 9.1.1 |
| coverage | 7.17.0 | Coverage.py 7.17.0 with C extension |
| bandit | 1.9.4 | bandit 1.9.4 |
| pip-audit | 2.10.1 | pip-audit 2.10.1 |

The pinned versions were the latest PyPI releases at install time (checked against `https://pypi.org/pypi/<name>/json` immediately before install).

## Full dependency inventory

All 35 resolved packages (direct + transitive, exact pins) are recorded in
`config/requirements-pinned.txt` (output of `pip freeze` in the MECC venv).
Reinstallation from that file reproduces this environment exactly:
`venv/bin/pip install -r config/requirements-pinned.txt`.

Transitives of note: cyclonedx-python-lib 11.12.0 and pip-requirements-parser
32.0.1 (pip-audit), rich 15.0.0 / stevedore 5.9.1 / PyYAML 6.0.3 (bandit),
pluggy 1.7.0 / iniconfig 2.3.1 / pygments 2.21.0 (pytest),
requests 2.34.2 / CacheControl 0.14.4 (pip-audit).

## Explicitly NOT installed (per Phase 1 authorization)

semgrep, gitleaks, trivy, syft, shellcheck, fzf, bat (Tier B — not in this
authorization), Java/JDK/Maven/Gradle, Go, Rust, Docker, Podman, Playwright.

Copyright © Devin B. Royal. All Rights Reserved.
