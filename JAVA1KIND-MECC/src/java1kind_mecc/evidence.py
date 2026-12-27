# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Artifact evidence generator (Phase 3).

For each authorized execution, produce a structured evidence bundle.
All hashes are LOCALLY GENERATED SHA-256 digests. They are not
cryptographic signatures and the bundle is NOT a signed attestation —
it says so in the bundle itself. Secrets are kept out: environment
values are recorded as names + hashes only (from the approval), and
captured output passes through the log redactor.
"""
import hashlib
import json
import time
from pathlib import Path

from .logutil import redact


def hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(workdir):
    items = []
    base = Path(workdir)
    if not base.is_dir():
        return items
    for path in sorted(base.rglob("*")):
        if path.is_file():
            items.append({
                "path": str(path.relative_to(base)),
                "size_bytes": path.stat().st_size,
                "sha256": hash_file(path),
            })
    return items


def build_bundle(mecc_root, plan, approval, result, workdir, toolchain_versions):
    op_id = result.get("op_id") or "unknown"
    bundle = {
        "kind": "mecc_execution_evidence",
        "operation_id": op_id,
        "project": plan["project"],
        "operation": plan["operation"],
        "adapter": plan["adapter"],
        "source_digest": plan["source_digest"],
        "plan_digest": plan["plan_digest"],
        "authorization_ref": approval["approval_id"] if approval else None,
        "authorization_issued_by": approval["issued_by"] if approval else None,
        "toolchain_versions": toolchain_versions,
        "started_at": result.get("started_at"),
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_s": result.get("duration_s"),
        "exit_status": result.get("status"),
        "exit_code": result.get("exit_code"),
        "resource_utilization": {
            "peak_rss_mb": result.get("peak_rss_mb"),
            "memory_available_before_mb": result.get("memory_available_before_mb"),
            "disk_free_gb_before": result.get("disk_free_gb_before"),
            "disk_free_gb_after": result.get("disk_free_gb_after"),
        },
        "output_artifacts": inventory(workdir),
        "stdout_tail": [redact(ln) for ln in (result.get("stdout", "").strip().splitlines()[-20:] if result.get("stdout") else [])],
        "stderr_tail": [redact(ln) for ln in (result.get("stderr", "").strip().splitlines()[-20:] if result.get("stderr") else [])],
        "integrity_note": (
            "All digests in this bundle are locally generated SHA-256 hashes. "
            "This is NOT a signed attestation: no signing key or authorized "
            "signing mechanism is configured in MECC."
        ),
    }
    out_dir = Path(mecc_root) / "artifacts" / "evidence"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{op_id}.json"
    out_path.write_text(json.dumps(bundle, indent=2, sort_keys=True), encoding="utf-8")
    bundle["bundle_path"] = str(out_path)
    bundle["bundle_sha256"] = hash_file(out_path)
    return bundle
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
