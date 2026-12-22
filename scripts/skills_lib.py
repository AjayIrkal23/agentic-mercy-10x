#!/usr/bin/env python3
"""
skills_lib.py: what validate_skills.py and vendor_skill.py share.

Reading frontmatter, hashing a skill folder, and the lists of skills and sources. Standard library; PyYAML when
it is there. Without it a simple reader still finds `name` and `description`.
"""
from __future__ import annotations

import fnmatch
import functools
import hashlib
import json
import os
import re
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore[assignment]

CLAUDE_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = CLAUDE_DIR / "skills"
HOOKS_DIR = CLAUDE_DIR / "hooks"
SOURCES_PATH = HOOKS_DIR / "skills-sources.json"

_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
_HASH_EXCLUDE_DIRS = {".git", ".git-upstream", "__pycache__", ".pytest_cache",
                      ".venv", "node_modules", ".img2threejs", ".vendored"}
_HASH_EXCLUDE_SUFFIX = {".pyc", ".pyo"}


def read_frontmatter(path: Path) -> tuple[dict, str, bool]:
    """(frontmatter, body, ok); ok is False without valid frontmatter."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}, "", False
    m = _FM_RE.match(text)
    if not m:
        return {}, text, False
    if yaml is None:
        fm = _simple_parse(m.group(1))
        return fm, m.group(2), bool(fm)
    try:
        fm = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return {}, m.group(2), False
    return (fm, m.group(2), True) if isinstance(fm, dict) else ({}, m.group(2), False)


def _simple_parse(fm_text: str) -> dict:
    """Top-level `key: value` pairs, indented lines joined to the one before."""
    out: dict = {}
    key = None
    for line in fm_text.splitlines():
        if line[:1] in (" ", "\t") and key is not None:
            out[key] = f"{out[key]} {line.strip()}".strip()
            continue
        m = re.match(r"^([A-Za-z][\w-]*):\s?(.*)$", line)
        key = m.group(1) if m else None
        if m:
            out[key] = m.group(2).strip()
    return out


@functools.lru_cache(maxsize=4)
def _runtime_table(sources: str) -> dict[str, tuple[str, ...]]:
    try:
        data = json.loads(Path(sources).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: tuple(v["runtime_paths"]) for k, v in data.items()
            if not k.startswith("_") and isinstance(v, dict) and v.get("runtime_paths")}


def runtime_paths(name: str) -> tuple[str, ...]:
    """Files a vendored skill writes into its own folder when it runs (downloads, caches, the user's own state).
    Hashes skip them and vendor_skill.py carries them across an update."""
    return _runtime_table(str(HOOKS_DIR / "skills-sources.json")).get(name, ())


def is_runtime(rel: str, patterns) -> bool:
    """fnmatch globs on a path with forward slashes (``*`` crosses ``/``); the last match wins, ``!`` takes back in."""
    hit = False
    for p in patterns:
        neg = p.startswith("!")
        if fnmatch.fnmatchcase(rel, p[1:] if neg else p):
            hit = not neg
    return hit


def dir_content_hash(root: Path, follow_symlinks: bool = True, ignore=None) -> str:
    """sha256 over (relative path, file hash) of all files that stay the same between runs. ``ignore``: runtime
    globs; None looks them up by the name of the folder. Paths are hashed with forward slashes on every system."""
    root = Path(root)
    pats = runtime_paths(root.name) if ignore is None else tuple(ignore)
    entries: list[tuple[str, str]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
        dirnames[:] = [d for d in dirnames if d not in _HASH_EXCLUDE_DIRS]
        for fn in filenames:
            fp = Path(dirpath) / fn
            rel = fp.relative_to(root).as_posix()
            if fp.suffix in _HASH_EXCLUDE_SUFFIX or (pats and is_runtime(rel, pats)):
                continue
            try:
                entries.append((rel, hashlib.sha256(fp.read_bytes()).hexdigest()))
            except OSError:
                continue
    h = hashlib.sha256()
    for rel, fh in sorted(entries):
        h.update(rel.encode())
        h.update(fh.encode())
    return h.hexdigest()


def vendored_sources() -> dict:
    """The entries of hooks/skills-sources.json, also those that put files into a skill of our own ("skill/folder")."""
    try:
        data = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, dict)}


def skill_dirs() -> list[Path]:
    return [d for d in sorted(SKILLS_DIR.iterdir()) if (d / "SKILL.md").is_file()]


def skill_names() -> list[str]:
    return [d.name for d in skill_dirs()]


def edited(provenance: dict) -> list[str]:
    """Vendored folders whose files differ from what vendor_skill.py wrote."""
    return [name for name, meta in provenance.items() if not name.startswith("_") and (SKILLS_DIR / name).is_dir()
            and dir_content_hash(SKILLS_DIR / name, ignore=runtime_paths(name)) != meta.get("baselineHash")]
