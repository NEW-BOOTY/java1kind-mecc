# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Immutable execution snapshots (Phase 4).

A snapshot is a verified, self-contained copy of a project's source
tree under MECC/build/snapshots/<digest>/, created read-only from the
original (the original is never modified). Execution plans bind to the
snapshot digest, and the sandbox mounts the snapshot — so the exact
bytes approved are the exact bytes executed, even if the original
project changes afterwards.

Safety rules enforced at capture time (creation FAILS, listing the
offenders — nothing is silently dropped):
  * symlinks whose target escapes the project root are rejected;
  * special files (fifo/socket/device) are rejected;
  * regular files with st_nlink > 1 (hardlinks) are rejected — their
    content can alias files outside the tree;
  * symlinks that stay inside the tree are preserved as symlinks.
File permission bits are preserved and recorded. The snapshot digest
is the SHA-256 of the canonical manifest entries.

Environment note (measured in Phase 4): on this workspace filesystem,
chmod by this process strips setuid/setgid/sticky bits (the tree's
group differs from the process egid and the capability set does not
restore them — the same chmod preserves setgid under /tmp). Snapshot
modes therefore record permission bits (0o777) only, and special mode
bits are normalized OUT of both capture and verification, so a
snapshot can never silently gain or claim special bits it does not
have. This is the safe direction: a setuid file would lose the bit,
never gain it.
"""
import hashlib
import json
import os
import shutil
import stat
import time
from pathlib import Path

from . import approvals

EXCLUDE = {"node_modules", ".git", ".venv", "venv", "__pycache__", ".astro", "dist"}


class SnapshotError(Exception):
    pass


def _hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _scan(root):
    """Return (entries, rejected). Entries describe the tree
    deterministically; rejected lists unsafe items."""
    root = Path(root).resolve()
    entries, rejected = [], []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE)
        base = Path(dirpath)
        for name in sorted(dirnames + filenames):
            path = base / name
            rel = str(path.relative_to(root))
            mode = os.lstat(path).st_mode
            if stat.S_ISLNK(mode):
                target = os.readlink(path)
                resolved = (path.parent / target).resolve() if not os.path.isabs(target) \
                    else Path(target).resolve()
                if root not in resolved.parents and resolved != root:
                    rejected.append({"path": rel, "reason": f"symlink escapes project root -> {target}"})
                else:
                    entries.append({"path": rel, "type": "link", "target": target})
            elif stat.S_ISDIR(mode):
                entries.append({"path": rel, "type": "dir",
                                "mode": stat.S_IMODE(mode) & 0o777})
            elif stat.S_ISREG(mode):
                info = os.lstat(path)
                if info.st_nlink > 1:
                    rejected.append({"path": rel, "reason": "hardlinked file (st_nlink > 1) — content may alias data outside the tree"})
                else:
                    entries.append({"path": rel, "type": "file",
                                    "size": info.st_size,
                                    "sha256": _hash_file(path),
                                    "mode": stat.S_IMODE(mode) & 0o777})
            else:
                rejected.append({"path": rel, "reason": "special file (not a regular file, directory, or safe symlink)"})
    entries.sort(key=lambda e: e["path"])
    return entries, rejected


def snapshot_digest_of(entries):
    canon = json.dumps(entries, sort_keys=True)
    return hashlib.sha256(canon.encode()).hexdigest()


def create_snapshot(mecc_root, project_dir):
    root = Path(project_dir).resolve()
    if not root.is_dir():
        raise SnapshotError(f"project not found: {project_dir}")
    entries, rejected = _scan(root)
    if rejected:
        raise SnapshotError("snapshot refused — unsafe items: " +
                            "; ".join(f"{r['path']} ({r['reason']})" for r in rejected))
    digest = snapshot_digest_of(entries)
    snap_dir = Path(mecc_root) / "build" / "snapshots" / digest[:16]
    tree = snap_dir / "tree"
    if snap_dir.is_dir() and (snap_dir / "manifest.json").is_file():
        state = verify_snapshot(snap_dir)
        if state["ok"]:
            return state | {"reused": True}
        raise SnapshotError(f"existing snapshot {snap_dir} failed verification")
    tree.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        src = root / entry["path"]
        dst = tree / entry["path"]
        if entry["type"] == "dir":
            dst.mkdir(parents=True, exist_ok=True)
            os.chmod(dst, entry["mode"])
        elif entry["type"] == "link":
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(entry["target"], dst)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            os.chmod(dst, entry["mode"])
    source_digest, _ = approvals.source_digest(root)
    manifest = {
        "kind": "mecc_source_snapshot",
        "original_project": str(root),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source_digest": source_digest,
        "snapshot_digest": digest,
        "entries": entries,
        "note": "Created read-only from the original; the original was not "
                "modified. Execution binds to snapshot_digest. Recorded modes "
                "are permission bits only: special bits (setuid/setgid/sticky) "
                "cannot be preserved by chmod on this filesystem and are "
                "normalized out of capture and verification.",
    }
    (snap_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return verify_snapshot(snap_dir) | {"reused": False}


def verify_snapshot(snap_dir):
    snap_dir = Path(snap_dir)
    manifest_path = snap_dir / "manifest.json"
    if not manifest_path.is_file():
        return {"ok": False, "reason": "manifest.json missing", "snapshot_dir": str(snap_dir)}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries, rejected = _scan(snap_dir / "tree")
    digest = snapshot_digest_of(entries)
    ok = (digest == manifest["snapshot_digest"] and not rejected)
    return {
        "ok": ok,
        "snapshot_dir": str(snap_dir),
        "tree": str(snap_dir / "tree"),
        "snapshot_digest": manifest["snapshot_digest"],
        "recomputed_digest": digest,
        "source_digest": manifest["source_digest"],
        "original_project": manifest["original_project"],
        "files": sum(1 for e in entries if e["type"] == "file"),
        "rejected_on_verify": rejected,
    }
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
