# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Resource-aware execution engine (Phase 2).

Centralizes every subprocess MECC runs:
- Resource gate: available memory must be >= the configured floor
  (default 256 MB) or the task is BLOCKED with a precise reason.
- Concurrency: a process-wide lock enforces the configured limit (1).
  The engine never runs two managed tasks at once in this build.
- Timeouts: every task has one; on expiry the process group is killed
  (graceful cancellation) and the outcome is recorded as TIMEOUT.
- No arbitrary shell execution: commands are argument lists, shell=False
  always, and the executable must be on the allowlist (MECC venv tools,
  the running Python interpreter, or a short list of system tools).
- Journal + recovery: each operation appends STARTED and a terminal
  event to logs/operations.jsonl. Operations left in STARTED state
  (interrupted run) are detected and marked RECOVERED_INTERRUPTED.
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import resources

ALLOWED_BASENAMES = {
    "python", "python3", "pytest", "coverage", "bandit", "pip-audit",
    "pip", "git", "node", "npm", "npx", "unshare",
}
_lock = threading.Lock()
_journal_lock = threading.Lock()


def journal_path(mecc_root):
    return Path(mecc_root) / "logs" / "operations.jsonl"


def _journal(mecc_root, entry):
    """Append a hash-chained journal entry (Phase 3 audit integrity).

    entry_hash = sha256(prev_entry_hash + canonical_json(entry)).
    Entries written before Phase 3 have no hash and are treated as a
    legacy prefix; verification covers the chained suffix.
    """
    path = journal_path(mecc_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _journal_lock:
        prev = "GENESIS"
        if path.is_file():
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            if lines:
                try:
                    prev = json.loads(lines[-1]).get("entry_hash", "LEGACY")
                except ValueError:
                    prev = "LEGACY"
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **entry}
        entry["prev_hash"] = prev
        canonical = json.dumps(entry, sort_keys=True)
        entry["entry_hash"] = hashlib.sha256((prev + canonical).encode()).hexdigest()
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")


def verify_journal(mecc_root):
    """Recompute the hash chain. Returns {intact, entries, chained,
    first_bad_index}. Legacy (pre-Phase-3) entries are counted, and the
    chain is verified from the first hashed entry onward."""
    path = journal_path(mecc_root)
    if not path.is_file():
        return {"intact": True, "entries": 0, "chained": 0, "first_bad_index": None}
    entries, chained, first_bad = 0, 0, None
    prev = None
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        entries += 1
        try:
            entry = json.loads(line)
        except ValueError:
            first_bad = idx
            break
        if "entry_hash" not in entry:
            continue  # legacy prefix
        chained += 1
        expected_prev = prev if prev is not None else entry.get("prev_hash")
        body = {k: v for k, v in entry.items() if k != "entry_hash"}
        digest = hashlib.sha256(
            ((expected_prev or "") + json.dumps(body, sort_keys=True)).encode()).hexdigest()
        if entry.get("prev_hash") != expected_prev or digest != entry["entry_hash"]:
            first_bad = idx
            break
        prev = entry["entry_hash"]
    return {"intact": first_bad is None, "entries": entries,
            "chained": chained, "first_bad_index": first_bad}


def _tree_rss_mb(root_pid):
    """Sum VmRSS (MB) of a process and all its descendants via /proc."""
    children = {}
    rss = {}
    try:
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            pid = int(name)
            try:
                with open(f"/proc/{pid}/stat", "rb") as fh:
                    parts = fh.read().rsplit(b")", 1)[-1].split()
                ppid = int(parts[1])
                with open(f"/proc/{pid}/status", encoding="utf-8") as fh:
                    kb = 0
                    for line in fh:
                        if line.startswith("VmRSS:"):
                            kb = int(line.split()[1])
                            break
                children.setdefault(ppid, []).append(pid)
                rss[pid] = kb / 1024.0
            except (OSError, ValueError, IndexError):
                continue
    except OSError:
        return 0.0
    total, stack = 0.0, [root_pid]
    seen = set()
    while stack:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        total += rss.get(pid, 0.0)
        stack.extend(children.get(pid, []))
    return round(total, 1)


def executable_allowed(cmd0):
    return Path(str(cmd0)).name in ALLOWED_BASENAMES


