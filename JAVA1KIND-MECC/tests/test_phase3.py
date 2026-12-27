# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""MECC Phase 3 tests — synthetic fixtures ONLY.

No discovered project is executed, approved, or modified here.
Sandbox executions run a fixture project created in tmp_path whose
tests assert the isolation properties from inside the sandbox.
"""
import json
import os
import sys
import time
from pathlib import Path

MECC_ROOT = Path(__file__).resolve().parents[1]
SRC = MECC_ROOT / "src"
sys.path.insert(0, str(SRC))

from java1kind_mecc import adapters, approvals, executor, gates  # noqa: E402
from java1kind_mecc import execute as execute_mod  # noqa: E402
from java1kind_mecc import synergy  # noqa: E402
from java1kind_mecc.readiness import release_qualification  # noqa: E402

CONFIG = {"workspace_root": "/home/hatch/workspace", "concurrency": 1,
          "min_available_memory_mb_for_heavy_ops": 256,
          # Fixture config: fixtures and scratch recovery copies live on
          # this VM's small /tmp tmpfs. The production floor (1.0 GB) is
          # in config/mecc.json; disk protection itself is asserted with
          # an explicit huge floor in the preflight test.
          "min_disk_free_gb": 0.01,
          "scan_exclude_dirs": ["node_modules", ".git", "venv", "__pycache__"],
          "max_files_per_project_scan": 20000}

FIXTURE_TEST = '''
import os
import socket


def test_project_is_read_only():
    try:
        with open("/project/marker.txt", "a") as fh:
            fh.write("hack")
        raise AssertionError("project write succeeded — isolation FAILED")
    except OSError:
        pass


def test_network_is_blocked():
    sock = socket.socket()
    sock.settimeout(4)
    try:
        sock.connect(("1.1.1.1", 53))
        raise AssertionError("network reachable — isolation FAILED")
    except OSError:
        pass


def test_host_filesystem_not_visible():
    assert not os.path.exists("/home/hatch/MEMORY.md")
    assert not os.path.exists("/mecc/src")
    assert os.path.exists("/mecc/venv/bin/python")


def test_work_dir_writable_and_artifact_written():
    with open("/work/result.txt", "w") as fh:
        fh.write("fixture-artifact")
    assert open("/project/input.txt").read().strip() == "fixture-input"
'''


def make_fixture(tmp_path, name="fixproj"):
    proj = tmp_path / name
    (proj / "tests").mkdir(parents=True)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "fixproj"\nversion = "0.1.0"\ndependencies = []\n',
        encoding="utf-8")
    (proj / "input.txt").write_text("fixture-input\n", encoding="utf-8")
    (proj / "marker.txt").write_text("do-not-modify\n", encoding="utf-8")
    (proj / "tests" / "test_isolation.py").write_text(FIXTURE_TEST, encoding="utf-8")
    return proj


def approve_fixture(proj, timeout_s=600):
    plan = approvals.build_plan(str(proj), "test", CONFIG, timeout_s=timeout_s)
    record = approvals.create_approval(MECC_ROOT, plan, ttl_minutes=30,
                                       single_use=True, issued_by="phase3-test")
    return plan, record


# ---- journal integrity ------------------------------------------------------

def test_journal_hash_chain_and_tamper(tmp_path):
    root = tmp_path / "mecc"
    (root / "logs").mkdir(parents=True)
    # tmp_path lives on the small /tmp tmpfs in this VM; the disk floor
    # is lowered for the fixture root only (the protection itself is
    # asserted in the preflight test below).
    executor.run_task(root, CONFIG, "chain-op", [sys.executable, "-c", "pass"],
                      timeout_s=30, min_disk_free_gb=0.01)
    state = executor.verify_journal(root)
    assert state["intact"] and state["chained"] >= 2
    journal = root / "logs" / "operations.jsonl"
    lines = journal.read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    entry["event"] = "FORGED"
    lines[0] = json.dumps(entry)
    journal.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert executor.verify_journal(root)["intact"] is False


def test_executor_resource_evidence_and_estimate_block(tmp_path):
    root = tmp_path / "mecc"
    (root / "logs").mkdir(parents=True)
    res = executor.run_task(root, CONFIG, "rss-op",
                            [sys.executable, "-c", "import time; time.sleep(0.3)"],
                            timeout_s=30, min_disk_free_gb=0.01)
    assert res["status"] == "COMPLETED"
    assert res["peak_rss_mb"] > 0
    assert res["disk_free_gb_before"] is not None
    blocked = executor.run_task(root, CONFIG, "huge", [sys.executable, "-c", "pass"],
                                est_memory_mb=10 ** 9, min_disk_free_gb=0.01)
    assert blocked["status"] == "BLOCKED"
    assert "preflight" in blocked["reason"]
    disk_blocked = executor.run_task(root, CONFIG, "diskhog", [sys.executable, "-c", "pass"],
                                     min_disk_free_gb=10 ** 9)
    assert disk_blocked["status"] == "BLOCKED"
    assert "disk protection" in disk_blocked["reason"]


# ---- approvals ----------------------------------------------------------------

def test_approval_lifecycle_and_invalidation(tmp_path):
    proj = make_fixture(tmp_path)
    plan, record = approve_fixture(proj)
    ok, reasons = approvals.validate_approval(MECC_ROOT, record, plan)
    assert ok, reasons
    # Source modification after approval invalidates:
    (proj / "input.txt").write_text("tampered\n", encoding="utf-8")
    plan2 = approvals.build_plan(str(proj), "test", CONFIG)
    ok, reasons = approvals.validate_approval(MECC_ROOT, record, plan2)
    assert not ok and any("digest" in r for r in reasons)
    # Plan modification (different timeout) invalidates:
    (proj / "input.txt").write_text("fixture-input\n", encoding="utf-8")
    plan3 = approvals.build_plan(str(proj), "test", CONFIG, timeout_s=42)
    ok, reasons = approvals.validate_approval(MECC_ROOT, record, plan3)
    assert not ok
    # Expiry invalidates:
    record["expires_at"] = "2000-01-01T00:00:00Z"
    ok, reasons = approvals.validate_approval(MECC_ROOT, record, plan)
    assert not ok and any("expired" in r for r in reasons)


def test_approval_single_use_consumption(tmp_path):
    proj = make_fixture(tmp_path, "fixproj2")
    plan, record = approve_fixture(proj)
    approvals.consume_approval(MECC_ROOT, record)
    ok, reasons = approvals.validate_approval(MECC_ROOT, record, plan)
    assert not ok


def test_symlink_escape_is_flagged(tmp_path):
    proj = make_fixture(tmp_path, "fixproj3")
    os.symlink("/etc/passwd", proj / "escape.txt")
    plan = approvals.build_plan(str(proj), "test", CONFIG)
    assert plan["fs_policy"]["symlinks_escaping_project"]
    record = approvals.create_approval(MECC_ROOT, plan, issued_by="phase3-test")
    ok, reasons = approvals.validate_approval(MECC_ROOT, record, plan)
    assert not ok and any("symlink" in r for r in reasons)


# ---- sandboxed execution (fixtures only) ---------------------------------------

def test_execute_fixture_end_to_end(tmp_path):
    proj = make_fixture(tmp_path, "fixproj4")
    _, record = approve_fixture(proj)
    result = execute_mod.execute_approved(MECC_ROOT, CONFIG, record["approval_id"])
    assert result["status"] == "COMPLETED", result
    assert result["exit_code"] == 0
    bundle = json.loads(Path(result["evidence_bundle"]).read_text(encoding="utf-8"))
    assert bundle["authorization_ref"] == record["approval_id"]
    assert "NOT a signed attestation" in bundle["integrity_note"]
    artifacts = {a["path"] for a in bundle["output_artifacts"]}
    assert "result.txt" in artifacts
    # Project on the host is untouched:
    assert (proj / "marker.txt").read_text(encoding="utf-8") == "do-not-modify\n"
    # Single-use: a second execution is BLOCKED.
    again = execute_mod.execute_approved(MECC_ROOT, CONFIG, record["approval_id"])
    assert again["status"] == "BLOCKED"


def test_execute_unknown_approval_blocked():
    result = execute_mod.execute_approved(MECC_ROOT, CONFIG, "deadbeefdeadbeef")
    assert result["status"] == "BLOCKED"


def test_execute_timeout_kills_process_tree(tmp_path):
    proj = tmp_path / "slowproj"
    (proj / "tests").mkdir(parents=True)
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "slowproj"\nversion = "0.1.0"\ndependencies = []\n', encoding="utf-8")
    (proj / "tests" / "test_slow.py").write_text(
        "import time\n\ndef test_sleeps():\n    time.sleep(60)\n", encoding="utf-8")
    _, record = approve_fixture(proj, timeout_s=5)
    started = time.time()
    result = execute_mod.execute_approved(MECC_ROOT, CONFIG, record["approval_id"])
    assert result["status"] == "TIMEOUT"
    assert time.time() - started < 40


# ---- adapters --------------------------------------------------------------------

def test_adapters_activation_rules(tmp_path):
    java_proj = tmp_path / "jproj"
    java_proj.mkdir()
    (java_proj / "pom.xml").write_text("<project/>\n", encoding="utf-8")
    detected = adapters.detect(java_proj, set())
    assert detected["adapters"][0]["execution_activation"] == "NOT_AVAILABLE"
    node_proj = tmp_path / "nproj"
    node_proj.mkdir()
    (node_proj / "package.json").write_text('{"name":"n","scripts":{"test":"jest"}}', encoding="utf-8")
    detected = adapters.detect(node_proj, set())
    npm = next(a for a in detected["adapters"] if a["id"] == "node.npm_test")
    assert npm["execution_activation"] == "PLANNING_ONLY"  # no node_modules


# ---- security gates -----------------------------------------------------------------

def _fake_report(evidence, bandit_sev=None):
    return {"evidence": evidence,
            "scanners": {"bandit": {"issues_by_severity": bandit_sev or {}}}}


def test_gates_never_convert_unavailable_to_pass():
    policy = dict(gates.DEFAULT_POLICY)
    missing = gates.evaluate(policy, _fake_report([
        {"check": "bandit_sast", "verdict": "NOT_AVAILABLE"},
        {"check": "pip_audit_dependencies", "verdict": "PASS"},
        {"check": "secret_pattern_scan", "verdict": "PASS"},
    ]))
    assert missing["overall"] == "NOT_AVAILABLE"
    policy_tierb = dict(gates.DEFAULT_POLICY)
    policy_tierb["tier_b_required"] = True
    tierb = gates.evaluate(policy_tierb, _fake_report([
        {"check": "bandit_sast", "verdict": "PASS"},
        {"check": "pip_audit_dependencies", "verdict": "PASS"},
        {"check": "secret_pattern_scan", "verdict": "PASS"},
        {"check": "gitleaks_scan", "verdict": "NOT_AVAILABLE"},
    ]))
    assert tierb["overall"] == "NOT_AVAILABLE"
    warn = gates.evaluate(policy, _fake_report([
        {"check": "bandit_sast", "verdict": "WARNING"},
        {"check": "pip_audit_dependencies", "verdict": "PASS"},
        {"check": "secret_pattern_scan", "verdict": "PASS"},
    ]))
    assert warn["overall"] == "WARNING"
    clean = gates.evaluate(policy, _fake_report([
        {"check": "bandit_sast", "verdict": "PASS"},
        {"check": "pip_audit_dependencies", "verdict": "PASS"},
        {"check": "secret_pattern_scan", "verdict": "PASS"},
    ]))
    assert clean["overall"] == "PASS"


# ---- release qualification + synergy extension -----------------------------------------

def test_release_qualification_separates_market_demand(tmp_path):
    proj = make_fixture(tmp_path, "fixproj5")
    cfg = dict(CONFIG)
    cfg["workspace_root"] = str(tmp_path)
    data = release_qualification("fixproj5", cfg)
    assert data["market_demand"]["status"] == "NOT_TESTED"
    by = {c["criterion"]: c["status"] for c in data["technical_readiness"]["criteria"]}
    assert by["test_evidence"] == "NOT_TESTED"
    assert by["security_evidence"] == "NOT_TESTED"


def test_synergy_deployment_edges(tmp_path):
    ws = tmp_path / "ws"
    for name in ("s1", "s2"):
        proj = ws / name
        proj.mkdir(parents=True)
        (proj / "wrangler.toml").write_text('name = "x"\n', encoding="utf-8")
        (proj / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    registry = {"projects": [
        {"name": "s1", "path": str(ws / "s1"), "types": [], "has_tests": False, "is_git_repo": False},
        {"name": "s2", "path": str(ws / "s2"), "types": [], "has_tests": False, "is_git_repo": False},
    ]}
    data = synergy.analyze_registry(registry)
    assert any(e["type"] == "shared_deployment" for e in data["edges"])
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
