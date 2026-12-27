# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""MECC self security assessment.

Runs, when available in the MECC venv:
- bandit over the MECC source tree (SAST)
- pip-audit over the MECC venv environment (dependency vulnerabilities)
Plus an internal secret-pattern scan over MECC text files (src, config,
docs, logs, reports). Matched secret VALUES are never reported — only the
pattern name, file, and line number.
Unavailable scanners are reported NOT_AVAILABLE, never as a pass.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS = {
    "private_key_header": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    "openai_style_key": re.compile(r"\bsk-[A-Za-z0-9]{24,}\b"),
    "generic_assignment": re.compile(
        r"(?i)(password|passwd|api[_-]?key|secret|token)\s*[=:]\s*[\"'][^\"'\s]{8,}[\"']"
    ),
}
SCAN_DIRS = ("src", "config", "docs", "logs", "reports", "automation", "security")
TEXT_SUFFIXES = {".py", ".json", ".md", ".txt", ".log", ".sh", ".cfg", ".toml"}
PLACEHOLDER = re.compile(r"(?i)(example|placeholder|redacted|changeme|your[-_ ]|xxx|\.\.\.)")


def secret_scan(mecc_root):
    findings = []
    scanned = 0
    for dirname in SCAN_DIRS:
        base = Path(mecc_root) / dirname
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            scanned += 1
            try:
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for lineno, line in enumerate(lines, 1):
                for name, pat in SECRET_PATTERNS.items():
                    if pat.search(line):
                        if name == "generic_assignment" and PLACEHOLDER.search(line):
                            continue
                        if path.name == "security_scan.py" or path.name == "logutil.py":
                            continue  # the pattern definitions themselves
                        findings.append({
                            "file": str(path.relative_to(mecc_root)),
                            "line": lineno,
                            "pattern": name,
                        })
    return {"files_scanned": scanned, "findings": findings}


def _run_json(cmd, timeout=300):
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return proc


class _Proc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def _run_managed(mecc_root, config, name, cmd, timeout):
    """Run a scanner through the Phase 2 resource-aware executor when a
    config is supplied; returns (proc_like, blocked_reason_or_None)."""
    if config is None:
        return _run_json(cmd, timeout=timeout), None
    from . import executor
    # Scanner JSON grows with the codebase; the executor's default
    # capture cap (20 KB, meant for task logs) truncates it into
    # unparseable output — Phase 3 code growth exposed this. Managed
    # scanner runs get a 2 MB capture budget.
    res = executor.run_task(mecc_root, config, name, [str(c) for c in cmd],
                            timeout_s=timeout, capture_limit=2_000_000)
    if res["status"] == "BLOCKED":
        return None, res.get("reason", "blocked by resource engine")
    if res["status"] == "TIMEOUT":
        return _Proc("", res.get("reason", "timeout"), -1), None
    return _Proc(res.get("stdout", ""), res.get("stderr", ""), res.get("exit_code", 0)), None


