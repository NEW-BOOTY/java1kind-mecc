# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""java1kind — JAVA1KIND MECC command line interface (Phase 1).

Exit codes: 0 ok · 1 failed · 2 invalid input · 3 blocked (separate
authorization required) · 4 required tool missing.
Commands never silently succeed: missing tools and unauthorized
operations produce an explicit status and a non-zero exit.
"""
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from . import analyze as analyze_mod
from . import approvals, capabilities, discovery, doctor, execute, executor
from . import gates, qualify, readiness, resources, snapshots
from . import sbom as sbom_mod
from . import security_scan, synergy, testplan
from .logutil import log_event

MECC_ROOT = Path(__file__).resolve().parents[2]
EXIT_OK, EXIT_FAILED, EXIT_INVALID, EXIT_BLOCKED, EXIT_MISSING = 0, 1, 2, 3, 4

HELP = """java1kind — JAVA1KIND MECC (Phase 1)

Usage: java1kind <command> [options]

  doctor              Environment health (OS, tools, memory, disk)
  projects            Discover projects in the workspace (read-only)
  analyze <path>      Analyze one project directory (read-only)
  test                Run the MECC self-test suite (pytest, MECC venv)
  test <path>         BLOCKED in Phase 1: running another project's tests
                      executes its code and needs separate authorization
  security            MECC self security assessment (bandit, pip-audit,
                      secret-pattern scan of MECC files and logs)
  sbom                Generate an SBOM of the MECC venv into artifacts/
  sbom <path>         Manifest-derived dependency inventory for a project
                      (always marked INCOMPLETE_RESOLUTION)
  resources           Resource inspection (memory/CPU/disk), concurrency,
                      and interrupted-operation recovery scan
  capabilities        Capability registry (installed vs authorized vs verified)
  plan <path>         Proposed test-execution plan for a project
                      (never executes; approval required)
  readiness <path>    Enterprise readiness analysis (read-only, evidence-based)
  commercial <path>   Commercialization readiness analysis (read-only)
  synergy             Proposed platform integration graph across projects
  exec-plan <path>    Build a Phase 3 execution plan (adapter-bound, digest)
  approve <path>      Issue a plan-bound approval (owner action; --operation
                      test|build, --ttl minutes). Approvals expire and are
                      single-use; plan/source changes invalidate them.
  execute --approval <id>
                      Execute an approved plan inside the sandbox, with an
                      evidence bundle. In Phase 3 this is exercised on
                      synthetic fixtures only; discovered projects remain
                      outside this phase's authorization.
  snapshot <path>     Create + verify an immutable source snapshot
                      (Phase 4) under build/snapshots/
  qualify-request <snapshot-dir>
                      Prepare a PENDING authorization request for the
                      snapshot (no approval is created)
  gate                Evaluate the security gate policy over the latest
                      MECC security evidence
  release-check <path>  Commercial release qualification (read-only)
  audit               Verify the hash-chained operation journal
  verify <file>       Print SHA-256 of a file (integrity evidence)
  report              Aggregate latest reports into an engineering report
  build <path>        BLOCKED in Phase 1 (separate authorization required)
  package <path>      BLOCKED in Phase 1 (separate authorization required)
  help                This text

