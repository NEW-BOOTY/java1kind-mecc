# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Multi-language project intelligence (Phase 2) — read-only detection.

Every facet is evidence-based: a file that exists, or a key present in a
parsed manifest. Detection never implies execution permission, and an
absent facet is reported as absent, never guessed.
"""
import json
import os
from pathlib import Path

LOCKFILES = {
    "package-lock.json": "npm", "yarn.lock": "yarn", "pnpm-lock.yaml": "pnpm",
    "bun.lockb": "bun", "poetry.lock": "poetry", "Pipfile.lock": "pipenv",
    "uv.lock": "uv", "Cargo.lock": "cargo", "go.sum": "go modules",
    "gradle.lockfile": "gradle",
}
CI_FILES = {
    ".gitlab-ci.yml": "gitlab-ci", "Jenkinsfile": "jenkins",
    "azure-pipelines.yml": "azure-pipelines", ".travis.yml": "travis",
    "bitbucket-pipelines.yml": "bitbucket",
}
CONTAINER_FILES = {
    "Dockerfile": "dockerfile", "docker-compose.yml": "docker-compose",
    "docker-compose.yaml": "docker-compose", "Containerfile": "containerfile",
    ".dockerignore": "docker",
}
DEPLOY_FILES = {
    "wrangler.toml": "cloudflare", "Procfile": "procfile", "vercel.json": "vercel",
    "netlify.toml": "netlify", "fly.toml": "fly.io", "render.yaml": "render",
    "serverless.yml": "serverless", "app.yaml": "app-engine",
}
LICENSE_NAMES = {"LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING"}
TEST_FRAMEWORK_HINTS = {
    "python": {"pytest": "pytest", "unittest": "unittest", "nose": "nose", "tox": "tox"},
    "node": {"jest": "jest", "vitest": "vitest", "mocha": "mocha",
             "@playwright/test": "playwright", "cypress": "cypress"},
}
PY_DEP_FILES = ("requirements.txt", "pyproject.toml", "setup.py", "Pipfile")


def _exists(root, rel):
    return (Path(root) / rel).is_file()


def _read_small(path, limit=200_000):
    try:
        return Path(path).read_text(encoding="utf-8", errors="ignore")[:limit]
    except OSError:
        return ""


def declared_dependencies(project_dir):
    """Declared (not resolved) dependency names per ecosystem, from
    manifests only. Returns {ecosystem: sorted [names]}."""
    root = Path(project_dir)
    deps = {}
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(_read_small(pkg) or "{}")
            names = set((data.get("dependencies") or {}).keys())
            names |= set((data.get("devDependencies") or {}).keys())
            if names:
                deps["node"] = sorted(names)
        except ValueError:
            pass
    req = root / "requirements.txt"
    if req.is_file():
        names = set()
        for line in _read_small(req).splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "-")):
                continue
            name = line.split("=")[0].split("<")[0].split(">")[0].split("[")[0].strip()
            if name:
                names.add(name.lower())
        if names:
            deps["python"] = sorted(names)
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = _read_small(pyproject)
        names = set()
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
                    name = stripped.strip('", ').split("=")[0].split("<")[0].split(">")[0].split("[")[0].strip()
                    if name:
                        names.add(name.lower())
        if names:
            deps.setdefault("python", sorted(set(deps.get("python", [])) | names))
    return deps


def test_frameworks(project_dir, deps=None):
    root = Path(project_dir)
    deps = deps if deps is not None else declared_dependencies(project_dir)
    found = []
    for eco, mapping in TEST_FRAMEWORK_HINTS.items():
        for key, label in mapping.items():
            if key in deps.get(eco, []):
                found.append(label)
    if _exists(root, "pytest.ini") or _exists(root, "conftest.py"):
        if "pytest" not in found:
            found.append("pytest")
    return sorted(set(found))


def project_facets(project_dir, exclude):
    """Cheap existence/content facets for one project directory."""
    root = Path(project_dir)
    names = set()
    subdirs = set()
    try:
        for entry in os.scandir(root):
            if entry.name in exclude:
                continue
            names.add(entry.name)
            if entry.is_dir(follow_symlinks=False):
                subdirs.add(entry.name)
    except OSError:
        names, subdirs = set(), set()

    lockfiles = [{"file": f, "manager": LOCKFILES[f]} for f in sorted(names & set(LOCKFILES))]
    containers = sorted({CONTAINER_FILES[f] for f in names & set(CONTAINER_FILES)})
    deploy = sorted({DEPLOY_FILES[f] for f in names & set(DEPLOY_FILES)})
    ci = sorted({CI_FILES[f] for f in names & set(CI_FILES)})
    if ".github" in subdirs:
        workflows = root / ".github" / "workflows"
        if workflows.is_dir() and any(workflows.iterdir()):
            ci.append("github-actions")
    license_files = sorted(names & LICENSE_NAMES)
    security_files = sorted(
        f for f in ("SECURITY.md", ".pre-commit-config.yaml", "dependabot.yml")
        if f in names
    ) + ([".github/dependabot.yml"] if _exists(root, ".github/dependabot.yml") else [])
    docs = [f for f in ("README.md", "README", "README.rst") if f in names]
    if "docs" in subdirs:
        docs.append("docs/")
    deps = declared_dependencies(root)
    return {
        "lockfiles": lockfiles,
        "ci_cd": sorted(set(ci)),
        "container_configs": containers,
        "deployment_manifests": deploy,
        "license_files": license_files,
        "security_configs": security_files,
        "documentation": docs,
        "declared_dependencies": deps,
        "test_frameworks": test_frameworks(root, deps),
        "build_systems": _build_systems(names),
        "dependency_managers": sorted({lf["manager"] for lf in lockfiles} |
                                      ({"npm"} if "package.json" in names else set()) |
                                      ({"pip"} if any(f in names for f in PY_DEP_FILES) else set())),
    }


def _build_systems(names):
    systems = []
    if "package.json" in names:
        systems.append("npm")
    if "pom.xml" in names:
        systems.append("maven")
    if "build.gradle" in names or "build.gradle.kts" in names:
        systems.append("gradle")
    if "Cargo.toml" in names:
        systems.append("cargo")
    if "go.mod" in names:
        systems.append("go")
    if "Makefile" in names:
        systems.append("make")
    if "pyproject.toml" in names or "setup.py" in names:
        systems.append("python-packaging")
    return sorted(systems)
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
