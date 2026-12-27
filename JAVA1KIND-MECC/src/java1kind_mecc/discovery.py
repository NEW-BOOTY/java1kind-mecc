# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Read-only project discovery. NEVER writes into a discovered project.

Detection is manifest-based (Phase 3 of the master directive):
package.json -> node, pom.xml -> java-maven, build.gradle* -> java-gradle,
Cargo.toml -> rust, go.mod -> go, pyproject.toml / requirements.txt /
setup.py -> python. A directory may be several types at once.
"""
import os
import time
from pathlib import Path

MANIFEST_TYPES = {
    "package.json": "node",
    "pom.xml": "java-maven",
    "build.gradle": "java-gradle",
    "build.gradle.kts": "java-gradle",
    "Cargo.toml": "rust",
    "go.mod": "go",
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "setup.py": "python",
}
TEST_HINTS = ("test", "tests", "spec", "__tests__")


def _walk_limited(root, exclude, max_files):
    count, total_size, truncated = 0, 0, False
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            if entry.name in exclude:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    count += 1
                    total_size += entry.stat(follow_symlinks=False).st_size
                    if count >= max_files:
                        return count, total_size, True
            except OSError:
                continue
    return count, total_size, truncated


def _manifests_within(project_dir, exclude, max_depth=2):
    found = []
    base = Path(project_dir)
    stack = [(base, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            if entry.name in exclude:
                continue
            if entry.is_file(follow_symlinks=False) and entry.name in MANIFEST_TYPES:
                found.append(str(Path(entry.path).relative_to(base)))
            elif entry.is_dir(follow_symlinks=False) and depth < max_depth:
                stack.append((Path(entry.path), depth + 1))
    return sorted(found)


def _has_tests(project_dir, exclude):
    base = Path(project_dir)
    stack = [(base, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            name = entry.name.lower()
            if name in exclude:
                continue
            if any(h in name for h in TEST_HINTS) and (
                entry.is_dir(follow_symlinks=False) or name.startswith("test_") or ".test." in name or ".spec." in name
            ):
                return True
            if entry.is_dir(follow_symlinks=False) and depth < 2:
                stack.append((Path(entry.path), depth + 1))
    return False


def discover(config):
    workspace = Path(config["workspace_root"])
    exclude = set(config.get("scan_exclude_dirs", []))
    max_files = int(config.get("max_files_per_project_scan", 20000))
    projects = []
    if not workspace.is_dir():
        return {"status": "FAILED", "error": f"workspace_root not found: {workspace}", "projects": []}
    for child in sorted(workspace.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name in exclude or child.name.startswith("."):
            continue
        manifests = _manifests_within(child, exclude)
        types = sorted({MANIFEST_TYPES[Path(m).name] for m in manifests})
        count, size, truncated = _walk_limited(child, exclude, max_files)
        projects.append({
            "name": child.name,
            "path": str(child),
            "types": types,
            "manifests": manifests,
            "has_tests": _has_tests(child, exclude),
            "is_git_repo": (child / ".git").exists(),
            "file_count": count,
            "file_count_truncated": truncated,
            "size_bytes": size,
            "modified": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(child.stat().st_mtime)),
        })
    return {
        "status": "VERIFIED",
        "workspace_root": str(workspace),
        "project_count": len(projects),
        "projects": projects,
        "note": "Read-only scan. Discovered projects were not modified, built, or executed.",
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
