# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""MECC Phase 2 tests — temporary fixtures only; no discovered project
is modified or executed."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

MECC_ROOT = Path(__file__).resolve().parents[1]
SRC = MECC_ROOT / "src"
sys.path.insert(0, str(SRC))

from java1kind_mecc import capabilities, executor, sbom as sbom_mod  # noqa: E402
from java1kind_mecc import synergy, testplan  # noqa: E402
from java1kind_mecc.intelligence import project_facets  # noqa: E402
from java1kind_mecc.readiness import commercial, enterprise  # noqa: E402

CONFIG = {"workspace_root": "/home/hatch/workspace", "concurrency": 1,
          "min_available_memory_mb_for_heavy_ops": 256,
          "scan_exclude_dirs": ["node_modules", ".git", "venv", "__pycache__"]}


def fixture_workspace(tmp_path):
    ws = tmp_path / "ws"
    proj = ws / "demo"
    (proj / "tests").mkdir(parents=True)
    (proj / "package.json").write_text(json.dumps({
        "name": "demo", "version": "1.2.3",
        "scripts": {"test": "jest"},
        "dependencies": {"react": "^18.2.0"},
        "devDependencies": {"jest": "^29.0.0"},
    }), encoding="utf-8")
    (proj / "package-lock.json").write_text("{}", encoding="utf-8")
    (proj / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    (proj / "LICENSE").write_text("fixture license\n", encoding="utf-8")
    (proj / "README.md").write_text(
        "# demo\n\nThis tool solves a problem for teams. API endpoint with webhook integration.\n",
        encoding="utf-8")
    (proj / "tests" / "test_demo.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    gh = proj / ".github" / "workflows"
    gh.mkdir(parents=True)
    (gh / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    return ws, proj


def fixture_config(ws):
    cfg = dict(CONFIG)
    cfg["workspace_root"] = str(ws)
    return cfg


# ---- resource-aware execution engine -------------------------------------

def test_executor_runs_allowlisted_and_journals(tmp_path):
    root = tmp_path / "mecc"
    (root / "logs").mkdir(parents=True)
    res = executor.run_task(root, CONFIG, "unit-op",
                            [sys.executable, "-c", "print('hello')"], timeout_s=30,
                            min_disk_free_gb=0.01)  # /tmp tmpfs is small in this VM (Phase 3 disk guard)
    assert res["status"] == "COMPLETED"
    assert "hello" in res["stdout"]
    journal = (root / "logs" / "operations.jsonl").read_text(encoding="utf-8")
    assert "STARTED" in journal and "COMPLETED" in journal


def test_executor_blocks_shell_strings_and_unlisted():
    assert executor.run_task(MECC_ROOT, CONFIG, "x", "echo hi")["status"] == "BLOCKED"
    res = executor.run_task(MECC_ROOT, CONFIG, "x", ["/bin/rm", "-rf", "/"])
    assert res["status"] == "BLOCKED"
    assert executor.executable_allowed("/usr/bin/python3")
    assert not executor.executable_allowed("/usr/bin/curl")


def test_executor_memory_floor_blocks():
    cfg = dict(CONFIG)
    cfg["min_available_memory_mb_for_heavy_ops"] = 10 ** 9  # impossible floor
    res = executor.run_task(MECC_ROOT, cfg, "heavy", [sys.executable, "-c", "pass"])
    assert res["status"] == "BLOCKED"
    assert "memory" in res["reason"]


def test_executor_timeout_cancels(tmp_path):
    root = tmp_path / "mecc"
    (root / "logs").mkdir(parents=True)
    started = time.time()
    res = executor.run_task(root, CONFIG, "slow",
                            [sys.executable, "-c", "import time; time.sleep(30)"],
                            timeout_s=2, min_disk_free_gb=0.01)
    assert res["status"] == "TIMEOUT"
    assert time.time() - started < 20


def test_executor_recovery_marks_interrupted(tmp_path):
    root = tmp_path / "mecc"
    (root / "logs").mkdir(parents=True)
    journal = root / "logs" / "operations.jsonl"
    journal.write_text(json.dumps(
        {"op": "ghost", "op_id": "abc123", "event": "STARTED"}) + "\n", encoding="utf-8")
    recovered = executor.recover_interrupted(root)
    assert recovered == ["abc123"]
    assert "RECOVERED_INTERRUPTED" in journal.read_text(encoding="utf-8")
    assert executor.recover_interrupted(root) == []  # idempotent


# ---- capability registry ---------------------------------------------------

def test_capability_registry_shape_and_axes():
    data = capabilities.build_registry(MECC_ROOT)
    assert len(data["capabilities"]) >= 15
    for cap in data["capabilities"]:
        for field in ("id", "required_executable", "required_permissions",
                      "required_resources", "supported_project_types",
                      "installation_status", "authorization_status",
                      "verification_status", "security_classification",
                      "failure_behavior"):
            assert field in cap, f"{cap['id']} missing {field}"
    by_id = {c["id"]: c for c in data["capabilities"]}
    # Installed does not imply authorized:
    assert by_id["test.project"]["authorization_status"] == "BLOCKED"
    assert by_id["security.gitleaks"]["installation_status"] == "NOT_AVAILABLE"
    assert by_id["toolchain.java"]["authorization_status"] == "BLOCKED"


# ---- project intelligence ---------------------------------------------------

def test_facets_on_fixture(tmp_path):
    _, proj = fixture_workspace(tmp_path)
    facets = project_facets(proj, set(CONFIG["scan_exclude_dirs"]))
    assert "npm" in facets["build_systems"]
    assert facets["lockfiles"] and facets["lockfiles"][0]["manager"] == "npm"
    assert "dockerfile" in facets["container_configs"]
    assert "github-actions" in facets["ci_cd"]
    assert facets["license_files"] == ["LICENSE"]
    assert "jest" in facets["test_frameworks"]
    assert "react" in facets["declared_dependencies"]["node"]


# ---- test planner -------------------------------------------------------------

def test_plan_never_executes(tmp_path):
    ws, proj = fixture_workspace(tmp_path)
    marker = proj / "EXECUTED_MARKER"
    data = testplan.plan("demo", fixture_config(ws), MECC_ROOT)
    assert data["status"] == "PROPOSED_NOT_EXECUTED"
    assert data["execution_performed"] is False
    assert not marker.exists()
    commands = {c["command"] for c in data["candidate_test_commands"]}
    assert "npm test" in commands
    for cand in data["candidate_test_commands"]:
        assert cand["authorization"] == "SEPARATE_APPROVAL_REQUIRED"
        assert cand["resource_class"] in ("low", "medium", "high")


# ---- readiness analyzers ------------------------------------------------------

def test_enterprise_readiness_evidence(tmp_path):
    ws, _ = fixture_workspace(tmp_path)
    data = enterprise("demo", fixture_config(ws))
    by = {c["criterion"]: c["status"] for c in data["criteria"]}
    assert by["build_configuration"] == "VERIFIED"
    assert by["license_documentation"] == "VERIFIED"
    assert by["ci_cd_readiness"] == "VERIFIED"
    assert by["security_controls"] == "NOT_FOUND"
    assert by["logging_and_observability"] in ("INFERRED", "NOT_TESTED")


def test_commercial_readiness_no_invention(tmp_path):
    ws, _ = fixture_workspace(tmp_path)
    data = commercial("demo", fixture_config(ws))
    by = {c["criterion"]: c["status"] for c in data["criteria"]}
    assert by["product_identity"] == "VERIFIED"
    assert by["customer_problem"] == "INFERRED"  # keyword-based, labelled inferred
    assert "revenue" not in json.dumps(data).lower().replace("no customers, revenue", "")
    assert data["recommendations"]  # gaps produce recommendations


# ---- SBOM manifest mode --------------------------------------------------------

def test_sbom_manifest_marks_incomplete(tmp_path):
    _, proj = fixture_workspace(tmp_path)
    inv = sbom_mod.manifest_inventory(proj)
    assert inv["completeness"] == "INCOMPLETE_RESOLUTION"
    react = next(c for c in inv["components"] if c["name"] == "react")
    assert react["version"] is None
    assert react["declared_spec"] == "^18.2.0"
    assert react["resolution_status"] == "declared_not_resolved"


# ---- synergy -------------------------------------------------------------------

def test_synergy_shared_dependency_edge(tmp_path):
    ws = tmp_path / "ws"
    for name in ("alpha", "beta"):
        proj = ws / name
        proj.mkdir(parents=True)
        (proj / "requirements.txt").write_text("httpx>=0.27\nrequests>=2\n", encoding="utf-8")
        (proj / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    registry = {"projects": [
        {"name": "alpha", "path": str(ws / "alpha"), "types": ["python"],
         "has_tests": False, "is_git_repo": False},
        {"name": "beta", "path": str(ws / "beta"), "types": ["python"],
         "has_tests": False, "is_git_repo": False},
    ]}
    data = synergy.analyze_registry(registry)
    dep_edges = [e for e in data["edges"] if e["type"] == "shared_dependency"]
    assert dep_edges and "httpx" in dep_edges[0]["evidence"]


# ---- CLI integration for new commands -------------------------------------------

def run_cli(*args):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run([sys.executable, "-m", "java1kind_mecc.cli", *args],
                          capture_output=True, text=True, env=env,
                          cwd=str(MECC_ROOT), timeout=1200)


def test_cli_new_commands_smoke():
    assert run_cli("resources", "--json").returncode == 0
    proc = run_cli("capabilities", "--json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["capabilities"]
    proc = run_cli("plan", "recallradar", "--json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["execution_performed"] is False
    assert run_cli("readiness").returncode == 2
    assert run_cli("sbom", "no-such-project-xyz").returncode == 2
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
