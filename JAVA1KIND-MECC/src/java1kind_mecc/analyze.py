# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Single-project architecture analysis (read-only)."""
import json
import os
from collections import Counter
from pathlib import Path

from .discovery import MANIFEST_TYPES, _has_tests, _manifests_within
from .intelligence import project_facets

EXT_LANG = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".ts": "typescript",
    ".tsx": "typescript", ".jsx": "javascript", ".java": "java", ".go": "go",
    ".rs": "rust", ".sh": "shell", ".html": "html", ".css": "css", ".md": "markdown",
    ".json": "json", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".sql": "sql",
}


class AnalysisError(Exception):
    pass


def analyze(path_str, config):
    workspace = Path(config["workspace_root"]).resolve()
    target = Path(path_str)
    if not target.is_absolute():
        target = workspace / target
    target = target.resolve()
    if not target.exists():
        raise AnalysisError(f"path does not exist: {path_str}")
    if workspace not in target.parents and target != workspace:
        raise AnalysisError(f"path is outside the authorized workspace root: {target}")
    if target.is_file():
        raise AnalysisError(f"path is a file, not a project directory: {target}")
    exclude = set(config.get("scan_exclude_dirs", []))
    manifests = _manifests_within(target, exclude, max_depth=3)
    types = sorted({MANIFEST_TYPES[Path(m).name] for m in manifests})
    langs = Counter()
    files = 0
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if d not in exclude]
        for name in filenames:
            files += 1
            lang = EXT_LANG.get(Path(name).suffix.lower())
            if lang:
                langs[lang] += 1
    package_info = None
    pkg = target / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            package_info = {
                "name": data.get("name"),
                "version": data.get("version"),
                "script_names": sorted((data.get("scripts") or {}).keys()),
                "dependency_count": len(data.get("dependencies") or {}) + len(data.get("devDependencies") or {}),
            }
        except (ValueError, OSError):
            package_info = {"parse_error": "package.json unreadable or invalid JSON"}
    return {
        "status": "VERIFIED",
        "name": target.name,
        "path": str(target),
        "types": types,
        "manifests": manifests,
        "file_count": files,
        "languages_by_file_count": dict(langs.most_common(12)),
        "has_tests": _has_tests(target, exclude),
        "is_git_repo": (target / ".git").exists(),
        "package_json": package_info,
        "intelligence": project_facets(target, exclude),
        "note": "Read-only. No build script was executed and nothing was modified. "
                "Detection does not imply execution permission.",
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
