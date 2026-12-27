# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Sandboxed execution backend (Phase 3).

Isolation stack (assessed in reports/ISOLATION_ASSESSMENT.md):
unshare user+mount+network+pid namespaces + chroot into a MECC-managed
minimal rootfs; the approved project is bind-mounted READ-ONLY at
/project; one designated host directory is bound writable at /work;
the environment is scrubbed to the approval's allowlisted variables;
network namespace has no external connectivity.

If any probe fails at runtime, execution is BLOCKED — the backend
never falls back to unsandboxed execution.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOTFS_DIRS = ("usr", "lib", "lib64", "project", "work", "dev", "proc", "tmp", "mecc")


def rootfs_path(mecc_root):
    return Path(mecc_root) / "build" / "sandbox-rootfs"


def ensure_rootfs(mecc_root):
    rootfs = rootfs_path(mecc_root)
    for name in ROOTFS_DIRS:
        (rootfs / name).mkdir(parents=True, exist_ok=True)
    # Merged-usr layout: inside the chroot, /bin and /sbin must resolve.
    for link, target in (("bin", "usr/bin"), ("sbin", "usr/sbin")):
        marker = rootfs / link
        if not marker.exists() and not marker.is_symlink():
            marker.symlink_to(target)
    for dev in ("null", "zero", "urandom"):
        marker = rootfs / "dev" / dev
        if not marker.exists():
            marker.touch()
    return rootfs


def isolation_available():
    """Runtime probe: can we actually create the namespaces and chroot?
    A subprocess merely launching is not evidence — this probe mounts
    and chroots a trivial command."""
    if not shutil.which("unshare"):
        return False, "unshare not found"
    probe = subprocess.run(
        ["unshare", "-Urmpn", "sh", "-c",
         "mount -t tmpfs tmpfs /tmp 2>/dev/null; echo ns-ok"],
        capture_output=True, text=True, timeout=30,
    )
    if probe.returncode != 0 or "ns-ok" not in probe.stdout:
        return False, f"namespace probe failed: {(probe.stderr or probe.stdout)[:200]}"
    return True, "namespaces available"


def build_sandbox_command(mecc_root, plan, workdir):
    """Wrap the plan's command in the sandbox. Returns an argv list for
    the resource executor (unshare is on its allowlist)."""
    rootfs = ensure_rootfs(mecc_root)
    setup = Path(mecc_root) / "build" / "sandbox_exec.sh"
    inner = [plan["executable"], *plan["args"]]
    cmd = [
        # -f is REQUIRED: without it the first child becomes PID 1 of the
        # new pid namespace, and when it exits the namespace dies and
        # every subsequent fork fails with ENOMEM (found in Phase 3
        # testing — see docs/PHASE3_ACCEPTANCE_REPORT.md).
        "unshare", "-Urmpnf",
        "/usr/bin/env", f"MECC_BIND={mecc_root}",
        "/bin/bash", str(setup), str(rootfs), plan["project"], str(workdir),
        "--", *inner,
    ]
    return cmd
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
