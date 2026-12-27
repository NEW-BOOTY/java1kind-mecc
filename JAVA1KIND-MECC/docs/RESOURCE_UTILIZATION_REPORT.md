# JAVA1KIND MECC — Resource Utilization Report (Phase 1)

Copyright © Devin B. Royal. All Rights Reserved.

## Machine envelope (measured, Phase 0 + Phase 1)

2 vCPU · 7.7 GiB RAM · **no swap** · 100 GB persistent volume (89 GB free
throughout Phase 1 — the work used ~0.0 GB of it at df rounding).

## Memory timeline (MemAvailable, /proc/meminfo)

| Point | MemAvailable |
|---|---:|
| Phase 1 baseline (pre-install gate) | 874 MB |
| Before venv creation | 625 MB |
| Before pip install (gate, floor 256 MB) | 598 MB |
| After install of the 4 pinned tools | 555 MB |
| During CLI operations (doctor/test/security/report) | 405–645 MB |
| Recovery test (fresh venv rebuild in /tmp) | 586–619 MB |
| End of Phase 1 | 577 MB |

Available memory fluctuates with the Muse runtime's own load; it never
breached the 256 MB floor, and no operation was forced. All installs and
test runs were executed **sequentially** under the configured concurrency
limit of **1**. No swap file was created (not authorized). No background
processes were left running by Phase 1 work.

## Footprint

- Whole MECC tree: **66 MB** (venv 58 MB + pip cache; source, docs,
  reports, logs, and tests together are under 1 MB across 66 files
  excluding venv/cache).
- Disk impact on the persistent volume: none measurable at GB rounding
  (11 GB used / 89 GB free before and after).

## Test/operation durations (measured)

- Self-test suite (11 tests): 1.3–4.0 s per run.
- Full security assessment (bandit + pip-audit + secret scan): ~15 s
  (pip-audit's online vulnerability lookup dominates).
- Project discovery (47 projects): ~1 s (file-count caps enforced).

Copyright © Devin B. Royal. All Rights Reserved.
