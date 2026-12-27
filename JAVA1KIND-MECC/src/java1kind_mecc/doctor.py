# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Environment diagnostics — the Phase 0 probes, as a repeatable command."""
import platform
import shutil
import sys

from . import resources

TOOLS = [
    "bash", "git", "python3", "node", "npm", "npx",
    "java", "javac", "mvn", "gradle", "go", "rustc", "cargo",
    "gcc", "make", "cmake", "docker", "podman",
    "curl", "wget", "jq", "rg", "fdfind", "shellcheck", "sqlite3", "gh",
]


def probe_tools(mecc_root):
    found, missing = {}, []
    for tool in TOOLS:
        path = shutil.which(tool)
        if path:
            found[tool] = path
        else:
            missing.append(tool)
    venv_tools = {}
    venv_bin = mecc_root / "venv" / "bin"
    for tool in ("pytest", "coverage", "bandit", "pip-audit"):
        candidate = venv_bin / tool
        venv_tools[tool] = str(candidate) if candidate.exists() else None
    return {"system": found, "missing": missing, "mecc_venv": venv_tools}


def run(mecc_root, config):
    return {
        "status": "VERIFIED",
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "user_note": "VM executes as root (uid=0); path restrictions are procedural, not isolation.",
        "resources": resources.snapshot(config.get("workspace_root", ".")),
        "concurrency_limit": config.get("concurrency", 1),
        "tools": probe_tools(mecc_root),
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
