# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Safe test orchestration — PLANNING only (Phase 2).

Identifies candidate test commands for a project and classifies their
resource needs, filesystem effects, network needs, security risk, and
authorization requirements. It NEVER executes a discovered project's
commands: a plan is a proposal that requires explicit approval.
MECC's own self-tests are the only authorized execution (Phase 1).
"""
from pathlib import Path

from . import analyze as analyze_mod
from .intelligence import project_facets

RESOURCE_CLASS = {
    "low": {"est_memory_mb": 64, "est_cpu": "1 core, seconds"},
    "medium": {"est_memory_mb": 256, "est_cpu": "1 core, minutes"},
    "high": {"est_memory_mb": 1024, "est_cpu": "1+ cores, minutes+"},
}


def _candidates(data, facets):
    cands = []
    types = set(data["types"])
    pkg_scripts = (data.get("package_json") or {}).get("script_names") or []
    if "python" in types and (data["has_tests"] or facets["test_frameworks"]):
        cands.append({
            "command": "python -m pytest",
            "ecosystem": "python",
            "resource_class": "medium",
            "basis": "python manifest + tests/framework detected",
        })
    if "node" in types and "test" in pkg_scripts:
        cands.append({
            "command": "npm test",
            "ecosystem": "node",
            "resource_class": "medium",
            "basis": "package.json defines a 'test' script (contents not inspected for execution)",
        })
    if "java-maven" in types:
        cands.append({
            "command": "mvn test",
            "ecosystem": "java-maven",
            "resource_class": "high",
            "basis": "pom.xml detected; toolchain NOT_AVAILABLE in this environment",
            "toolchain_status": "NOT_AVAILABLE",
        })
    if "java-gradle" in types:
        cands.append({
            "command": "gradle test",
            "ecosystem": "java-gradle",
            "resource_class": "high",
            "basis": "gradle build file detected; toolchain NOT_AVAILABLE in this environment",
            "toolchain_status": "NOT_AVAILABLE",
        })
    if "rust" in types:
        cands.append({
            "command": "cargo test",
            "ecosystem": "rust",
            "resource_class": "high",
            "basis": "Cargo.toml detected; toolchain NOT_AVAILABLE in this environment",
            "toolchain_status": "NOT_AVAILABLE",
        })
    if "go" in types:
        cands.append({
            "command": "go test ./...",
            "ecosystem": "go",
            "resource_class": "medium",
            "basis": "go.mod detected; toolchain NOT_AVAILABLE in this environment",
            "toolchain_status": "NOT_AVAILABLE",
        })
    for cand in cands:
        cand.update(RESOURCE_CLASS[cand["resource_class"]])
        cand["possible_filesystem_modifications"] = (
            "POSSIBLE — test runs commonly write caches, coverage data, and build outputs"
        )
        cand["network_requirements"] = (
            "POSSIBLE — dependency resolution or test fixtures may use the network; "
            "not verified without execution"
        )
        cand["security_risk"] = (
            "Executes third-party project code with the VM's privileges (root). "
            "Treat as untrusted until reviewed."
        )
    return cands


def plan(path_str, config, mecc_root):
    data = analyze_mod.analyze(path_str, config)
    facets = project_facets(Path(data["path"]), set(config.get("scan_exclude_dirs", [])))
    is_mecc_self = Path(data["path"]) == Path(mecc_root)
    candidates = _candidates(data, facets)
    for cand in candidates:
        cand["authorization"] = (
            "AUTHORIZED (MECC self-tests, Phase 1)" if is_mecc_self
            else "SEPARATE_APPROVAL_REQUIRED"
        )
    return {
        "status": "PROPOSED_NOT_EXECUTED",
        "project": data["name"],
        "path": data["path"],
        "types": data["types"],
        "candidate_test_commands": candidates,
        "execution_performed": False,
        "approval_contract": (
            "No candidate command runs without an explicit, per-project approval "
            "recorded by the owner. Planning is read-only."
        ),
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