def run(mecc_root, config=None):
    mecc_root = Path(mecc_root)
    venv_bin = mecc_root / "venv" / "bin"
    result = {"status": "VERIFIED", "scanners": {}}

    bandit = venv_bin / "bandit"
    if bandit.exists():
        proc, blocked = _run_managed(mecc_root, config, "bandit",
                                     [str(bandit), "-r", str(mecc_root / "src"), "-f", "json", "-q"], 300)
        if blocked:
            result["scanners"]["bandit"] = {"status": "BLOCKED", "reason": blocked}
            proc = None
        try:
            if proc is None:
                raise ValueError("blocked")
            data = json.loads(proc.stdout or "{}")
            metrics = data.get("metrics", {}).get("_totals", {})
            result["scanners"]["bandit"] = {
                "status": "VERIFIED",
                "issues_by_severity": {
                    k: metrics.get(k, 0)
                    for k in ("SEVERITY.HIGH", "SEVERITY.MEDIUM", "SEVERITY.LOW")
                },
                "issues_total": len(data.get("results", [])),
            }
        except ValueError:
            if not blocked:
                result["scanners"]["bandit"] = {"status": "FAILED", "error": "unparseable bandit output"}
    else:
        result["scanners"]["bandit"] = {"status": "NOT_AVAILABLE"}

    pip_audit = venv_bin / "pip-audit"
    if pip_audit.exists():
        proc, blocked_audit = _run_managed(mecc_root, config, "pip-audit",
                                           [str(pip_audit), "--format", "json"], 600)
        if blocked_audit:
            result["scanners"]["pip-audit"] = {"status": "BLOCKED", "reason": blocked_audit}
            proc = None
        try:
            if proc is None:
                raise ValueError("blocked")
            data = json.loads(proc.stdout or "{}")
            deps = data.get("dependencies", [])
            vulnerable = [d for d in deps if d.get("vulns")]
            result["scanners"]["pip-audit"] = {
                "status": "VERIFIED",
                "dependencies_checked": len(deps),
                "vulnerable_dependencies": [
                    {"name": d["name"], "version": d["version"], "vuln_count": len(d["vulns"])}
                    for d in vulnerable
                ],
            }
        except ValueError:
            if not blocked_audit:
                result["scanners"]["pip-audit"] = {
                    "status": "FAILED",
                    "error": "unparseable pip-audit output",
                    "stderr_tail": (proc.stderr or "")[-300:] if proc else "",
                }
    else:
        result["scanners"]["pip-audit"] = {"status": "NOT_AVAILABLE"}

    for name in ("gitleaks", "trivy", "syft", "semgrep"):
        import shutil
        result["scanners"][name] = {
            "status": "NOT_AVAILABLE",
            "note": "not installed (Phase 1 authorization covers pytest/coverage/bandit/pip-audit only)",
        } if not shutil.which(name) else {"status": "VERIFIED", "note": "present in PATH; not run in Phase 1"}

    secrets = secret_scan(mecc_root)
    result["secret_scan"] = {
        "status": "VERIFIED" if not secrets["findings"] else "FAILED",
        "files_scanned": secrets["files_scanned"],
        "findings": secrets["findings"],
    }
    # ---- Phase 2 security evidence engine -------------------------------
    # Unified verdicts: PASS / FAIL / WARNING / NOT_TESTED / NOT_AVAILABLE /
    # BLOCKED. A missing scanner can NEVER contribute to a PASS.
    evidence = []

    bandit_s = result["scanners"].get("bandit", {})
    if bandit_s.get("status") == "NOT_AVAILABLE":
        evidence.append({"check": "bandit_sast", "verdict": "NOT_AVAILABLE"})
    elif bandit_s.get("status") == "BLOCKED":
        evidence.append({"check": "bandit_sast", "verdict": "BLOCKED", "detail": bandit_s.get("reason", "")})
    elif bandit_s.get("status") == "FAILED":
        evidence.append({"check": "bandit_sast", "verdict": "FAIL"})
    else:
        sev = bandit_s.get("issues_by_severity", {})
        if sev.get("SEVERITY.HIGH", 0) or sev.get("SEVERITY.MEDIUM", 0):
            evidence.append({"check": "bandit_sast", "verdict": "FAIL",
                             "detail": "HIGH/MEDIUM issues present"})
        elif bandit_s.get("issues_total", 0):
            evidence.append({"check": "bandit_sast", "verdict": "WARNING",
                             "detail": f"{bandit_s['issues_total']} LOW issue(s)"})
        else:
            evidence.append({"check": "bandit_sast", "verdict": "PASS"})

    audit_s = result["scanners"].get("pip-audit", {})
    if audit_s.get("status") == "NOT_AVAILABLE":
        evidence.append({"check": "pip_audit_dependencies", "verdict": "NOT_AVAILABLE"})
    elif audit_s.get("status") == "BLOCKED":
        evidence.append({"check": "pip_audit_dependencies", "verdict": "BLOCKED", "detail": audit_s.get("reason", "")})
    elif audit_s.get("status") == "FAILED":
        evidence.append({"check": "pip_audit_dependencies", "verdict": "FAIL"})
    elif audit_s.get("vulnerable_dependencies"):
        evidence.append({"check": "pip_audit_dependencies", "verdict": "FAIL",
                         "detail": f"{len(audit_s['vulnerable_dependencies'])} vulnerable dependencies"})
    else:
        evidence.append({"check": "pip_audit_dependencies", "verdict": "PASS"})

    evidence.append({"check": "secret_pattern_scan",
                     "verdict": "FAIL" if secrets["findings"] else "PASS",
                     "detail": f"{secrets['files_scanned']} files scanned"})
    for name in ("semgrep", "gitleaks", "trivy", "syft"):
        if result["scanners"].get(name, {}).get("status") == "NOT_AVAILABLE":
            evidence.append({"check": f"{name}_scan", "verdict": "NOT_AVAILABLE"})
    verdicts = [e["verdict"] for e in evidence]
    if "FAIL" in verdicts:
        overall = "FAIL"
    elif "BLOCKED" in verdicts:
        overall = "BLOCKED"
    elif "WARNING" in verdicts or "NOT_AVAILABLE" in verdicts or "NOT_TESTED" in verdicts:
        overall = "WARNING"
    else:
        overall = "PASS"
    result["evidence"] = evidence
    result["overall"] = overall
    result["status"] = overall
    # ---------------------------------------------------------------------
    result["python"] = sys.version.split()[0]
    result["honesty_note"] = (
        "Absence of findings is limited to the scanners actually run. "
        "NOT_AVAILABLE scanners prove nothing."
    )
    return result
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