Global option: --json   Machine-readable output.
Reports are written under reports/ as JSON (+ Markdown where noted).
"""


def load_config():
    cfg_path = MECC_ROOT / "config" / "mecc.json"
    try:
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"workspace_root": "/home/hatch/workspace", "concurrency": 1}


def emit(data, as_json, human=None):
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=True))
    elif human:
        print(human)
    else:
        print(json.dumps(data, indent=2, sort_keys=True))


def write_report(name, data):
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = MECC_ROOT / "reports" / f"{name}-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    latest = MECC_ROOT / "reports" / f"{name}-latest.json"
    latest.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return path


def cmd_doctor(args, as_json, config):
    data = doctor.run(MECC_ROOT, config)
    report = write_report("doctor", data)
    human = (
        f"MECC doctor: {data['status']}\n"
        f"OS: {data['os']['platform']}\n"
        f"Python: {data['os']['python']}  CPUs: {data['resources']['cpu']['cpus']}  "
        f"Concurrency limit: {data['concurrency_limit']}\n"
        f"Memory: {data['resources']['memory']['available_mb']} MB available / "
        f"{data['resources']['memory']['total_mb']} MB total\n"
        f"Disk ({data['resources']['disk']['path']}): {data['resources']['disk']['free_gb']} GB free\n"
        f"System tools found: {len(data['tools']['system'])}  missing: {', '.join(data['tools']['missing']) or 'none'}\n"
        f"MECC venv tools: " + ", ".join(
            f"{k}={'yes' if v else 'no'}" for k, v in data['tools']['mecc_venv'].items()
        ) + f"\nReport: {report}"
    )
    emit(data, as_json, human)
    return EXIT_OK


def cmd_projects(args, as_json, config):
    data = discovery.discover(config)
    registry_path = MECC_ROOT / "projects" / "registry.json"
    registry_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    report = write_report("projects", data)
    lines = [f"Discovered {data.get('project_count', 0)} projects under {data.get('workspace_root')}:"]
    for p in data.get("projects", []):
        lines.append(
            f"- {p['name']}: types={','.join(p['types']) or 'unknown'} "
            f"files={p['file_count']} tests={'yes' if p['has_tests'] else 'no'} git={'yes' if p['is_git_repo'] else 'no'}"
        )
    lines.append(f"Registry: {registry_path}\nReport: {report}")
    emit(data, as_json, "\n".join(lines))
    return EXIT_OK if data["status"] == "VERIFIED" else EXIT_FAILED


def cmd_analyze(args, as_json, config):
    if not args:
        print("error: analyze requires a project path", file=sys.stderr)
        return EXIT_INVALID
    try:
        data = analyze_mod.analyze(args[0], config)
    except analyze_mod.AnalysisError as exc:
        emit({"status": "INVALID", "error": str(exc)}, as_json, f"error: {exc}")
        return EXIT_INVALID
    report = write_report(f"analyze-{Path(data['path']).name}", data)
    human = (
        f"{data['name']}: types={','.join(data['types']) or 'unknown'} files={data['file_count']} "
        f"tests={'yes' if data['has_tests'] else 'no'} git={'yes' if data['is_git_repo'] else 'no'}\n"
        f"Languages: {data['languages_by_file_count']}\nReport: {report}"
    )
    emit(data, as_json, human)
    return EXIT_OK


def cmd_test(args, as_json, config):
    if args:
        data = {
            "status": "BLOCKED",
            "reason": "Running another project's test suite executes its code. "
                      "Phase 1 authorization excludes executing discovered projects; "
                      "separate authorization is required.",
            "project": args[0],
        }
        emit(data, as_json, "BLOCKED: " + data["reason"])
        return EXIT_BLOCKED
    pytest_bin = MECC_ROOT / "venv" / "bin" / "pytest"
    if not pytest_bin.exists():
        data = {"status": "MISSING_TOOL", "error": "pytest not found in MECC venv"}
        emit(data, as_json, "error: pytest not found in MECC venv — run the Phase 1 initialization first")
        return EXIT_MISSING
    # Phase 2: self-tests run through the resource-aware execution engine
    # (memory floor, concurrency 1, timeout, operation journal).
    result = executor.run_task(
        MECC_ROOT, config, "mecc-self-tests",
        [str(pytest_bin), "-q", str(MECC_ROOT / "tests")],
        timeout_s=900, cwd=MECC_ROOT,
    )
    if result["status"] == "BLOCKED":
        data = {"status": "BLOCKED", "reason": result.get("reason", ""), "scope": "MECC self-test suite only"}
        report = write_report("test", data)
        emit(data, as_json, "BLOCKED: " + data["reason"] + f"\nReport: {report}")
        return EXIT_BLOCKED
    stdout = result.get("stdout", "")
    stderr = result.get("stderr", "")
    data = {
        "status": "VERIFIED" if result["status"] == "COMPLETED" else "FAILED",
        "engine_status": result["status"],
        "exit_code": result.get("exit_code"),
        "duration_s": result.get("duration_s"),
        "stdout_tail": stdout.strip().splitlines()[-5:] if stdout.strip() else [],
        "stderr_tail": stderr.strip().splitlines()[-5:] if stderr.strip() else [],
        "scope": "MECC self-test suite only",
    }
    report = write_report("test", data)
    emit(data, as_json, f"MECC self-tests: {data['status']} (exit {result.get('exit_code')})\n"
                         + "\n".join(data["stdout_tail"]) + f"\nReport: {report}")
    return EXIT_OK if result["status"] == "COMPLETED" else EXIT_FAILED


def cmd_security(args, as_json, config):
    data = security_scan.run(MECC_ROOT, config)
    report = write_report("security", data)
    lines = [f"MECC security evidence: overall {data.get('overall', data['status'])}"]
    for check in data.get("evidence", []):
        lines.append(f"- {check['check']}: {check['verdict']}" + (f" ({check['detail']})" if check.get("detail") else ""))
    lines.append(
        f"- secret_scan: {data['secret_scan']['status']} "
        f"({data['secret_scan']['files_scanned']} files, {len(data['secret_scan']['findings'])} findings)"
    )
    lines.append(f"Report: {report}")
    emit(data, as_json, "\n".join(lines))
    overall = data.get("overall", "FAIL")
    if overall == "PASS" or overall == "WARNING":
        return EXIT_OK
    if overall == "BLOCKED":
        return EXIT_BLOCKED
    return EXIT_FAILED


def cmd_sbom(args, as_json, config):
    if args:
        # Manifest-derived inventory for a project (Phase 2): declared
        # specifiers are not resolved versions; output says so.
        try:
            target = analyze_mod.analyze(args[0], config)
        except analyze_mod.AnalysisError as exc:
            emit({"status": "INVALID", "error": str(exc)}, as_json, f"error: {exc}")
            return EXIT_INVALID
        inventory = sbom_mod.manifest_inventory(target["path"])
        out = MECC_ROOT / "artifacts" / f"sbom-{Path(target['path']).name}-manifest.cyclonedx.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(inventory, indent=2, sort_keys=True), encoding="utf-8")
        emit(inventory, as_json,
             f"Manifest inventory written: {out} ({len(inventory['components'])} declared components)\n"
             f"Completeness: {inventory['completeness']} — declared specs are not resolved versions; "
             "transitives not included.")
        return EXIT_OK
    pip_bin = MECC_ROOT / "venv" / "bin" / "pip"
    if not pip_bin.exists():
        emit({"status": "MISSING_TOOL", "error": "MECC venv pip not found"}, as_json,
             "error: MECC venv not initialized")
        return EXIT_MISSING
    proc = subprocess.run([str(pip_bin), "freeze"], capture_output=True, text=True, timeout=120)
    components = []
    for line in proc.stdout.splitlines():
        if "==" in line:
            name, version = line.split("==", 1)
            components.append({"type": "library", "name": name.strip(), "version": version.strip(),
                               "purl": f"pkg:pypi/{name.strip().lower()}@{version.strip()}"})
    sbom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5",
        "metadata": {"component": {"type": "application", "name": "JAVA1KIND-MECC",
                                   "version": config.get("version", "0.1.0")}},
        "components": components,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "MECC Python virtual environment only",
    }
    out = MECC_ROOT / "artifacts" / "sbom.cyclonedx.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sbom, indent=2, sort_keys=True), encoding="utf-8")
    emit(sbom, as_json, f"SBOM written: {out} ({len(components)} components)")
    return EXIT_OK


def cmd_resources(args, as_json, config):
    recovered = executor.recover_interrupted(MECC_ROOT)
    data = executor.inspection(config)
    data["recovered_interrupted_operations"] = recovered
    data["status"] = "VERIFIED"
    human = (
        f"Resources: {data['memory']['available_mb']} MB available / {data['memory']['total_mb']} MB total "
        f"(floor {data['memory_floor_mb']} MB, heavy ops {'allowed' if data['heavy_ops_allowed'] else 'BLOCKED'})\n"
        f"CPUs: {data['cpu']['cpus']}  Load: {data['cpu']['loadavg']}  Disk free: {data['disk']['free_gb']} GB\n"
        f"Concurrency limit: {data['concurrency_limit']}\n"
        f"Interrupted operations recovered this scan: {len(recovered)}"
    )
    emit(data, as_json, human)
    return EXIT_OK


def cmd_capabilities(args, as_json, config):
    path, data = capabilities.write_registry(MECC_ROOT)
    lines = [f"Capability registry: {path} ({len(data['capabilities'])} capabilities)"]
    for cap in data["capabilities"]:
        lines.append(
            f"- {cap['id']}: installed={cap['installation_status']} "
            f"authorized={cap['authorization_status']} verified={cap['verification_status']}"
        )
    emit(data, as_json, "\n".join(lines))
    return EXIT_OK


def _project_command(module_fn, label):
    def handler(args, as_json, config):
        if not args:
            print(f"error: {label} requires a project path", file=sys.stderr)
            return EXIT_INVALID
        try:
            data = module_fn(args[0], config)
        except analyze_mod.AnalysisError as exc:
            emit({"status": "INVALID", "error": str(exc)}, as_json, f"error: {exc}")
            return EXIT_INVALID
        report = write_report(f"{label}-{Path(data['path']).name}", data)
        human_lines = [f"{label} — {data['project']}: {data.get('status')}"]
        for crit in data.get("criteria", []):
            human_lines.append(f"- {crit['criterion']}: {crit['status']}")
        if data.get("candidate_test_commands") is not None:
            human_lines = [f"plan — {data['project']}: {data['status']}"]
            for cand in data["candidate_test_commands"]:
                human_lines.append(
                    f"- {cand['command']}: resources={cand['resource_class']} "
                    f"authorization={cand['authorization']}"
                )
            if not data["candidate_test_commands"]:
                human_lines.append("- no candidate test commands detected")
        human_lines.append(f"Report: {report}")
        emit(data, as_json, "\n".join(human_lines))
        return EXIT_OK
    return handler


def _parse_opts(args):
    opts, rest = {}, []
    i = 0
    while i < len(args):
        if args[i].startswith("--") and i + 1 < len(args) and not args[i + 1].startswith("--"):
            opts[args[i][2:]] = args[i + 1]
            i += 2
        else:
            rest.append(args[i])
            i += 1
    return rest, opts


def cmd_exec_plan(args, as_json, config):
    rest, opts = _parse_opts(args)
    if not rest:
        print("error: exec-plan requires a project path", file=sys.stderr)
        return EXIT_INVALID
    try:
        data = analyze_mod.analyze(rest[0], config)
        plan = approvals.build_plan(data["path"], opts.get("operation", "test"), config)
    except (analyze_mod.AnalysisError, ValueError) as exc:
        emit({"status": "INVALID", "error": str(exc)}, as_json, f"error: {exc}")
        return EXIT_INVALID
    report = write_report(f"exec-plan-{Path(plan['project']).name}", plan)
    emit(plan, as_json,
         f"Execution plan for {plan['project']} [{plan['operation']} via {plan['adapter']}]\n"
         f"Command (in sandbox): {plan['executable']} {' '.join(plan['args'])}\n"
         f"Activation: {plan['execution_activation']}  Plan digest: {plan['plan_digest'][:16]}…\n"
         f"Report: {report}")
    return EXIT_OK


def cmd_approve(args, as_json, config):
    rest, opts = _parse_opts(args)
    if not rest:
        print("error: approve requires a project path", file=sys.stderr)
        return EXIT_INVALID
    try:
        data = analyze_mod.analyze(rest[0], config)
        plan = approvals.build_plan(data["path"], opts.get("operation", "test"), config)
    except (analyze_mod.AnalysisError, ValueError) as exc:
        emit({"status": "INVALID", "error": str(exc)}, as_json, f"error: {exc}")
        return EXIT_INVALID
    record = approvals.create_approval(
        MECC_ROOT, plan, ttl_minutes=int(opts.get("ttl", "60")),
        single_use=opts.get("single-use", "true") != "false",
        issued_by="owner-cli")
    emit(record, as_json,
         f"Approval issued: {record['approval_id']} for {record['project']} "
         f"[{record['operation']}], expires {record['expires_at']}, single-use={record['single_use']}\n"
         "Note: issuing an approval for a discovered project is an owner action; "
         "Phase 3 acceptance exercises this on synthetic fixtures only.")
    return EXIT_OK


def cmd_execute(args, as_json, config):
    rest, opts = _parse_opts(args)
    approval_id = opts.get("approval") or (rest[0] if rest else None)
    if not approval_id:
        print("error: execute requires --approval <id>", file=sys.stderr)
        return EXIT_INVALID
    data = execute.execute_approved(MECC_ROOT, config, approval_id)
    report = write_report(f"execute-{approval_id}", data)
    if data["status"] == "BLOCKED":
        emit(data, as_json, "BLOCKED: " + "; ".join(data.get("reasons", [data.get("reason", "")])) + f"\nReport: {report}")
        return EXIT_BLOCKED
    emit(data, as_json,
         f"Execution {data['status']} (exit {data.get('exit_code')}), peak RSS {data.get('peak_rss_mb')} MB\n"
         f"Evidence: {data.get('evidence_bundle')} (sha256 {str(data.get('evidence_sha256'))[:16]}…)\nReport: {report}")
    return EXIT_OK if data["status"] == "COMPLETED" else EXIT_FAILED


def cmd_snapshot(args, as_json, config):
    rest, opts = _parse_opts(args)
    if not rest:
        print("error: snapshot requires a project path", file=sys.stderr)
        return EXIT_INVALID
    try:
        data = analyze_mod.analyze(rest[0], config)
        state = snapshots.create_snapshot(MECC_ROOT, data["path"])
    except (analyze_mod.AnalysisError, snapshots.SnapshotError) as exc:
        emit({"status": "FAILED", "error": str(exc)}, as_json, f"error: {exc}")
        return EXIT_FAILED
    report = write_report(f"snapshot-{Path(data['path']).name}", state)
    emit(state, as_json,
         f"Snapshot {'VERIFIED' if state['ok'] else 'FAILED'}: {state['snapshot_dir']}\n"
         f"Snapshot digest: {state['snapshot_digest'][:16]}…  Source digest: {state['source_digest'][:16]}…  "
         f"Files: {state['files']}{' (reused existing)' if state.get('reused') else ''}\nReport: {report}")
    return EXIT_OK if state["ok"] else EXIT_FAILED


def cmd_qualify_request(args, as_json, config):
    rest, opts = _parse_opts(args)
    if not rest:
        print("error: qualify-request requires a snapshot directory", file=sys.stderr)
        return EXIT_INVALID
    try:
        data = qualify.build_request(MECC_ROOT, rest[0], config,
                                     operation=opts.get("operation", "test"))
    except ValueError as exc:
        emit({"status": "INVALID", "error": str(exc)}, as_json, f"error: {exc}")
        return EXIT_INVALID
    report = write_report(f"approval-request-{data['project_name']}", data)
    emit(data, as_json,
         f"Authorization request PREPARED (status: PENDING — nothing is authorized):\n"
         f"Project: {data['project']} [{data['operation']}]\n"
         f"Command: {' '.join(data['exact_command_in_sandbox'])}\n"
         f"Snapshot digest: {data['snapshot_digest'][:16]}…  Plan digest: {data['plan_digest'][:16]}…\n"
         f"Request: {report}")
    return EXIT_OK


def cmd_gate(args, as_json, config):
    latest = MECC_ROOT / "reports" / "security-latest.json"
    if not latest.is_file():
        emit({"status": "NOT_TESTED", "error": "no security report yet — run `java1kind security` first"},
             as_json, "error: no security report yet — run `java1kind security` first")
        return EXIT_FAILED
    security_report = json.loads(latest.read_text(encoding="utf-8"))
    policy = gates.load_policy(MECC_ROOT)
    data = gates.evaluate(policy, security_report)
    report = write_report("gate", data)
    emit(data, as_json, f"Security gate: {data['overall']} (policy v{data['policy_version']})\nReport: {report}")
    return EXIT_OK if data["overall"] in ("PASS", "WARNING") else EXIT_FAILED


def cmd_audit(args, as_json, config):
    data = executor.verify_journal(MECC_ROOT)
    data["status"] = "VERIFIED" if data["intact"] else "FAILED"
    emit(data, as_json,
         f"Operation journal: {'INTACT' if data['intact'] else 'TAMPERED/BROKEN'} — "
         f"{data['entries']} entries, {data['chained']} hash-chained"
         + (f", first bad index {data['first_bad_index']}" if data["first_bad_index"] is not None else ""))
    return EXIT_OK if data["intact"] else EXIT_FAILED


def cmd_synergy(args, as_json, config):
    registry_path = MECC_ROOT / "projects" / "registry.json"
    if registry_path.is_file():
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    else:
        registry = discovery.discover(config)
    data = synergy.analyze_registry(registry)
    report = write_report("synergy", data)
    lines = [
        f"Platform synergy: {data['node_count']} projects, "
        f"edges: {data['edge_counts']}",
    ]
    for rec in data["recommendations"]:
        lines.append(f"- {rec}")
    lines.append(f"Report: {report}")
    emit(data, as_json, "\n".join(lines))
    return EXIT_OK


def cmd_verify(args, as_json, config):
    if not args:
        print("error: verify requires a file path", file=sys.stderr)
        return EXIT_INVALID
    target = Path(args[0])
    if not target.is_file():
        emit({"status": "INVALID", "error": f"file not found: {args[0]}"}, as_json,
             f"error: file not found: {args[0]}")
        return EXIT_INVALID
    digest = hashlib.sha256()
    with open(target, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    data = {"status": "VERIFIED", "file": str(target), "sha256": digest.hexdigest(),
            "size_bytes": target.stat().st_size}
    emit(data, as_json, f"SHA-256 {data['sha256']}  {target} ({data['size_bytes']} bytes)")
    return EXIT_OK


def cmd_report(args, as_json, config):
    sections = {}
    for name in ("doctor", "projects", "security", "test"):
        path = MECC_ROOT / "reports" / f"{name}-latest.json"
        if path.is_file():
            try:
                sections[name] = json.loads(path.read_text(encoding="utf-8")).get("status", "UNKNOWN")
            except ValueError:
                sections[name] = "UNREADABLE"
        else:
            sections[name] = "NOT TESTED"
    data = {
        "status": "VERIFIED",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sections": sections,
        "resources": resources.snapshot(config.get("workspace_root", ".")),
        "concurrency_limit": config.get("concurrency", 1),
        "note": "Statuses are copied from the underlying reports; nothing is upgraded here.",
    }
    report = write_report("engineering", data)
    md_path = MECC_ROOT / "reports" / "engineering-latest.md"
    md_lines = ["# JAVA1KIND MECC — Engineering Report", "",
                f"Generated: {data['generated']}", ""]
    for name, status in sections.items():
        md_lines.append(f"- {name}: **{status}**")
    md_lines += ["", f"Concurrency limit: {data['concurrency_limit']}",
                 f"Memory available: {data['resources']['memory']['available_mb']} MB", ""]
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    emit(data, as_json, "\n".join(md_lines) + f"\nJSON: {report}\nMarkdown: {md_path}")
    return EXIT_OK


def cmd_blocked(command):
    data = {
        "status": "BLOCKED",
        "command": command,
        "reason": "Phase 1 authorization excludes executing discovered project "
                  "build/package operations. Separate authorization is required.",
    }
    print("BLOCKED: " + data["reason"])
    return EXIT_BLOCKED, data


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    config = load_config()
    if not argv or argv[0] in ("help", "--help", "-h"):
        print(HELP)
        return EXIT_OK
    command, args = argv[0], argv[1:]
    started = time.time()
    handlers = {
        "doctor": cmd_doctor, "projects": cmd_projects, "analyze": cmd_analyze,
        "test": cmd_test, "security": cmd_security, "sbom": cmd_sbom,
        "verify": cmd_verify, "report": cmd_report,
        "resources": cmd_resources, "capabilities": cmd_capabilities,
        "plan": _project_command(lambda p, c: testplan.plan(p, c, MECC_ROOT), "plan"),
        "readiness": _project_command(readiness.enterprise, "readiness"),
        "commercial": _project_command(readiness.commercial, "commercial"),
        "synergy": cmd_synergy,
        "exec-plan": cmd_exec_plan, "approve": cmd_approve, "execute": cmd_execute,
        "gate": cmd_gate, "audit": cmd_audit,
        "snapshot": cmd_snapshot, "qualify-request": cmd_qualify_request,
        "release-check": _project_command(readiness.release_qualification, "release-check"),
    }
    if command in ("build", "package"):
        code, data = cmd_blocked(command)
        log_event(MECC_ROOT, command, args, data["status"], (time.time() - started) * 1000)
        if as_json:
            print(json.dumps(data, indent=2, sort_keys=True))
        return code
    handler = handlers.get(command)
    if handler is None:
        print(f"error: unknown command '{command}'\n\n{HELP}", file=sys.stderr)
        log_event(MECC_ROOT, command, args, "INVALID", (time.time() - started) * 1000)
        return EXIT_INVALID
    code = handler(args, as_json, config)
    status = {EXIT_OK: "OK", EXIT_FAILED: "FAILED", EXIT_INVALID: "INVALID",
              EXIT_BLOCKED: "BLOCKED", EXIT_MISSING: "MISSING_TOOL"}.get(code, "UNKNOWN")
    log_event(MECC_ROOT, command, args, status, (time.time() - started) * 1000)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
