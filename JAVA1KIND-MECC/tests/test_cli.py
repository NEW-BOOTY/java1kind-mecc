# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""MECC self-tests (Phase 1 acceptance). Stdlib + pytest only.

Run via: bin/java1kind test   (or: venv/bin/pytest -q tests/)
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

MECC_ROOT = Path(__file__).resolve().parents[1]
SRC = MECC_ROOT / "src"
sys.path.insert(0, str(SRC))

from java1kind_mecc import resources  # noqa: E402
from java1kind_mecc.logutil import redact  # noqa: E402


def run_cli(*args):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-m", "java1kind_mecc.cli", *args],
        capture_output=True, text=True, env=env, cwd=str(MECC_ROOT), timeout=1200,
    )


def test_help_lists_commands():
    proc = run_cli("help")
    assert proc.returncode == 0
    for word in ("doctor", "projects", "analyze", "test", "security", "sbom", "verify", "report"):
        assert word in proc.stdout


def test_doctor_json():
    proc = run_cli("doctor", "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["status"] == "VERIFIED"
    assert data["concurrency_limit"] == 1
    assert data["resources"]["memory"]["total_mb"] > 1000
    assert "python3" in data["tools"]["system"]


def test_config_concurrency_is_one():
    config = json.loads((MECC_ROOT / "config" / "mecc.json").read_text(encoding="utf-8"))
    assert config["concurrency"] == 1


def test_resources_snapshot():
    snap = resources.snapshot(str(MECC_ROOT))
    assert snap["memory"]["total_mb"] > 0
    assert snap["disk"]["free_gb"] > 0
    assert snap["cpu"]["cpus"] >= 1


def test_projects_discovery_finds_known_projects():
    proc = run_cli("projects", "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    names = {p["name"] for p in data["projects"]}
    assert "waiverdesk" in names
    assert "recallradar" in names
    assert "JAVA1KIND-MECC" not in names  # the command center excludes itself
    recall = next(p for p in data["projects"] if p["name"] == "recallradar")
    assert "python" in recall["types"]
    registry = MECC_ROOT / "projects" / "registry.json"
    assert registry.is_file()
    assert json.loads(registry.read_text(encoding="utf-8"))["project_count"] == data["project_count"]


def test_analyze_valid_project():
    proc = run_cli("analyze", "recallradar", "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["status"] == "VERIFIED"
    assert "python" in data["types"]
    assert data["file_count"] > 0


def test_analyze_invalid_inputs_are_controlled():
    assert run_cli("analyze").returncode == 2
    assert run_cli("analyze", "no-such-project-xyz").returncode == 2
    assert run_cli("analyze", "/etc").returncode == 2  # outside workspace root


def test_external_test_and_build_are_blocked():
    assert run_cli("test", "recallradar").returncode == 3
    assert run_cli("build", "recallradar").returncode == 3
    assert run_cli("package", "recallradar").returncode == 3


def test_unknown_command_is_invalid():
    assert run_cli("frobnicate").returncode == 2


def test_verify_matches_hashlib(tmp_path):
    target = tmp_path / "sample.bin"
    payload = b"java1kind-mecc-verify" * 100
    target.write_bytes(payload)
    proc = run_cli("verify", str(target), "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["sha256"] == hashlib.sha256(payload).hexdigest()


def test_redaction_and_log_cleanliness():
    assert redact("token=abc123secret") == "[REDACTED]"
    assert "abc123secret" not in redact("password: hunter2hunter2")
    # Trigger a logged command carrying a fake secret-shaped argument.
    run_cli("analyze", "token=fakefakefakefake123")
    log_text = (MECC_ROOT / "logs" / "mecc.log").read_text(encoding="utf-8")
    assert "fakefakefakefake123" not in log_text
    for line in log_text.strip().splitlines()[-3:]:
        json.loads(line)  # every log line is valid structured JSON
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
