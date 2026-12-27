# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Enterprise + commercialization readiness analyzers (Phase 2/3).

Read-only and evidence-based. Each criterion reports:
- VERIFIED   a concrete artifact proves it
- INFERRED   indirect evidence only (keyword/heuristic) — labelled as such
- NOT_FOUND  the expected artifact is absent
- NOT_TESTED the criterion cannot be assessed read-only
Nothing here invents customers, revenue, certifications, or audits.
"""
import json
import re
from pathlib import Path

from . import analyze as analyze_mod
from .intelligence import project_facets, _read_small

VERIFIED, INFERRED, NOT_FOUND, NOT_TESTED = "VERIFIED", "INFERRED", "NOT_FOUND", "NOT_TESTED"


def _criterion(name, status, evidence, detail=""):
    return {"criterion": name, "status": status, "evidence": evidence, "detail": detail}


def _readme_text(root):
    for name in ("README.md", "README", "README.rst"):
        path = Path(root) / name
        if path.is_file():
            return _read_small(path, 60_000)
    return ""


def _has_any(root, names):
    return [n for n in names if (Path(root) / n).is_file() or (Path(root) / n).is_dir()]


def enterprise(path_str, config):
    data = analyze_mod.analyze(path_str, config)
    root = Path(data["path"])
    facets = data["intelligence"]
    readme = _readme_text(root)
    criteria = []

    build_ev = facets["build_systems"] + [lf["file"] for lf in facets["lockfiles"]]
    criteria.append(_criterion(
        "build_configuration", VERIFIED if facets["build_systems"] else NOT_FOUND,
        build_ev, "build system + lockfile presence"))
    criteria.append(_criterion(
        "automated_tests", VERIFIED if (data["has_tests"] or facets["test_frameworks"]) else NOT_FOUND,
        facets["test_frameworks"] or (["test files/dirs detected"] if data["has_tests"] else []),
        "test framework or test files; test EXECUTION is not assessed here"))
    dep_ev = [m for m in data["manifests"]] + [lf["file"] for lf in facets["lockfiles"]]
    criteria.append(_criterion(
        "dependency_management", VERIFIED if data["manifests"] else NOT_FOUND, dep_ev,
        "manifests present; a lockfile strengthens reproducibility"))
    sec_ev = list(facets["security_configs"])
    criteria.append(_criterion(
        "security_controls", VERIFIED if sec_ev else NOT_FOUND, sec_ev,
        "in-repo security configuration only; no scan of this project was run"))
    criteria.append(_criterion(
        "license_documentation", VERIFIED if facets["license_files"] else NOT_FOUND,
        facets["license_files"], "file presence only; license content is not legally verified"))
    criteria.append(_criterion(
        "deployment_configuration", VERIFIED if facets["deployment_manifests"] or facets["container_configs"] else NOT_FOUND,
        facets["deployment_manifests"] + facets["container_configs"], ""))
    logging_hit = bool(re.search(r"(?i)\b(logging|observability|metrics|tracing|opentelemetry|sentry)\b", readme))
    criteria.append(_criterion(
        "logging_and_observability", INFERRED if logging_hit else NOT_TESTED,
        ["README keyword match"] if logging_hit else [],
        "keyword evidence only; code-level logging is not assessed read-only in Phase 2"))
    recovery_files = _has_any(root, ["RECOVERY.md", "BACKUP.md", "docs/RECOVERY.md", "RUNBOOK.md", "docs/RUNBOOK.md"])
    criteria.append(_criterion(
        "recovery_documentation", VERIFIED if recovery_files else NOT_FOUND, recovery_files, ""))
    api_files = _has_any(root, ["openapi.yaml", "openapi.json", "swagger.yaml", "swagger.json", "API.md", "docs/API.md"])
    criteria.append(_criterion(
        "api_documentation", VERIFIED if api_files else (INFERRED if re.search(r"(?i)\bapi\b", readme) else NOT_FOUND),
        api_files or (["README mentions API"] if re.search(r"(?i)\bapi\b", readme) else []), ""))
    version_ev = []
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            if json.loads(_read_small(pkg) or "{}").get("version"):
                version_ev.append("package.json version field")
        except ValueError:
            pass
    if (root / "CHANGELOG.md").is_file():
        version_ev.append("CHANGELOG.md")
    if data["is_git_repo"]:
        version_ev.append("git repository (tags not inspected)")
    criteria.append(_criterion(
        "versioning", VERIFIED if version_ev else NOT_FOUND, version_ev, ""))
    criteria.append(_criterion(
        "ci_cd_readiness", VERIFIED if facets["ci_cd"] else NOT_FOUND, facets["ci_cd"], ""))

    counts = {s: sum(1 for c in criteria if c["status"] == s) for s in (VERIFIED, INFERRED, NOT_FOUND, NOT_TESTED)}
    return {
        "status": "VERIFIED",
        "kind": "enterprise_readiness",
        "project": data["name"], "path": data["path"], "types": data["types"],
        "criteria": criteria, "summary": counts,
        "note": "Evidence-based and read-only. VERIFIED means the artifact exists, "
                "not that it is correct, complete, or audited.",
    }


def commercial(path_str, config):
    data = analyze_mod.analyze(path_str, config)
    root = Path(data["path"])
    facets = data["intelligence"]
    readme = _readme_text(root)
    first_lines = [ln.strip("# ").strip() for ln in readme.splitlines() if ln.strip()][:3]
    criteria = []
    identity_ev = first_lines or ([data["package_json"]["name"]] if data.get("package_json") and data["package_json"].get("name") else [])
    criteria.append(_criterion(
        "product_identity", VERIFIED if identity_ev else NOT_FOUND, identity_ev,
        "from README/package metadata as written by the project"))
    problem_hit = bool(re.search(r"(?i)(problem|pain|challenge|solves|helps|for (sellers|teams|businesses|enterprises))", readme))
    criteria.append(_criterion(
        "customer_problem", INFERRED if problem_hit else NOT_FOUND,
        ["README language match"] if problem_hit else [],
        "inference from project documentation only; no market validation is claimed"))
    api_files = _has_any(root, ["openapi.yaml", "openapi.json", "swagger.json", "swagger.yaml"])
    criteria.append(_criterion(
        "api_or_service_interfaces", VERIFIED if api_files else (INFERRED if re.search(r"(?i)\b(api|endpoint|webhook)\b", readme) else NOT_FOUND),
        api_files or (["README mentions interfaces"] if re.search(r"(?i)\b(api|endpoint|webhook)\b", readme) else []), ""))
    ent = enterprise(path_str, config)
    dep_status = next(c["status"] for c in ent["criteria"] if c["criterion"] == "deployment_configuration")
    criteria.append(_criterion("deployment_readiness", dep_status,
                               next(c["evidence"] for c in ent["criteria"] if c["criterion"] == "deployment_configuration"),
                               "reuses the enterprise deployment evidence"))
    criteria.append(_criterion(
        "licensing_readiness", VERIFIED if facets["license_files"] else NOT_FOUND,
        facets["license_files"], "a LICENSE file is necessary, not sufficient, for licensing"))
    doc_ev = list(facets["documentation"])
    criteria.append(_criterion(
        "documentation", VERIFIED if doc_ev else NOT_FOUND, doc_ev, ""))
    support_ev = _has_any(root, ["SUPPORT.md", "CONTACT.md", ".github/ISSUE_TEMPLATE"])
    criteria.append(_criterion(
        "supportability", VERIFIED if support_ev else NOT_FOUND, support_ev,
        "support channels are assessed by artifact presence only"))
    integration_hit = bool(re.search(r"(?i)(oauth|webhook|integration|api key|sdk)", readme))
    criteria.append(_criterion(
        "enterprise_integration", INFERRED if integration_hit else NOT_TESTED,
        ["README keyword match"] if integration_hit else [],
        "keyword inference; no integration was exercised"))
    sec_status = next(c["status"] for c in ent["criteria"] if c["criterion"] == "security_controls")
    criteria.append(_criterion(
        "security_assurance", sec_status,
        next(c["evidence"] for c in ent["criteria"] if c["criterion"] == "security_controls"),
        "artifact presence only — NOT an audit, certification, or penetration test"))
    ops_ev = [c["criterion"] for c in ent["criteria"]
              if c["criterion"] in ("ci_cd_readiness", "recovery_documentation", "automated_tests")
              and c["status"] == VERIFIED]
    criteria.append(_criterion(
        "operational_maturity", VERIFIED if len(ops_ev) >= 2 else (INFERRED if ops_ev else NOT_FOUND),
        ops_ev, "composed from CI, recovery, and test evidence"))

    recommendations = []
    for c in criteria:
        if c["status"] == NOT_FOUND:
            recommendations.append(f"Add evidence for '{c['criterion']}' (currently NOT_FOUND).")
        elif c["status"] == INFERRED:
            recommendations.append(f"Replace inferred evidence for '{c['criterion']}' with a verifiable artifact.")
    counts = {s: sum(1 for c in criteria if c["status"] == s) for s in (VERIFIED, INFERRED, NOT_FOUND, NOT_TESTED)}
    return {
        "status": "VERIFIED",
        "kind": "commercialization_readiness",
        "project": data["name"], "path": data["path"], "types": data["types"],
        "criteria": criteria, "summary": counts, "recommendations": recommendations,
        "note": "Non-destructive assessment of available evidence. No customers, revenue, "
                "certifications, or completed audits are claimed or implied.",
    }


def release_qualification(path_str, config):
    """Commercial release qualification (Phase 3).

    Technical readiness is assessed from evidence; demonstrated market
    demand is a separate axis and is always NOT_TESTED here — repository
    artifacts cannot prove demand, and none is invented."""
    data = analyze_mod.analyze(path_str, config)
    root = Path(data["path"])
    facets = data["intelligence"]
    readme = _readme_text(root)
    ent = enterprise(path_str, config)
    ent_by = {c["criterion"]: c for c in ent["criteria"]}
    criteria = []

    pkg_ok = bool(data["manifests"]) and ent_by["build_configuration"]["status"] == VERIFIED
    criteria.append(_criterion(
        "product_packaging", VERIFIED if pkg_ok else NOT_FOUND,
        data["manifests"], "manifest + build configuration"))
    lock_ok = bool(facets["lockfiles"])
    dep_ok = ent_by["deployment_configuration"]["status"] == VERIFIED
    criteria.append(_criterion(
        "deployment_reproducibility",
        VERIFIED if (lock_ok and dep_ok) else (INFERRED if lock_ok or dep_ok else NOT_FOUND),
        [lf["file"] for lf in facets["lockfiles"]] + ent_by["deployment_configuration"]["evidence"],
        "requires BOTH a lockfile and a deployment configuration for VERIFIED"))
    criteria.append(_criterion(
        "licensing_documentation", ent_by["license_documentation"]["status"],
        ent_by["license_documentation"]["evidence"], ""))
    criteria.append(_criterion(
        "test_evidence", NOT_TESTED,
        ["test files/framework detected"] if data["has_tests"] else [],
        "No authorized execution evidence exists for this project; detected "
        "tests are not executed results. NOT_TESTED, never upgraded."))
    criteria.append(_criterion(
        "security_evidence", NOT_TESTED, [],
        "No authorized security scan of this project has been run in MECC. "
        "MECC's own scanner results say nothing about this project."))
    api_files = _has_any(root, ["openapi.yaml", "openapi.json", "swagger.yaml", "swagger.json"])
    ver_ok = ent_by["versioning"]["status"] == VERIFIED
    criteria.append(_criterion(
        "api_stability", VERIFIED if (api_files and ver_ok) else (INFERRED if ver_ok else NOT_FOUND),
        api_files + ent_by["versioning"]["evidence"],
        "an API contract file plus versioning evidence; stability itself is a "
        "maintainer commitment, not something a scan can prove"))
    support_ev = _has_any(root, ["SUPPORT.md", "CONTACT.md", ".github/ISSUE_TEMPLATE"])
    ops_ev = support_ev + ent_by["recovery_documentation"]["evidence"]
    criteria.append(_criterion(
        "operational_supportability", VERIFIED if ops_ev else NOT_FOUND, ops_ev, ""))
    criteria.append(_criterion(
        "version_management", ent_by["versioning"]["status"],
        ent_by["versioning"]["evidence"], ""))
    artifact_ev = _has_any(root, ["dist", "release", "releases", "build/artifacts", "artifacts"])
    criteria.append(_criterion(
        "release_artifacts", VERIFIED if artifact_ev else NOT_FOUND, artifact_ev,
        "directory presence only; artifact integrity is assessed at build time"))
    onboard_hit = bool(re.search(r"(?i)(getting started|quickstart|quick start|installation|setup guide)", readme))
    criteria.append(_criterion(
        "customer_onboarding", INFERRED if onboard_hit else NOT_FOUND,
        ["README onboarding language"] if onboard_hit else [],
        "documentation inference only"))

    counts = {s: sum(1 for c in criteria if c["status"] == s) for s in (VERIFIED, INFERRED, NOT_FOUND, NOT_TESTED)}
    return {
        "status": "VERIFIED",
        "kind": "commercial_release_qualification",
        "project": data["name"], "path": data["path"], "types": data["types"],
        "technical_readiness": {"criteria": criteria, "summary": counts},
        "market_demand": {
            "status": NOT_TESTED,
            "detail": "Demonstrated market demand (paying customers, adoption, revenue) "
                      "cannot be assessed from repository evidence and is NOT claimed. "
                      "Technical readiness and market demand are separate axes.",
        },
        "note": "Qualification is evidence-based and read-only. It is not a "
                "certification, audit, or guarantee of commercial success.",
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
