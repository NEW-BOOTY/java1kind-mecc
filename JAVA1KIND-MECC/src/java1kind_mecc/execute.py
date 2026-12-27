# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Controlled execution orchestration (Phase 3).

execute_approved() is the ONLY path from an approval to a running
process, and it revalidates everything at execution time:
approval exists and is ACTIVE · not expired · not consumed ·
plan rebuilt from current project state has the SAME digest
(plan or source changes invalidate) · adapter activation is
ACTIVE_SANDBOX · isolation probes pass · resource preflight passes.
Any failure is a BLOCKED result; there is no unsandboxed fallback.

In Phase 3 this path is exercised on synthetic fixtures only.
Discovered projects are outside this phase's authorization.
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import approvals, evidence, executor, sandbox


def _toolchain_versions():
    versions = {"python": sys.version.split()[0]}
    node = shutil.which("node")
    if node:
        try:
            out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
            versions["node"] = out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return versions


def execute_approved(mecc_root, config, approval_id):
    record = approvals.load_approval(mecc_root, approval_id)
    if record is None:
        return {"status": "BLOCKED", "reason": f"approval not found: {approval_id}"}
    snapshot = record.get("plan_snapshot") or {}
    timeout_s = (snapshot.get("resource_limits") or {}).get("timeout_s", 600)
    try:
        current_plan = approvals.build_plan(record["project"], record["operation"],
                                            config, timeout_s=timeout_s)
    except ValueError as exc:
        return {"status": "BLOCKED", "approval_id": approval_id, "reason": str(exc)}
    ok, reasons = approvals.validate_approval(mecc_root, record, current_plan)
    if not ok:
        return {"status": "BLOCKED", "approval_id": approval_id, "reasons": reasons}
    if current_plan["execution_activation"] != "ACTIVE_SANDBOX":
        return {"status": "BLOCKED", "approval_id": approval_id,
                "reason": f"adapter activation is {current_plan['execution_activation']}, "
                          "not ACTIVE_SANDBOX"}
    available, why = sandbox.isolation_available()
    if not available:
        return {"status": "BLOCKED", "approval_id": approval_id,
                "reason": f"isolation unavailable: {why}"}
    workdir = Path(mecc_root) / "build" / "sandbox-work" / approval_id
    workdir.mkdir(parents=True, exist_ok=True)
    approvals.consume_approval(mecc_root, record)
    cmd = sandbox.build_sandbox_command(mecc_root, current_plan, workdir)
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    result = executor.run_task(
        mecc_root, config, f"exec-{current_plan['operation']}-{Path(record['project']).name}",
        cmd, timeout_s=current_plan["resource_limits"]["timeout_s"],
        cwd=mecc_root,
        est_memory_mb=current_plan["resource_limits"]["est_memory_mb"],
        min_disk_free_gb=current_plan["resource_limits"]["min_disk_free_gb"],
    )
    result["started_at"] = started_at
    bundle = evidence.build_bundle(mecc_root, current_plan, record, result,
                                   workdir, _toolchain_versions())
    return {
        "status": result["status"],
        "approval_id": approval_id,
        "operation": current_plan["operation"],
        "project": current_plan["project"],
        "exit_code": result.get("exit_code"),
        "peak_rss_mb": result.get("peak_rss_mb"),
        "evidence_bundle": bundle["bundle_path"],
        "evidence_sha256": bundle["bundle_sha256"],
        "artifacts": bundle["output_artifacts"],
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
