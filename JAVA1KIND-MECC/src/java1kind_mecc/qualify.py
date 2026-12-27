# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Qualification authorization requests (Phase 4).

build_request() prepares a COMPLETE, PENDING authorization request
for a snapshot-bound execution plan. It deliberately does NOT create
an approval record and does NOT touch the capability registry:
execution.discovered_projects stays BLOCKED until the owner grants a
separate approval outside this preparation step.
"""
from pathlib import Path

from . import approvals

RISKS = [
    "The project's test code executes for the first time inside MECC. "
    "It runs in the assessed sandbox (no network, read-only source, one "
    "writable work directory), but the sandbox is operated by a root "
    "supervisor on a shared VM — it is not a separate machine.",
    "Tests may behave differently without network access (the engine's "
    "ingestion path targets an external API in production use); "
    "failures caused by the sandbox are evidence about the environment, "
    "not necessarily about the project.",
    "Memory is monitored, not kernel-capped (cgroup delegation is "
    "unavailable in this VM); a runaway allocation is bounded by the "
    "256 MB host floor checks, RSS evidence, and the execution timeout.",
    "The snapshot freezes the source at request time. Approving later "
    "executes the snapshot, not any newer state of the original.",
]

ROLLBACK = [
    "Execution writes only to its designated work directory "
    "(MECC/build/sandbox-work/<approval-id>) and never to the source: "
    "rollback is deleting that work directory.",
    "The snapshot (MECC/build/snapshots/<digest>) can be deleted; the "
    "original project is byte-identical before and after (verified by "
    "source digest).",
    "No configuration, service, or deployment state is changed by the "
    "execution, so there is nothing else to roll back.",
]


def build_request(mecc_root, snapshot_dir, config, operation="test", timeout_s=600):
    plan = approvals.build_plan_from_snapshot(mecc_root, snapshot_dir, operation,
                                              config, timeout_s=timeout_s)
    snap = plan["snapshot"]
    adapter_cmd = [plan["executable"], *plan["args"]]
    request = {
        "kind": "execution_authorization_request",
        "status": "PENDING",
        "approval_token": None,
        "statement": "This request is PREPARED ONLY. No approval record "
                     "has been created and nothing is authorized by this "
                     "document. Granting requires the owner's explicit, "
                     "separate decision.",
        "project": snap["original_project"],
        "project_name": Path(snap["original_project"]).name,
        "operation": operation,
        "source_digest": snap["source_digest_at_snapshot"],
        "snapshot_digest": snap["snapshot_digest"],
        "snapshot_location": snap["snapshot_dir"],
        "executed_tree": plan["project"],
        "exact_command_in_sandbox": adapter_cmd,
        "working_directory": plan["cwd"],
        "runtime_environment": plan["env"],
        "network_policy": plan["network_policy"],
        "filesystem_policy": plan["fs_policy"],
        "resource_limits": plan["resource_limits"],
        "execution_timeout_s": plan["resource_limits"]["timeout_s"],
        "expected_outputs": [
            "pytest results on stdout (captured into the evidence bundle)",
            "files written by tests, if any, confined to the work directory",
            "an execution evidence bundle under MECC/artifacts/evidence/",
        ],
        "security_risks": RISKS,
        "rollback_procedure": ROLLBACK,
        "plan_digest": plan["plan_digest"],
        "full_plan": plan,
    }
    return request
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
