#!/usr/bin/env bash
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
# JAVA1KIND MECC — reproducible initialization / recovery.
#
# Idempotent. Safe to re-run at any time:
# - ensures the directory structure exists
# - creates the venv ONLY if missing
# - installs ONLY from config/requirements-pinned.txt (exact pins, PyPI)
# - never touches the system Python, system config, or any other project
# - no Docker required (or used)
# Resource gate: refuses to install if available memory < 256 MB.
set -euo pipefail

MECC_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "MECC home: $MECC_HOME"

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 not found" >&2; exit 4; }
python3 --version

for d in bin config projects automation security build tests reports artifacts cache logs docs src; do
  mkdir -p "$MECC_HOME/$d"
done

AVAIL_KB="$(awk '/MemAvailable/ {print $2}' /proc/meminfo || echo 0)"
AVAIL_MB=$(( ${AVAIL_KB:-0} / 1024 ))
echo "MemAvailable: ${AVAIL_MB} MB"
if [ "$AVAIL_MB" -lt 256 ]; then
  echo "ERROR: insufficient available memory for installation (${AVAIL_MB} MB < 256 MB). Stopping, per resource-protection rule." >&2
  exit 1
fi
df -h "$MECC_HOME" | tail -1

if [ ! -x "$MECC_HOME/venv/bin/python" ]; then
  echo "Creating venv..."
  python3 -m venv "$MECC_HOME/venv"
fi

if [ ! -x "$MECC_HOME/venv/bin/pytest" ] || [ ! -x "$MECC_HOME/venv/bin/bandit" ] || [ ! -x "$MECC_HOME/venv/bin/pip-audit" ]; then
  echo "Installing pinned requirements (sequential, concurrency 1)..."
  PIP_CACHE_DIR="$MECC_HOME/cache/pip" "$MECC_HOME/venv/bin/pip" install \
    --disable-pip-version-check -r "$MECC_HOME/config/requirements-pinned.txt"
else
  echo "Venv tools already present — skipping install."
fi

chmod +x "$MECC_HOME/bin/java1kind" || true
"$MECC_HOME/bin/java1kind" doctor
echo "MECC initialization complete."
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
