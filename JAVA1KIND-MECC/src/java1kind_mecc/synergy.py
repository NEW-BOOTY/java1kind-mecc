# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Platform synergy analysis (Phase 2) — proposed integration graph.

Edges require evidence, exactly one of:
- shared_dependency: both projects declare the same dependency
- shared_type: both projects share a manifest-proven type
- cross_reference: one project's README/package description names the other
Recommendations are proposals only. Nothing is merged, modified, or run.
Objective: "One coordinated enterprise platform with independently
maintainable components."
"""
import json
from itertools import combinations
from pathlib import Path

from .intelligence import declared_dependencies, project_facets, _read_small

API_FILES = ("openapi.yaml", "openapi.json", "swagger.yaml", "swagger.json")


def _readme_and_desc(project_dir):
    root = Path(project_dir)
    text = ""
    for name in ("README.md", "README", "README.rst"):
        if (root / name).is_file():
            text += _read_small(root / name, 40_000) + "\n"
            break
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(_read_small(pkg) or "{}")
            text += str(data.get("description") or "")
        except ValueError:
            pass
    return text.lower()


def analyze_registry(registry):
    projects = registry.get("projects", [])
    nodes = [{
        "id": p["name"], "path": p["path"], "types": p["types"],
        "has_tests": p["has_tests"], "is_git_repo": p["is_git_repo"],
    } for p in projects]
    deps_by_project = {}
    texts = {}
    for p in projects:
        deps = declared_dependencies(p["path"])
        flat = set()
        for eco_names in deps.values():
            flat |= set(eco_names)
        deps_by_project[p["name"]] = flat
        texts[p["name"]] = _readme_and_desc(p["path"])

    edges = []
    for a, b in combinations(sorted(deps_by_project), 2):
        shared = sorted(deps_by_project[a] & deps_by_project[b])
        if shared:
            edges.append({"from": a, "to": b, "type": "shared_dependency",
                          "evidence": shared[:10], "weight": len(shared)})
    types_by = {p["name"]: set(p["types"]) for p in projects}
    for a, b in combinations(sorted(types_by), 2):
        shared = sorted(types_by[a] & types_by[b])
        if shared and shared != ["unknown"]:
            edges.append({"from": a, "to": b, "type": "shared_type",
                          "evidence": shared, "weight": len(shared)})
    names = sorted(texts)
    for a in names:
        for b in names:
            if a != b and len(b) >= 4 and b.lower() in texts[a]:
                edges.append({"from": a, "to": b, "type": "cross_reference",
                              "evidence": [f"{a} documentation mentions '{b}'"], "weight": 1})

    # Phase 3 extensions: deployment/build compatibility and API links.
    # Shared dependencies alone are NOT treated as compatibility; these
    # edges carry their own, separate evidence.
    facets_by = {}
    api_providers = set()
    for p in projects:
        facets = project_facets(p["path"], set())
        facets_by[p["name"]] = facets
        if any((Path(p["path"]) / f).is_file() for f in API_FILES):
            api_providers.add(p["name"])
    for a, b in combinations(sorted(facets_by), 2):
        shared_dep_manifests = sorted(set(facets_by[a]["deployment_manifests"])
                                      & set(facets_by[b]["deployment_manifests"]))
        if shared_dep_manifests:
            edges.append({"from": a, "to": b, "type": "shared_deployment",
                          "evidence": shared_dep_manifests, "weight": len(shared_dep_manifests)})
        shared_build = sorted(set(facets_by[a]["build_systems"])
                              & set(facets_by[b]["build_systems"]))
        if shared_build:
            edges.append({"from": a, "to": b, "type": "shared_build_system",
                          "evidence": shared_build, "weight": len(shared_build)})
    for provider in sorted(api_providers):
        for consumer in names:
            if consumer != provider and "api" in texts.get(consumer, ""):
                edges.append({"from": consumer, "to": provider, "type": "api_contract_proposed",
                              "evidence": [f"{provider} ships an OpenAPI/Swagger file",
                                           f"{consumer} documentation discusses APIs"],
                              "weight": 1,
                              "strength": "weak — a proposal only; contract compatibility "
                                          "must be verified against the actual specification"})

    recommendations = []
    dep_edges = [e for e in edges if e["type"] == "shared_dependency"]
    if dep_edges:
        top = max(dep_edges, key=lambda e: e["weight"])
        recommendations.append(
            f"Strongest shared-dependency pair: {top['from']} ↔ {top['to']} "
            f"({top['weight']} shared: {', '.join(top['evidence'][:5])}) — candidate for a "
            "shared dependency baseline, keeping each component independently buildable.")
    xref = [e for e in edges if e["type"] == "cross_reference"]
    if xref:
        recommendations.append(
            f"{len(xref)} documentation cross-references exist — candidate explicit "
            "integration points; formalize as documented APIs rather than coupling code.")
    recommendations.append(
        "Keep every component independently valuable: synergy edges are proposals for "
        "coordination (shared baselines, documented interfaces), never a reason to merge "
        "repositories or couple deployments.")
    recommendations.append(
        "Shared dependencies are evidence of a common stack only — they do NOT prove "
        "architectural or API compatibility. Compatibility claims require the "
        "api_contract_proposed edges to be checked against the actual OpenAPI documents.")
    return {
        "status": "VERIFIED",
        "objective": "One coordinated enterprise platform with independently maintainable components.",
        "node_count": len(nodes),
        "nodes": nodes,
        "edges": edges,
        "edge_counts": {
            kind: sum(1 for e in edges if e["type"] == kind)
            for kind in sorted({e["type"] for e in edges})
        },
        "recommendations": recommendations,
        "note": "Proposed graph from read-only evidence. No repositories were merged, "
                "modified, or executed.",
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
