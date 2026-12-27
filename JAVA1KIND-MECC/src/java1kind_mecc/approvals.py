# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Execution authorization subsystem (Phase 3).

An approval binds, immutably:
  exact project (resolved absolute path) · exact operation · exact
  executable + arguments · working directory · environment (allowlisted
  names; values hashed in the record) · filesystem policy · network
  policy · resource limits · timeout · source content digest.

The binding is a plan digest: sha256 of the canonical plan, which itself
contains the source digest. Changing the plan OR any project file
changes the digest and invalidates the approval. Approvals expire, are
single-use by default, and every issue/validate/consume event is
journaled. Shell command strings are refused at plan construction.
"""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

from . import adapters
from .logutil import redact

ALLOWED_ENV = {"PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "NODE_ENV"}
SANDBOX_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin:/mecc/venv/bin",
               "HOME": "/work", "LANG": "C.UTF-8"}
MAX_FILES = 20000
EXCLUDE = {"node_modules", ".git", ".venv", "venv", "__pycache__", ".astro", "dist"}


def source_digest(project_dir):
    """Content digest of a project tree (bounded, symlink-safe).

    Symlinks are recorded as links (target string) and never followed
    out of the tree — a symlink escape changes the digest and is also
    reported in `symlinks` for the fs-policy check."""
    root = Path(project_dir).resolve()
    items = []
    symlinks = []
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            if entry.name in EXCLUDE:
                continue
            path = Path(entry.path)
            rel = str(path.relative_to(root))
            if entry.is_symlink():
                target = os.readlink(entry.path)
                symlinks.append({"path": rel, "target": target})
                items.append((rel, "link", target))
            elif entry.is_dir(follow_symlinks=False):
                stack.append(path)
            elif entry.is_file(follow_symlinks=False):
                digest = hashlib.sha256()
                try:
                    with open(path, "rb") as fh:
                        for chunk in iter(lambda: fh.read(1024 * 256), b""):
                            digest.update(chunk)
                    items.append((rel, "file", digest.hexdigest()))
                except OSError:
                    items.append((rel, "unreadable", ""))
            if len(items) >= MAX_FILES:
                break
    canon = json.dumps(items, sort_keys=True)
    return hashlib.sha256(canon.encode()).hexdigest(), symlinks


def build_plan(project_dir, operation, config, timeout_s=600):
    """ operation: 'test' or 'build'. Returns a plan dict (no execution)."""
    root = Path(project_dir).resolve()
    if not root.is_dir():
        raise ValueError(f"project not found: {project_dir}")
    detected = adapters.detect(root, set(config.get("scan_exclude_dirs", [])) | EXCLUDE)
    chosen = None
    for adapter in detected["adapters"]:
        cmd = adapter["test_command"] if operation == "test" else adapter["build_command"]
        if cmd:
            chosen = (adapter, cmd)
            break
    if chosen is None:
        raise ValueError(f"no adapter provides a '{operation}' command for this project")
    adapter, cmd = chosen
    if isinstance(cmd, str) or not cmd:
        raise ValueError("adapter command must be an argument list; shell strings are refused")
    digest, symlinks = source_digest(root)
    escaping = [s for s in symlinks
                if os.path.isabs(s["target"]) or ".." in Path(s["target"]).parts]
    plan = {
        "project": str(root),
        "operation": operation,
        "adapter": adapter["id"],
        "executable": cmd[0],
        "args": cmd[1:],
        "cwd": "/work",
        "env": dict(SANDBOX_ENV),
        "fs_policy": {"project_mount": "read-only at /project",
                      "writable": ["/work"],
                      "symlinks_escaping_project": escaping},
        "network_policy": "none (dedicated network namespace, loopback down)",
        "resource_limits": {
            "timeout_s": int(timeout_s),
            "min_available_memory_mb": int(config.get("min_available_memory_mb_for_heavy_ops", 256)),
            "est_memory_mb": {"low": 64, "medium": 256, "high": 1024}[adapter["resource_estimate"]],
            "min_disk_free_gb": float(config.get("min_disk_free_gb", 1.0)),
            "concurrency": 1,
        },
        "source_digest": digest,
        "execution_activation": adapter["execution_activation"],
        "toolchain_prerequisites": adapter["prerequisites"],
    }
    plan["plan_digest"] = plan_digest(plan)
    return plan


def plan_digest(plan):
    body = {k: v for k, v in plan.items() if k != "plan_digest"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def build_plan_from_snapshot(mecc_root, snapshot_dir, operation, config, timeout_s=600):
    """Build an execution plan bound to a verified snapshot (Phase 4).

    The plan's project IS the snapshot tree — the sandbox will mount
    the snapshot, so the exact approved bytes are the executed bytes.
    The plan records both the snapshot digest and the original
    project's source digest at snapshot time, so later drift in the
    original is visible rather than silently executed."""
    from . import snapshots
    state = snapshots.verify_snapshot(snapshot_dir)
    if not state["ok"]:
        raise ValueError(f"snapshot failed verification: {state}")
    plan = build_plan(state["tree"], operation, config, timeout_s=timeout_s)
    plan["snapshot"] = {
        "snapshot_dir": state["snapshot_dir"],
        "snapshot_digest": state["snapshot_digest"],
        "source_digest_at_snapshot": state["source_digest"],
        "original_project": state["original_project"],
    }
    plan["plan_digest"] = plan_digest(plan)
    return plan


def approvals_dir(mecc_root):
    path = Path(mecc_root) / "security" / "approvals"
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_approval(mecc_root, plan, ttl_minutes=60, single_use=True, issued_by="owner"):
    now = int(time.time())
    record = {
        "approval_id": uuid.uuid4().hex[:16],
        "issued_by": issued_by,
        "issued_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + ttl_minutes * 60)),
        "single_use": bool(single_use),
        "status": "ACTIVE",
        "consumed_count": 0,
        "project": plan["project"],
        "operation": plan["operation"],
        "plan_digest": plan["plan_digest"],
        "source_digest": plan["source_digest"],
        "env_names": sorted(plan["env"].keys()),
        "env_value_hashes": {k: hashlib.sha256(v.encode()).hexdigest()
                             for k, v in plan["env"].items()},
        "plan_snapshot": plan,
    }
    path = approvals_dir(mecc_root) / f"{record['approval_id']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return record


def load_approval(mecc_root, approval_id):
    path = approvals_dir(mecc_root) / f"{approval_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _save(mecc_root, record):
    path = approvals_dir(mecc_root) / f"{record['approval_id']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")


def validate_approval(mecc_root, record, current_plan):
    """Returns (ok, reasons[]). Any plan/source change, expiry,
    consumption, or policy escape invalidates the approval."""
    reasons = []
    if record is None:
        return False, ["approval not found"]
    if record["status"] != "ACTIVE":
        reasons.append(f"approval status is {record['status']}, not ACTIVE")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if now > record["expires_at"]:
        reasons.append(f"approval expired at {record['expires_at']}")
    if record["single_use"] and record["consumed_count"] >= 1:
        reasons.append("single-use approval already consumed")
    if record["project"] != current_plan["project"]:
        reasons.append("project mismatch")
    if record["operation"] != current_plan["operation"]:
        reasons.append("operation mismatch")
    if record["plan_digest"] != current_plan["plan_digest"]:
        reasons.append("plan digest mismatch — the plan or the project "
                       "source changed after approval, invalidating it")
    if record["source_digest"] != current_plan["source_digest"]:
        reasons.append("source digest mismatch — project files changed after approval")
    if current_plan["fs_policy"].get("symlinks_escaping_project"):
        reasons.append("project contains symlinks escaping the project root")
    env_keys = set(current_plan["env"].keys())
    if not env_keys <= ALLOWED_ENV:
        reasons.append(f"environment contains non-allowlisted names: {sorted(env_keys - ALLOWED_ENV)}")
    return (not reasons), reasons


def consume_approval(mecc_root, record):
    record["consumed_count"] += 1
    if record["single_use"]:
        record["status"] = "CONSUMED"
    _save(mecc_root, record)
    return record
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