def run_task(mecc_root, config, name, cmd, timeout_s=600, cwd=None,
             min_memory_mb=None, capture_limit=20000, est_memory_mb=None,
             min_disk_free_gb=None):
    """Run one managed task. Returns a result dict; never raises for
    operational failures (blocked, timeout, non-zero exit are data).

    Phase 3 additions: preflight resource estimation (est_memory_mb),
    disk-space protection (min_disk_free_gb), and runtime RSS
    monitoring with the peak recorded as resource-limit evidence."""
    if not cmd or not isinstance(cmd, (list, tuple)):
        return {"status": "BLOCKED", "task": name,
                "reason": "command must be a non-empty argument list; shell strings are refused"}
    if not executable_allowed(cmd[0]):
        return {"status": "BLOCKED", "task": name,
                "reason": f"executable not on the MECC allowlist: {Path(str(cmd[0])).name}"}
    floor = int(min_memory_mb if min_memory_mb is not None
                else config.get("min_available_memory_mb_for_heavy_ops", 256))
    avail = resources.memory_info()["available_mb"]
    if avail < floor:
        result = {"status": "BLOCKED", "task": name,
                  "reason": f"insufficient available memory: {avail} MB < floor {floor} MB"}
        _journal(mecc_root, {"op": name, "event": "BLOCKED", **result})
        return result
    if est_memory_mb is not None and avail < int(est_memory_mb):
        result = {"status": "BLOCKED", "task": name,
                  "reason": f"preflight estimate not satisfiable: task estimates "
                            f"{est_memory_mb} MB, available is {avail} MB"}
        _journal(mecc_root, {"op": name, "event": "BLOCKED", **result})
        return result
    if min_disk_free_gb is None:
        min_disk_free_gb = float(config.get("min_disk_free_gb", 1.0))
    disk_target = str(cwd) if cwd else str(mecc_root)
    try:
        disk_free_gb = round(shutil.disk_usage(disk_target).free / (1024 ** 3), 2)
    except OSError:
        disk_free_gb = None
    if disk_free_gb is not None and disk_free_gb < float(min_disk_free_gb):
        result = {"status": "BLOCKED", "task": name,
                  "reason": f"disk protection: {disk_free_gb} GB free < minimum {min_disk_free_gb} GB"}
        _journal(mecc_root, {"op": name, "event": "BLOCKED", **result})
        return result
    if not _lock.acquire(blocking=False):
        result = {"status": "BLOCKED", "task": name,
                  "reason": "concurrency limit (1) reached: another managed task is running"}
        _journal(mecc_root, {"op": name, "event": "BLOCKED", **result})
        return result
    op_id = uuid.uuid4().hex[:12]
    _journal(mecc_root, {"op": name, "op_id": op_id, "event": "STARTED",
                         "cmd": [str(c) for c in cmd], "timeout_s": timeout_s,
                         "memory_available_mb": avail,
                         "est_memory_mb": est_memory_mb,
                         "disk_free_gb": disk_free_gb})
    started = time.time()
    peak = {"rss_mb": 0.0}
    stop_monitor = threading.Event()
    monitor = None
    result = {"status": "FAILED", "task": name, "op_id": op_id,
              "reason": "process failed to start"}

    def _monitor(pid):
        while not stop_monitor.is_set():
            peak["rss_mb"] = max(peak["rss_mb"], _tree_rss_mb(pid))
            stop_monitor.wait(0.1)

    try:
        proc = subprocess.Popen(
            [str(c) for c in cmd], cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True,
        )
        monitor = threading.Thread(target=_monitor, args=(proc.pid,), daemon=True)
        monitor.start()
        try:
            out, err = proc.communicate(timeout=timeout_s)
            status = "COMPLETED" if proc.returncode == 0 else "FAILED"
            result = {"status": status, "task": name, "op_id": op_id,
                      "exit_code": proc.returncode,
                      "duration_s": round(time.time() - started, 2),
                      "stdout": (out or "")[-capture_limit:],
                      "stderr": (err or "")[-capture_limit:]}
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                out, err = proc.communicate(timeout=10)
            except Exception:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except Exception:
                    pass
                out, err = "", ""
            result = {"status": "TIMEOUT", "task": name, "op_id": op_id,
                      "duration_s": round(time.time() - started, 2),
                      "reason": f"exceeded timeout of {timeout_s}s; process group terminated",
                      "stdout": (out or "")[-capture_limit:], "stderr": (err or "")[-capture_limit:]}
    finally:
        stop_monitor.set()
        if monitor is not None:
            try:
                monitor.join(timeout=2)
            except Exception:
                pass
        _lock.release()
    result["peak_rss_mb"] = peak["rss_mb"]
    result["memory_available_before_mb"] = avail
    result["disk_free_gb_before"] = disk_free_gb
    try:
        result["disk_free_gb_after"] = round(
            shutil.disk_usage(disk_target).free / (1024 ** 3), 2)
    except OSError:
        result["disk_free_gb_after"] = None
    _journal(mecc_root, {"op": name, "op_id": op_id, "event": result["status"],
                         "exit_code": result.get("exit_code"),
                         "duration_s": result.get("duration_s"),
                         "peak_rss_mb": result.get("peak_rss_mb")})
    return result


def recover_interrupted(mecc_root):
    """Find operations journaled STARTED with no terminal event and mark
    them recovered. Returns the list of recovered op ids."""
    path = journal_path(mecc_root)
    if not path.is_file():
        return []
    started, finished = {}, set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        op_id = entry.get("op_id")
        if not op_id:
            continue
        if entry.get("event") == "STARTED":
            started[op_id] = entry.get("op")
        elif entry.get("event") in ("COMPLETED", "FAILED", "TIMEOUT", "RECOVERED_INTERRUPTED"):
            finished.add(op_id)
    recovered = []
    for op_id, op_name in started.items():
        if op_id not in finished:
            _journal(mecc_root, {"op": op_name, "op_id": op_id, "event": "RECOVERED_INTERRUPTED",
                                 "note": "operation had STARTED with no terminal event; marked on recovery scan"})
            recovered.append(op_id)
    return recovered


def inspection(config):
    snap = resources.snapshot(config.get("workspace_root", "."))
    ok, avail, floor = resources.heavy_op_allowed(config)
    snap["memory_floor_mb"] = floor
    snap["heavy_ops_allowed"] = ok
    snap["concurrency_limit"] = int(config.get("concurrency", 1))
    return snap
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
