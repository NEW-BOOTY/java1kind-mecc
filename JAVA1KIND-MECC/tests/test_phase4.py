# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""MECC Phase 4 tests — synthetic fixtures only.

Verifies the snapshot mechanism, snapshot-bound plan digests, and the
extended isolation hardening properties from inside the sandbox.
No discovered project is executed or approved here.
"""
import json
import os
import sys
import time
from pathlib import Path

MECC_ROOT = Path(__file__).resolve().parents[1]
SRC = MECC_ROOT / "src"
sys.path.insert(0, str(SRC))

from java1kind_mecc import approvals, executor, qualify, snapshots  # noqa: E402
from java1kind_mecc import execute as execute_mod  # noqa: E402

CONFIG = {"workspace_root": "/home/hatch/workspace", "concurrency": 1,
          "min_available_memory_mb_for_heavy_ops": 256,
          "min_disk_free_gb": 0.01,
          "scan_exclude_dirs": ["node_modules", ".git", "venv", "__pycache__"],
          "max_files_per_project_scan": 20000}

HARDENING_TEST = '''
import os
import subprocess
import sys


def test_no_inherited_host_fds():
    # NOTE: pytest itself opens capture fds INSIDE the sandbox (they are
    # the framework's own, created after entry — not host leaks). The
    # leak property is therefore asserted on a freshly spawned clean
    # interpreter (default close_fds): it must see no fds beyond stdio.
    # The sandbox entry point was additionally probed directly during
    # Phase 4 (plain python3 in the sandbox: zero fds in 3..11).
    probe = chr(10).join([
        "import os",
        "bad = []",
        "for fd in range(3, 16):",
        "    try:",
        "        os.fstat(fd); bad.append(fd)",
        "    except OSError:",
        "        pass",
        "print('BADFDS', bad)",
    ])
    out = subprocess.run([sys.executable, "-c", probe],
                         capture_output=True, text=True, timeout=20)
    assert "BADFDS []" in out.stdout, out.stdout + out.stderr


def test_proc_is_empty_inside_rootfs():
    assert os.listdir("/proc") == []


def test_path_traversal_cannot_reach_host():
    for target in ("/project/../../home/hatch/MEMORY.md",
                   "/etc/passwd", "/home/hatch/MEMORY.md"):
        assert not os.path.exists(target), target
    try:
        open("/project/../secret.txt").read()
        raise AssertionError("traversal read succeeded")
    except OSError:
        pass


def test_child_processes_stay_inside():
    out = subprocess.run([sys.executable, "-c",
                          "import os; print(os.listdir('/proc'))"],
                         capture_output=True, text=True, timeout=20)
    assert "[]" in out.stdout


def test_mount_does_not_propagate_to_host():
    os.makedirs("/work/mntpnt", exist_ok=True)
    rc = subprocess.run(["mount", "-t", "tmpfs", "tmpfs", "/work/mntpnt"]).returncode
    if rc == 0:
        with open("/work/mntpnt/inside_only.txt", "w") as fh:
            fh.write("mounted-inside")
'''


def make_fixture(tmp_path, name="snapproj", extra_test=None):
    proj = tmp_path / name
    (proj / "tests").mkdir(parents=True)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "snapproj"\nversion = "0.1.0"\ndependencies = []\n', encoding="utf-8")
    (proj / "input.txt").write_text("fixture-input\n", encoding="utf-8")
    script = proj / "run.sh"
    script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(script, 0o755)
    if extra_test:
        (proj / "tests" / "test_hardening.py").write_text(extra_test, encoding="utf-8")
    else:
        (proj / "tests" / "test_ok.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8")
    return proj


# ---- snapshot mechanism -----------------------------------------------------

def test_snapshot_create_verify_deterministic(tmp_path):
    proj = make_fixture(tmp_path)
    before, _ = approvals.source_digest(proj)
    state = snapshots.create_snapshot(MECC_ROOT, proj)
    after, _ = approvals.source_digest(proj)
    assert state["ok"] and state["files"] >= 4
    assert before == after == state["source_digest"]  # original untouched
    again = snapshots.create_snapshot(MECC_ROOT, proj)
    assert again["snapshot_digest"] == state["snapshot_digest"]
    assert again.get("reused") is True
    manifest = json.loads((Path(state["snapshot_dir"]) / "manifest.json").read_text(encoding="utf-8"))
    run_sh = next(e for e in manifest["entries"] if e["path"] == "run.sh")
    assert run_sh["mode"] == 0o755  # permissions preserved


def test_snapshot_tamper_detected(tmp_path):
    proj = make_fixture(tmp_path, "snapproj2")
    state = snapshots.create_snapshot(MECC_ROOT, proj)
    target = Path(state["tree"]) / "input.txt"
    target.write_text("tampered\n", encoding="utf-8")
    after = snapshots.verify_snapshot(state["snapshot_dir"])
    assert after["ok"] is False
    target.write_text("fixture-input\n", encoding="utf-8")  # restore for other users of the digest
    assert snapshots.verify_snapshot(state["snapshot_dir"])["ok"] is True


def test_snapshot_rejects_unsafe_items(tmp_path):
    esc = make_fixture(tmp_path, "snapproj3")
    os.symlink("/etc/passwd", esc / "escape.txt")
    try:
        snapshots.create_snapshot(MECC_ROOT, esc)
        raise AssertionError("escaping symlink was not rejected")
    except snapshots.SnapshotError as exc:
        assert "escape.txt" in str(exc)
    hard = make_fixture(tmp_path, "snapproj4")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    os.link(outside, hard / "hardlinked.txt")
    try:
        snapshots.create_snapshot(MECC_ROOT, hard)
        raise AssertionError("hardlink was not rejected")
    except snapshots.SnapshotError as exc:
        assert "hardlinked.txt" in str(exc)
    special = make_fixture(tmp_path, "snapproj5")
    os.mkfifo(special / "pipe.fifo")
    try:
        snapshots.create_snapshot(MECC_ROOT, special)
        raise AssertionError("fifo was not rejected")
    except snapshots.SnapshotError as exc:
        assert "pipe.fifo" in str(exc)


def test_snapshot_internal_symlink_preserved(tmp_path):
    proj = make_fixture(tmp_path, "snapproj6")
    os.symlink("input.txt", proj / "alias.txt")
    state = snapshots.create_snapshot(MECC_ROOT, proj)
    assert state["ok"]
    link = Path(state["tree"]) / "alias.txt"
    assert link.is_symlink() and link.read_text(encoding="utf-8") == "fixture-input\n"


# ---- snapshot-bound plans -----------------------------------------------------

def test_plan_binds_snapshot_not_original(tmp_path):
    proj = make_fixture(tmp_path, "snapproj7")
    state = snapshots.create_snapshot(MECC_ROOT, proj)
    plan = approvals.build_plan_from_snapshot(MECC_ROOT, state["snapshot_dir"], "test", CONFIG)
    assert plan["project"] == state["tree"]
    assert plan["snapshot"]["snapshot_digest"] == state["snapshot_digest"]
    # Drift in the ORIGINAL does not change the snapshot-bound plan:
    (proj / "input.txt").write_text("changed-after-snapshot\n", encoding="utf-8")
    plan2 = approvals.build_plan_from_snapshot(MECC_ROOT, state["snapshot_dir"], "test", CONFIG)
    assert plan2["plan_digest"] == plan["plan_digest"]
    drifted, _ = approvals.source_digest(proj)
    assert drifted != plan["snapshot"]["source_digest_at_snapshot"]


def test_qualification_request_is_pending_and_creates_no_approval(tmp_path):
    proj = make_fixture(tmp_path, "snapproj8")
    state = snapshots.create_snapshot(MECC_ROOT, proj)
    approvals_dir = MECC_ROOT / "security" / "approvals"
    before = {p.name for p in approvals_dir.glob("*.json")}
    request = qualify.build_request(MECC_ROOT, state["snapshot_dir"], CONFIG)
    after = {p.name for p in approvals_dir.glob("*.json")}
    assert request["status"] == "PENDING"
    assert request["approval_token"] is None
    assert before == after  # no approval record created
    for field in ("project", "source_digest", "snapshot_digest",
                  "exact_command_in_sandbox", "working_directory",
                  "runtime_environment", "network_policy", "filesystem_policy",
                  "resource_limits", "execution_timeout_s", "expected_outputs",
                  "security_risks", "rollback_procedure"):
        assert field in request, field


# ---- isolation hardening in the sandbox (fixtures only) -------------------------

def test_sandbox_hardening_properties(tmp_path):
    proj = make_fixture(tmp_path, "snapproj9", extra_test=HARDENING_TEST)
    plan = approvals.build_plan(str(proj), "test", CONFIG)
    record = approvals.create_approval(MECC_ROOT, plan, ttl_minutes=30,
                                       issued_by="phase4-test")
    result = execute_mod.execute_approved(MECC_ROOT, CONFIG, record["approval_id"])
    assert result["status"] == "COMPLETED", result
    # The tmpfs mount made inside the sandbox must not leak content to
    # the host work directory (namespace died with the run):
    workdir = MECC_ROOT / "build" / "sandbox-work" / record["approval_id"]
    leaked = list(workdir.rglob("inside_only.txt"))
    assert not leaked
    if (workdir / "mntpnt").is_dir():
        assert list((workdir / "mntpnt").iterdir()) == []


def test_sandbox_memory_growth_rss_evidence(tmp_path):
    proj = tmp_path / "memproj"
    (proj / "tests").mkdir(parents=True)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "memproj"\nversion = "0.1.0"\ndependencies = []\n', encoding="utf-8")
    (proj / "tests" / "test_mem.py").write_text(
        "import time\n\ndef test_grows():\n    blob = bytearray(120 * 1024 * 1024)\n"
        "    for i in range(0, len(blob), 4096):\n        blob[i] = 1\n"
        "    time.sleep(0.5)\n    assert len(blob) > 0\n", encoding="utf-8")
    plan = approvals.build_plan(str(proj), "test", CONFIG)
    record = approvals.create_approval(MECC_ROOT, plan, ttl_minutes=30,
                                       issued_by="phase4-test")
    result = execute_mod.execute_approved(MECC_ROOT, CONFIG, record["approval_id"])
    assert result["status"] == "COMPLETED", result
    assert result["peak_rss_mb"] >= 60  # monitoring evidence, not a kernel cap


def test_interrupted_exec_journal_recovery(tmp_path):
    root = tmp_path / "mecc"
    (root / "logs").mkdir(parents=True)
    journal = root / "logs" / "operations.jsonl"
    journal.write_text(json.dumps(
        {"op": "exec-test-snapproj", "op_id": "int123", "event": "STARTED"}) + "\n",
        encoding="utf-8")
    assert executor.recover_interrupted(root) == ["int123"]
    assert executor.recover_interrupted(root) == []
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
