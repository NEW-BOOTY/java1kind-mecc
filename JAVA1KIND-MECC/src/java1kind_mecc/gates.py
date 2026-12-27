# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Configurable security gate policies (Phase 3).

Policy lives in config/security_gates.json and is data, not code.
Evaluation consumes security-evidence checks and produces a verdict
from PASS / FAIL / WARNING / NOT_TESTED / NOT_AVAILABLE / BLOCKED.
A required check that is NOT_AVAILABLE makes the gate NOT_AVAILABLE —
it can never be converted into a PASS.
"""
import json
from pathlib import Path

DEFAULT_POLICY = {
    "version": "1.0",
    "required_checks": ["bandit_sast", "pip_audit_dependencies", "secret_pattern_scan"],
    "tier_b_required": False,
    "fail_on_bandit_severities": ["HIGH", "MEDIUM"],
    "warn_on_bandit_severities": ["LOW"],
    "fail_on_vulnerable_dependencies": True,
    "fail_on_secret_findings": True,
}


def load_policy(mecc_root):
    path = Path(mecc_root) / "config" / "security_gates.json"
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return dict(DEFAULT_POLICY)


def evaluate(policy, security_report):
    evidence = {e["check"]: e["verdict"] for e in security_report.get("evidence", [])}
    scanners = security_report.get("scanners", {})
    outcomes = []
    for check in policy.get("required_checks", []):
        verdict = evidence.get(check, "NOT_TESTED")
        outcomes.append({"check": check, "verdict": verdict, "required": True})
    if policy.get("tier_b_required"):
        for check in ("semgrep_scan", "gitleaks_scan", "trivy_scan", "syft_scan"):
            outcomes.append({"check": check,
                             "verdict": evidence.get(check, "NOT_AVAILABLE"),
                             "required": True})
    # Policy refinements on top of raw evidence:
    notes = []
    bandit = scanners.get("bandit", {})
    sev = bandit.get("issues_by_severity", {})
    if any(sev.get(f"SEVERITY.{s}", 0) for s in policy.get("fail_on_bandit_severities", [])):
        outcomes.append({"check": "policy.bandit_severity", "verdict": "FAIL", "required": True})
        notes.append("bandit HIGH/MEDIUM severities fail the gate by policy")
    verdicts = [o["verdict"] for o in outcomes]
    if "FAIL" in verdicts:
        overall = "FAIL"
    elif "BLOCKED" in verdicts:
        overall = "BLOCKED"
    elif "NOT_AVAILABLE" in verdicts:
        overall = "NOT_AVAILABLE"
    elif "NOT_TESTED" in verdicts:
        overall = "NOT_TESTED"
    elif "WARNING" in verdicts:
        overall = "WARNING"
    else:
        overall = "PASS"
    return {
        "kind": "security_gate_evaluation",
        "policy_version": policy.get("version"),
        "overall": overall,
        "outcomes": outcomes,
        "notes": notes,
        "rule": "A required check that is NOT_AVAILABLE or NOT_TESTED can never "
                "produce a PASS gate verdict.",
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
