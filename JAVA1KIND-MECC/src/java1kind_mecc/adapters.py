# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Build/test adapters (Phase 3) — detection, validation, planning.

Adapters never execute anything. They describe, per ecosystem:
build/test command candidates, prerequisites, expected outputs,
resource estimates, security classification, reproducibility metadata,
and whether execution could be activated in the MECC sandbox
(toolchains already installed + sandbox-verifiable only).
"""
import shutil
from pathlib import Path

from .intelligence import project_facets

VENV_PY = "/mecc/venv/bin/python"  # path INSIDE the sandbox rootfs


def _adapter(eid, eco, build_cmd, test_cmd, prereqs, outputs, resource_class,
             security_class, activation, notes=""):
    return {
        "id": eid, "ecosystem": eco,
        "build_command": build_cmd, "test_command": test_cmd,
        "prerequisites": prereqs, "expected_outputs": outputs,
        "resource_estimate": resource_class,
        "security_classification": security_class,
        "execution_activation": activation,
        "notes": notes,
    }


def detect(project_dir, exclude):
    facets = project_facets(project_dir, exclude)
    types = set()
    root = Path(project_dir)
    if (root / "pyproject.toml").is_file() or (root / "requirements.txt").is_file() or (root / "setup.py").is_file():
        types.add("python")
    if (root / "package.json").is_file():
        types.add("node")
    if (root / "pom.xml").is_file():
        types.add("java-maven")
    if (root / "build.gradle").is_file() or (root / "build.gradle.kts").is_file():
        types.add("java-gradle")
    if (root / "Cargo.toml").is_file():
        types.add("rust")
    if (root / "go.mod").is_file():
        types.add("go")

    adapters = []
    lockfiles = {lf["file"] for lf in facets["lockfiles"]}
    if "python" in types:
        pytest_available = shutil.which("pytest") is not None or True  # MECC venv provides it in-sandbox
        adapters.append(_adapter(
            "python.pytest", "python",
            None,  # no generic build step for interpreted projects
            [VENV_PY, "-m", "pytest", "-p", "no:cacheprovider", "/project"],
            ["MECC venv python", "project importable from /project"],
            ["test report (stdout)", "artifacts written under /work only"],
            "medium",
            "executes project test code inside the sandbox",
            "ACTIVE_SANDBOX",
            "pytest runs from the MECC venv bound read-only at /mecc; "
            "dependency installation is NOT performed (no pip installs, "
            "no lifecycle hooks).",
        ))
    if "node" in types:
        adapters.append(_adapter(
            "node.npm_test", "node",
            None,
            ["/usr/bin/npm", "test", "--prefix", "/project"],
            ["/usr/bin/node", "project node_modules already present (installs are not run)"],
            ["test report (stdout)"],
            "medium",
            "executes package.json scripts — project-defined code — inside the sandbox",
            "ACTIVE_SANDBOX" if (root / "node_modules").is_dir() else "PLANNING_ONLY",
            "npm lifecycle scripts are project code; they run only inside "
            "the sandbox under an approval. Without node_modules the plan "
            "cannot execute (MECC does not run npm install).",
        ))
        adapters.append(_adapter(
            "typescript.tsc", "typescript",
            ["/project/node_modules/.bin/tsc", "--noEmit"],
            None,
            ["project-local typescript in node_modules"],
            ["type-check diagnostics (stdout)"],
            "medium",
            "executes project-local tooling inside the sandbox",
            "ACTIVE_SANDBOX" if (root / "node_modules" / ".bin" / "tsc").exists() else "NOT_AVAILABLE",
            "No global TypeScript is installed; only a project-local tsc "
            "could ever be used, inside the sandbox, under approval.",
        ))
    if "java-maven" in types:
        adapters.append(_adapter(
            "java.maven", "java-maven",
            ["mvn", "-q", "package"], ["mvn", "test"],
            ["JDK + Maven (NOT installed)"],
            ["target/ artifacts"], "high",
            "executes Maven plugins — project-defined code",
            "NOT_AVAILABLE",
            "Toolchain absent by authorization (Tier C not granted). Detection/planning only.",
        ))
    if "java-gradle" in types:
        adapters.append(_adapter(
            "java.gradle", "java-gradle",
            ["gradle", "build"], ["gradle", "test"],
            ["JDK + Gradle (NOT installed)"],
            ["build/ artifacts"], "high",
            "executes Gradle build scripts — project-defined code",
            "NOT_AVAILABLE",
            "Toolchain absent by authorization (Tier C not granted). Detection/planning only.",
        ))
    if "rust" in types:
        adapters.append(_adapter(
            "rust.cargo", "rust",
            ["cargo", "build"], ["cargo", "test"],
            ["Rust toolchain (NOT installed)"],
            ["target/ artifacts"], "high",
            "executes build scripts (build.rs) — project-defined code",
            "NOT_AVAILABLE",
            "Toolchain absent; installation not authorized. Detection/planning only.",
        ))
    if "go" in types:
        adapters.append(_adapter(
            "go.toolchain", "go",
            ["go", "build", "./..."], ["go", "test", "./..."],
            ["Go toolchain (NOT installed)"],
            ["binaries"], "medium",
            "executes project code",
            "NOT_AVAILABLE",
            "Toolchain absent; installation not authorized. Detection/planning only.",
        ))
    reproducibility = {
        "lockfiles_present": sorted(lockfiles),
        "reproducible_install": bool(lockfiles),
        "note": "Without a lockfile, dependency resolution is not reproducible; "
                "MECC records this rather than fixing it.",
    }
    return {
        "project": str(root),
        "types": sorted(types),
        "adapters": adapters,
        "reproducibility": reproducibility,
        "facets": facets,
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
