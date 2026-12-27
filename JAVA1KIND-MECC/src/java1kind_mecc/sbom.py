# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""SBOM generation (Phase 2).

Two modes, kept strictly separate:
- MECC venv SBOM: built from `pip freeze` — versions are RESOLVED and real.
- Manifest-derived inventory for a project: built from declared
  manifests only. Declared specifiers (e.g. "^1.2.0", ">=2") are NOT
  resolved versions, transitive dependencies are unknown, and the
  output is always marked INCOMPLETE_RESOLUTION. Versions are never
  fabricated.
"""
import json
import re
import time
from pathlib import Path

from .intelligence import _read_small

SPEC_SPLIT = re.compile(r"(==|>=|<=|~=|!=|>|<|\^|~|\[)")


def _split_spec(raw):
    raw = raw.strip().strip(",\"' ")
    if not raw:
        return None, ""
    match = SPEC_SPLIT.search(raw)
    if match:
        return raw[:match.start()].strip().lower(), raw[match.start():].strip()
    return raw.lower(), ""


def manifest_inventory(project_dir):
    root = Path(project_dir)
    components = []
    sources = []
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(_read_small(pkg) or "{}")
            for section in ("dependencies", "devDependencies"):
                for name, spec in (data.get(section) or {}).items():
                    components.append({
                        "type": "library", "name": name, "ecosystem": "node",
                        "declared_spec": str(spec), "version": None,
                        "resolution_status": "declared_not_resolved",
                        "source": f"package.json:{section}",
                    })
            sources.append("package.json")
        except ValueError:
            sources.append("package.json (unparseable)")
    req = root / "requirements.txt"
    if req.is_file():
        for line in _read_small(req).splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "-")):
                continue
            name, spec = _split_spec(line.split(";")[0])
            if name:
                components.append({
                    "type": "library", "name": name, "ecosystem": "python",
                    "declared_spec": spec, "version": name and (line.split("==")[1].strip() if "==" in line else None),
                    "resolution_status": "pinned_exact" if "==" in line else "declared_not_resolved",
                    "source": "requirements.txt",
                })
        sources.append("requirements.txt")
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = _read_small(pyproject)
        in_deps = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("dependencies") and "=" in stripped:
                in_deps = True
                continue
            if in_deps:
                if stripped.startswith("]"):
                    break
                if stripped.startswith('"'):
                    name, spec = _split_spec(stripped.strip('", '))
                    if name:
                        components.append({
                            "type": "library", "name": name, "ecosystem": "python",
                            "declared_spec": spec, "version": None,
                            "resolution_status": "declared_not_resolved",
                            "source": "pyproject.toml",
                        })
        sources.append("pyproject.toml")
    unresolved = sum(1 for c in components if c["resolution_status"] != "pinned_exact")
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.5",
        "metadata": {"component": {"type": "application", "name": root.name}},
        "components": components,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sources": sources,
        "completeness": "INCOMPLETE_RESOLUTION",
        "warnings": [
            "Manifest-derived inventory: declared specifiers are not resolved versions.",
            "Root manifests only: subproject manifests (e.g. web/package.json in a subdirectory) are not aggregated.",
            "Transitive dependencies are NOT included and were NOT invented.",
            f"{unresolved} of {len(components)} components are unresolved declarations.",
            "A fully resolved SBOM requires an authorized environment build/lockfile audit.",
        ],
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
