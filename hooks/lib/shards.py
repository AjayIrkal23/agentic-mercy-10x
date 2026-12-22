"""shards.py: which files of a repository belong in an index, and which parts of a large one get an index of their own.

Every engine here loads its whole index into memory, so size decides. Up to WHOLE_MAX code files one index holds the
repository. Above that a unit is the largest folder with at most UNIT_MAX code files, and only the units worked on last have an
index: as many as fit into ACTIVE_FILES, at most ACTIVE_MAX.
"""
from __future__ import annotations

import posixpath
import re
from collections import Counter
from pathlib import Path

from . import platform as plat
from .code_files import CODE_EXTENSIONS

WHOLE_MAX = 40_000
UNIT_MAX = 25_000
ACTIVE_FILES = 3 * UNIT_MAX
ACTIVE_MAX = 12
GRAPH_MAX = 10_000
DOCS_MAX = 10_000
DOC_EXTENSIONS = frozenset({".md", ".mdx", ".markdown", ".rst", ".adoc", ".txt"})
# Somebody else's code and machine output, also when it is committed; the second list only while git does not track it: a
# tracked `src/coverage/` is a module, an untracked one a report.
_FOREIGN = re.compile(r"(^|/)(attic|node_modules|bower_components|vendor|Pods|site-packages|\.?venv|\.yarn|\.next|\.nuxt|"
                      r"\.playwright-mcp|\.claude|graphify-out|test-results|playwright-report)/|\.(min|umd|bundle)\.js$")
_OUTPUT = re.compile(r"(^|/)(dist|build|out|coverage|target|bin|obj)/")


def listed(root, timeout: float = 600) -> "dict | None":
    """{path: git tracks it} for every file on disk that git does not ignore, relative with forward slashes. None when git
    cannot say. Tags of `ls-files -t`: S is left out of a sparse checkout, R is deleted and not committed yet, ? is new."""
    cp = plat.run(["git", "--no-optional-locks", "-C", str(root), "ls-files", "-z", "-t", "--cached", "--deleted", "--others",
                   "--exclude-standard"], timeout=timeout)
    if cp.returncode:
        return None
    files, gone = {}, set()
    for row in cp.stdout.split("\0"):
        tag, _, path = row.partition(" ")
        if tag == "R":
            gone.add(path)
        elif path and tag != "S":
            files[path] = tag != "?"
    return {p: tracked for p, tracked in files.items() if p not in gone}


def _of(files: dict, extensions) -> list:
    return [f for f, tracked in files.items() if posixpath.splitext(f)[1].lower() in extensions
            and not _FOREIGN.search(f) and (tracked or not _OUTPUT.search(f))]


def code_files(files: dict) -> list:
    return _of(files, CODE_EXTENSIONS)


def doc_files(files: dict) -> list:
    return _of(files, DOC_EXTENSIONS)


def left_out(files: dict) -> int:
    """How many committed code files no index holds because of the folder they lie in."""
    return sum(tracked and posixpath.splitext(f)[1].lower() in CODE_EXTENSIONS and bool(_FOREIGN.search(posixpath.dirname(f) + "/"))
               for f, tracked in files.items())


def units(files, whole_max: int = WHOLE_MAX, unit_max: int = UNIT_MAX, known=()) -> dict:
    """{folder: number of files}; {"": n} when one index holds them all. Files that lie directly in a folder that had
    to be split belong to no unit. What is `known` keeps its form for a tenth beyond the limit, so that a few files more or
    less do not build everything anew."""
    if len(files) <= whole_max * (1.1 if "" in known else 0.9 if known else 1):
        return {"": len(files)}
    total: Counter = Counter()
    for f in files:
        folder = posixpath.dirname(f)
        while folder:
            total[folder] += 1
            folder = posixpath.dirname(folder)
    fits = {d: n for d, n in total.items() if n <= unit_max * (1.1 if d in known else 1)}
    return {d: n for d, n in sorted(fits.items()) if posixpath.dirname(d) not in fits}


def unit_of(path: str, folders) -> "str | None":
    """The unit that holds `path`, or None."""
    while True:
        if path in folders:
            return path
        if not path:
            return None
        path = posixpath.dirname(path)


def unindexed(part: dict, path: "str | None") -> bool:
    """A large repository, and none of its indexes holds `path`. `part` is the stored coverage of one engine."""
    return bool(path) and part.get("on_disk", 0) > 0.9 * WHOLE_MAX and unit_of(path, part.get("units") or {}) is None


def recent(root, commits: int = 30) -> list:
    """The files of the last commits, one entry per change: where work goes on in a repository nothing is known about yet."""
    cp = plat.run(["git", "--no-optional-locks", "-C", str(root), "log", "-n", str(commits), "--no-merges", "--name-only", "--format=", "-z"], timeout=60)
    return [p for p in cp.stdout.replace("\n", "\0").split("\0") if p] if cp.returncode == 0 else []


def active(plan: dict, touched: dict, known: dict, recent_files=lambda: ()) -> list:
    """The units that get an index: the one that is everything, else those worked on last. `touched`: {path: time},
    `known`: {unit: its record}."""
    if "" in plan:
        return [""]
    last = {u: known[u].get("built_at", 0) / 10 for u in known if u in plan}  # known ones stay until others need the place
    for path, ts in touched.items():
        unit = unit_of(path, plan)
        if unit is not None:
            last[unit] = max(last.get(unit, 0), ts)
    if not last:
        last = dict(Counter(u for u in (unit_of(p, plan) for p in recent_files()) if u is not None).most_common(3))
    chosen, room = [], ACTIVE_FILES
    for unit in sorted(last, key=last.get, reverse=True):
        if len(chosen) < ACTIVE_MAX and (plan[unit] <= room or not chosen):
            chosen.append(unit)
            room -= plan[unit]
    return chosen


def relative(root, path) -> "str | None":
    """`path` relative to `root` with forward slashes ("" for the root itself), None when it lies outside."""
    try:
        rel = Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except (OSError, ValueError):
        return None
    return "" if rel == "." else rel
