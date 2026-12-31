"""Directory sync planning + execution with conflict strategies.

Plan first, touch nothing. The plan says per file: copy / update /
unchanged / conflict / delete. Execution honours --dry-run, and
conflicts (both sides changed since... well, here: same path, different
content, destination newer) are resolved by an explicit strategy,
never silently.
"""
from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass

STRATEGIES = ("skip", "source-wins", "newer-wins", "keep-both")


@dataclass
class FileInfo:
    rel: str
    size: int
    mtime: float
    sha256: str


@dataclass
class PlanEntry:
    rel: str
    action: str  # copy | update | unchanged | conflict | delete | skip-conflict
    detail: str = ""


def scan(root: str) -> dict[str, FileInfo]:
    if not os.path.isdir(root):
        raise NotADirectoryError(root)
    found = {}
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            with open(full, "rb") as fh:
                digest = hashlib.sha256(fh.read()).hexdigest()
            stat = os.stat(full)
            found[rel] = FileInfo(rel, stat.st_size, stat.st_mtime, digest)
    return found


def plan_sync(src: str, dst: str, strategy: str = "skip", delete: bool = False) -> list[PlanEntry]:
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy must be one of {STRATEGIES}")
    src_files = scan(src)
    dst_files = scan(dst) if os.path.isdir(dst) else {}
    entries = []
    for rel in sorted(src_files):
        s, d = src_files[rel], dst_files.get(rel)
        if d is None:
            entries.append(PlanEntry(rel, "copy", f"{s.size} bytes, new"))
        elif s.sha256 == d.sha256:
            entries.append(PlanEntry(rel, "unchanged"))
        elif d.mtime > s.mtime:
            # destination changed more recently than source: conflict
            if strategy == "skip":
                entries.append(PlanEntry(rel, "skip-conflict", "destination newer, skipped"))
            elif strategy == "keep-both":
                entries.append(PlanEntry(rel, "conflict", "keep-both: save .conflict copy"))
            elif strategy == "newer-wins":
                entries.append(PlanEntry(rel, "skip-conflict", "newer-wins: destination kept"))
            else:  # source-wins
                entries.append(PlanEntry(rel, "update", "source-wins over newer destination"))
        else:
            entries.append(PlanEntry(rel, "update", f"{d.size} -> {s.size} bytes"))
    if delete:
        for rel in sorted(set(dst_files) - set(src_files)):
            entries.append(PlanEntry(rel, "delete", "not in source"))
    return entries


def execute_plan(src: str, dst: str, entries: list[PlanEntry], dry_run: bool = False) -> list[str]:
    """Returns human-readable lines of what was (or would be) done."""
    lines = []
    for entry in entries:
        if entry.action in ("unchanged", "skip-conflict"):
            lines.append(f"{entry.action}: {entry.rel}")
            continue
        lines.append(f"{'[dry-run] ' if dry_run else ''}{entry.action}: {entry.rel} {entry.detail}".strip())
        if dry_run:
            continue
        src_path, dst_path = os.path.join(src, entry.rel), os.path.join(dst, entry.rel)
        if entry.action == "delete":
            os.remove(dst_path)
            continue
        os.makedirs(os.path.dirname(dst_path) or dst, exist_ok=True)
        if entry.action == "conflict":  # keep-both
            shutil.copy2(dst_path, dst_path + ".conflict")
        shutil.copy2(src_path, dst_path)
    return lines
