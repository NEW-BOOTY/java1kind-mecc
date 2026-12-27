# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Capability registry (Phase 2).

A capability is described independently of any single tool run:
id, required executable, permissions, resources, supported project
types, installation status, authorization, verification status,
security classification, and failure behavior.

Statuses are deliberately distinct:
- installation: AVAILABLE / NOT_AVAILABLE
- authorization: AUTHORIZED / BLOCKED (a tool being installed does NOT
  make its execution authorized)
- verification: VERIFIED / NOT_TESTED / FAILED
"""
import json
import shutil
import time
from pathlib import Path

STATUSES = ("AVAILABLE", "AUTHORIZED", "VERIFIED", "NOT_AVAILABLE", "BLOCKED", "FAILED")


def _cap(cid, name, executable, permissions, resources_req, types, install,
         authorized, verified, classification, failure):
    return {
        "id": cid, "name": name, "required_executable": executable,
        "required_permissions": permissions, "required_resources": resources_req,
        "supported_project_types": types, "installation_status": install,
        "authorization_status": authorized, "verification_status": verified,
        "security_classification": classification, "failure_behavior": failure,
    }


def build_registry(mecc_root):
    mecc_root = Path(mecc_root)
    venv_bin = mecc_root / "venv" / "bin"

    def venv_tool(name):
        return "AVAILABLE" if (venv_bin / name).exists() else "NOT_AVAILABLE"

    def sys_tool(name):
        return "AVAILABLE" if shutil.which(name) else "NOT_AVAILABLE"

    caps = [
        _cap("env.doctor", "Environment diagnostics", "python3 (stdlib)",
             ["read /proc, PATH probe"], {"memory_mb": 16}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "reports FAILED with the probe error"),
        _cap("project.discovery", "Read-only project discovery", "python3 (stdlib)",
             ["read workspace"], {"memory_mb": 64}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "project marked with scan error; others still reported"),
        _cap("project.intelligence", "Multi-language project intelligence", "python3 (stdlib)",
             ["read project files"], {"memory_mb": 64},
             ["python", "node", "java-maven", "java-gradle", "go", "rust", "unknown"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "facets report NOT_FOUND rather than guessing"),
        _cap("test.mecc_self", "MECC self-test execution", "pytest (MECC venv)",
             ["execute MECC tests"], {"memory_mb": 256}, ["python (MECC itself)"],
             venv_tool("pytest"), "AUTHORIZED", "VERIFIED", "internal",
             "non-zero exit -> FAILED report with output tail"),
        _cap("test.project", "Discovered-project test execution", "project-defined",
             ["execute third-party code"], {"memory_mb": 512}, ["all"],
             "AVAILABLE", "BLOCKED", "NOT_TESTED", "high — executes untrusted code",
             "refused with BLOCKED until separate per-project approval is recorded"),
        _cap("build.project", "Discovered-project build/package", "project-defined",
             ["execute third-party code", "write build outputs"], {"memory_mb": 512}, ["all"],
             "AVAILABLE", "BLOCKED", "NOT_TESTED", "high — executes untrusted code",
             "refused with BLOCKED until separate authorization"),
        _cap("security.bandit", "Python SAST (Bandit)", "bandit (MECC venv)",
             ["read source"], {"memory_mb": 128}, ["python"],
             venv_tool("bandit"), "AUTHORIZED", "VERIFIED", "internal",
             "missing -> NOT_AVAILABLE in evidence; never a PASS"),
        _cap("security.pip_audit", "Dependency vulnerability audit", "pip-audit (MECC venv)",
             ["read venv inventory", "network: PyPI advisory DB"], {"memory_mb": 256}, ["python"],
             venv_tool("pip-audit"), "AUTHORIZED", "VERIFIED", "internal",
             "missing or unparseable -> NOT_AVAILABLE/FAILED; never a PASS"),
        _cap("security.secret_scan", "Secret-pattern scan (stdlib)", "python3 (stdlib)",
             ["read MECC files"], {"memory_mb": 32}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "findings reported as pattern+file+line only, values never printed"),
        _cap("security.semgrep", "Semgrep SAST", "semgrep",
             ["read source"], {"memory_mb": 512}, ["python", "javascript", "typescript", "java", "go"],
             sys_tool("semgrep"), "BLOCKED", "NOT_TESTED", "internal",
             "not installed (Tier B not authorized); evidence reports NOT_AVAILABLE"),
        _cap("security.gitleaks", "Gitleaks secret scanning", "gitleaks",
             ["read files"], {"memory_mb": 128}, ["all"],
             sys_tool("gitleaks"), "BLOCKED", "NOT_TESTED", "internal",
             "not installed (Tier B not authorized); evidence reports NOT_AVAILABLE"),
        _cap("security.trivy", "Trivy vulnerability scanning", "trivy",
             ["read files"], {"memory_mb": 512}, ["all"],
             sys_tool("trivy"), "BLOCKED", "NOT_TESTED", "internal",
             "not installed (Tier B not authorized); evidence reports NOT_AVAILABLE"),
        _cap("sbom.mecc", "SBOM of MECC venv (resolved)", "pip (MECC venv)",
             ["read venv inventory"], {"memory_mb": 64}, ["python"],
             venv_tool("pip"), "AUTHORIZED", "VERIFIED", "internal",
             "missing venv -> MISSING_TOOL error, no SBOM written"),
        _cap("sbom.manifest", "Manifest-derived dependency inventory", "python3 (stdlib)",
             ["read manifests"], {"memory_mb": 32},
             ["python", "node", "java-maven", "go", "rust"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "output always marked INCOMPLETE_RESOLUTION; versions never invented"),
        _cap("readiness.enterprise", "Enterprise readiness analysis", "python3 (stdlib)",
             ["read project files"], {"memory_mb": 64}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "criteria report NOT_FOUND/NOT_TESTED instead of inferred passes"),
        _cap("readiness.commercial", "Commercialization readiness analysis", "python3 (stdlib)",
             ["read project files"], {"memory_mb": 64}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "no customers, revenue, or certifications are ever inferred"),
        _cap("synergy.platform", "Platform synergy analysis", "python3 (stdlib)",
             ["read registry + manifests"], {"memory_mb": 64}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "edges require evidence (shared dep, shared type, cross-reference)"),
        _cap("toolchain.java", "Java build toolchain", "java/javac/mvn/gradle",
             ["install (not granted)"], {"memory_mb": 1024}, ["java-maven", "java-gradle"],
             sys_tool("java"), "BLOCKED", "NOT_TESTED", "internal",
             "detection only; installation requires separate authorization (Tier C)"),
        _cap("toolchain.go_rust", "Go / Rust toolchains", "go/cargo",
             ["install (not granted)"], {"memory_mb": 1024}, ["go", "rust"],
             sys_tool("go"), "BLOCKED", "NOT_TESTED", "internal",
             "detection only; installation requires separate authorization"),
        _cap("runtime.containers", "Container runtime", "docker/podman",
             ["install (not granted)"], {"memory_mb": 1024}, ["all"],
             sys_tool("docker"), "BLOCKED", "NOT_TESTED", "internal",
             "absent by design; MECC keeps a first-class no-Docker path"),
        _cap("execution.authorization", "Plan-bound execution approvals", "python3 (stdlib)",
             ["issue/validate/consume approval records under MECC security/"],
             {"memory_mb": 32}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "any digest/expiry/consumption mismatch -> execution BLOCKED"),
        _cap("execution.sandbox", "Sandboxed execution backend (fixtures)", "unshare + chroot",
             ["namespaces, bind mounts, chroot — operated by the MECC supervisor"],
             {"memory_mb": 256}, ["python", "node"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "runtime probe failure -> execution BLOCKED, never an unsandboxed fallback"),
        _cap("execution.discovered_projects", "Execution of discovered projects", "sandbox backend",
             ["separate per-project owner approval (not granted in Phase 3)"],
             {"memory_mb": 512}, ["all"],
             "AVAILABLE", "BLOCKED", "NOT_TESTED", "high — executes untrusted code",
             "refused in Phase 3 by directive §11 even though the backend exists"),
        _cap("security.gates", "Configurable security gate policies", "python3 (stdlib)",
             ["read security evidence + policy config"], {"memory_mb": 16}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "required NOT_AVAILABLE check -> gate NOT_AVAILABLE, never PASS"),
        _cap("snapshot.capture", "Immutable source snapshots", "python3 (stdlib)",
             ["read project tree, write MECC build/snapshots"], {"memory_mb": 64}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "unsafe symlink/hardlink/special file -> snapshot creation refused"),
        _cap("qualification.requests", "Pending authorization requests", "python3 (stdlib)",
             ["write MECC reports"], {"memory_mb": 32}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "a request authorizes nothing; granting is a separate owner act"),
        _cap("evidence.bundles", "Execution evidence bundles", "python3 (stdlib)",
             ["write artifacts/evidence"], {"memory_mb": 32}, ["all"],
             "AVAILABLE", "AUTHORIZED", "VERIFIED", "internal",
             "hashes are locally generated SHA-256, explicitly NOT signed attestations"),
        _cap("bridge.integration", "JAVA1KIND Bridge integration", "existing connector",
             ["OAuth scopes bridge.read/search/analyze"], {"memory_mb": 32}, ["all"],
             "AVAILABLE", "AUTHORIZED", "NOT_TESTED", "external service",
             "Phase 2 does not exercise the Bridge; read-only when used, never bypass OAuth"),
    ]
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "registry_version": "2.0",
        "status_vocabulary": list(STATUSES),
        "note": "Installation, authorization, and verification are independent axes. "
                "An installed tool is not thereby authorized; an authorized capability "
                "is not thereby verified.",
        "capabilities": caps,
    }


def write_registry(mecc_root):
    data = build_registry(mecc_root)
    path = Path(mecc_root) / "config" / "capabilities.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return path, data
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
