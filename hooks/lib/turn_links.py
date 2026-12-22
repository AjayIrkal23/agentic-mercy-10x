"""turn_links.py: what a change touches beside its own files, for the finish check (`turn_checks.py`).

  users(root, files)           which files import each of these
  tests(root, folder, ..)      which tests of a package to run for them, and which not
  theirs(root, ours, since)    is somebody else changing a file at this moment

A field that another package still reads, a caller in another folder and a test in `test/` break as easily as the file itself, and a check that looks only
beside the file is silent about them.
"""
from __future__ import annotations

import os
import re
import time
from itertools import islice
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

from lib import importers, safe_git, turns
from lib.import_paths import module_of

SECONDS, STEPS, MOST_TESTS = 15.0, 3, 12
JS = re.compile(r"\.[cm]?[jt]sx?$")
TEST = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?$|(?:^|/)(?:test_[^/]+|[^/]+_test)\.py$")
OUTSIDE = re.compile(r"(?:^|[._-])(?:it|int|integration|e2e|live|mongo|db|pg|smoke|contract)(?=[._-])", re.I)
DATABASE = re.compile(r"MONGO\w*_UR[IL]|DATABASE_URL|\bDB_(?:HOST|URL|NAME)\b|\bmongoose\.connect\(|\bMongoClient\(|MongoMemory|\bcreateConnection\("
                      r"|\bcreate_engine\(|\bpsycopg|\bsql\.Open\(|\b(?:pgx|pgxpool|mongo)\.(?:Connect|New)\(|testcontainers", re.I)
_IN_MEMORY = re.compile(r"\bMongoMemory(?:Server|ReplSet)\b|mongodb-memory-server|['\"]pg-mem['\"]")
_PASSES_ON = re.compile(r"\bexport\s+(?:type\s+)?(?:\*(?:\s+as\s+\w+)?|\{[^{}]*\})\s*from\s*['\"]([^'\"\n]+)['\"]")
_LOADS = re.compile(r"\b(?:from|import)\s+['\"](\.[^'\"\n]+)['\"]")
_HELPERS = re.compile(r"/(?:tests?|__tests__|e2e|helpers?|fixtures|support)/|(?:fixture|helper|harness|setup)[^/]*$", re.I)


class Users(NamedTuple):
    of: dict[Path, set[Path]]  # changed file -> the files that import it
    whole: bool  # False: no tool or no time for the search, so somebody may be missing

    @property
    def files(self) -> set[Path]:
        return set().union(*self.of.values())


class Turn(NamedTuple):
    since: str
    ours: set[Path]  # every file this session changed in the turn
    users: Users
    notes: list[str]  # "reason (details)": what no check looked at; a session hears each reason once


class Tests(NamedTuple):
    run: list[Path]
    need_database: list[Path]
    bring_database: list[Path]  # start one of their own in memory
    left_out: int  # tests that use these files too: over the limit, or in another package
    without: list[Path]  # changed files that no test uses


def names(some: Iterable[str], most: int = 3) -> str:
    listed = list(some)
    return ", ".join(listed[:most]) + (f" and {len(listed) - most} more" if len(listed) > most else "")


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _name(path: Path) -> str:
    """What an import calls the file: `price`, and for `price/index.ts` too."""
    return module_of(path.as_posix()).rsplit("/", 1)[-1]


def _passes_on(path: Path, file: Path) -> bool:
    if path.suffix == ".py":
        return path.name == "__init__.py"
    return any(_name(Path(spec)) == _name(file) for spec in _PASSES_ON.findall(read(path)))


def users(root: Path, files: list[Path]) -> Users:
    """Also through files that only pass names on (`export * from './order'`), three steps, so a shared package is seen from the others."""
    asked, whole, until = {}, True, time.monotonic() + SECONDS
    found = {f: set() for f in files if JS.search(f.name) or f.suffix in (".py", ".go")}
    todo = [(f, f, 0) for f in found]
    for changed, file, step in todo:  # it grows
        if file not in asked:
            left = until - time.monotonic()
            answer = importers.importers(root, file.relative_to(root).as_posix(), left) if left > 0 else importers.Answer([], False)
            whole, asked[file] = whole and answer.complete, {root / hit.path for hit in answer.hits if hit.kind in ("import", "glob", "path")}
        for path in asked[file] - found[changed] - {changed}:
            found[changed].add(path)
            if step < STEPS and _passes_on(path, file):
                todo.append((changed, path, step + 1))
    return Users(found, whole)


def beside(file: Path, folder: Path) -> set[Path]:
    """The tests next to a file, in `__tests__` there or one folder up, or the file itself when it is a test."""
    stem = re.sub(r"(?:\.test|\.spec)$", "", file.stem)
    if TEST.search(file.as_posix()):
        near = [file]
    elif file.suffix == ".py":
        near = [d / sub / f"test_{stem.replace('-', '_')}.py" for d in file.parents if d == folder or folder in d.parents for sub in ("", "tests")]
    elif JS.search(file.name):
        up = [file.parent.parent / "__tests__"] if folder in file.parents[1:] and stem != "index" else []
        near = [p for d in (file.parent, file.parent / "__tests__", *up) if d.is_dir() for p in d.iterdir() if p.name.startswith(f"{stem}.") and TEST.search(p.name)]
    else:
        near = []
    return {p for p in near if p.is_file()}


def _database(test: Path, steps: int = STEPS) -> str:
    """"needed", "own" (it starts one in memory) or "": by its name, its text, or the text of the helpers that it loads, because most reach theirs through those."""
    text = read(test)
    if steps == STEPS and OUTSIDE.search(test.name):
        return "needed"
    found = {"own" if _IN_MEMORY.search(text) else "needed" if DATABASE.search(text) else ""}
    for spec in _LOADS.findall(text) if steps else ():
        place = Path(os.path.normpath(test.parent / re.sub(r"\.[cm]?js$", "", spec)))
        helper = next((p for p in (Path(f"{place}{end}") for end in (".ts", ".js", ".tsx", ".mjs", "/index.ts")) if p.is_file()), None) if _HELPERS.search(place.as_posix()) else None
        found.add(_database(helper, steps - 1) if helper else "")
    return next((kind for kind in ("own", "needed") if kind in found), "")  # what starts one also names its address, in a variable for the app


def tests(root: Path, folder: Path, files: list[Path], used: Users, package: Callable[[Path], Path]) -> Tests:
    """Those beside the files, then those that import one of them, the nearest first; in a package with a dozen tests all of them. `package`: path -> its folder."""
    kind = JS if JS.search(files[0].name) else re.compile(re.escape(files[0].suffix) + "$")  # all of one language
    near = {f: beside(f, folder) for f in files}
    linked = {p for f in files for p in used.of.get(f, ()) if TEST.search(p.as_posix()) and kind.search(p.name) and p.is_file()}
    here, first = {p for p in linked if package(p) == folder}, set().union(*near.values())
    listed = str(safe_git.run(root, "ls-files", "-z", "-co", "--exclude-standard", "--", str(folder), timeout=20).stdout or "").split("\0")
    small = set(islice((p for p in (root / n for n in listed if TEST.search(n) and kind.search(n)) if p.is_file() and package(p) == folder), MOST_TESTS + 1))
    small = small if len(small) <= MOST_TESTS else set()

    def distance(test: Path) -> tuple:
        return test not in first, test not in here, min(len(os.path.relpath(test, f).split(os.sep)) for f in files), str(test)

    database = {t: _database(t) for t in sorted(first | here | small, key=distance)}
    run, need, bring = ([t for t, says in database.items() if says == wanted] for wanted in ("", "needed", "own"))
    without = [f for f in files if f.is_file() and f.suffix != ".go" and not (near[f] or small or TEST.search(f.as_posix()) or linked & used.of.get(f, linked))]
    return Tests(run[:MOST_TESTS], need, bring, len(run[MOST_TESTS:]) + len(linked - here), without)


def theirs(root: Path, ours: set[Path], since: str) -> Callable[[Path], bool]:
    """Has somebody else changed this file, or one that it imports, since the turn began? Two sessions in one repository are normal here. An error in the half-done
    work of the other one is not for this one to repair, and the other one hears of it at its own end."""
    began = turns.to_aware(since).timestamp()
    listed = str(safe_git.run(root, "ls-files", "-z", "-m", "-o", "--exclude-standard", timeout=20).stdout or "").split("\0")
    others = {p for p in (root / n for n in listed if n) if p not in ours and (JS.search(p.name) or p.suffix in (".py", ".go")) and _touched(p) >= began}
    line = re.compile(rf"[/'\"](?:{'|'.join(sorted(re.escape(_name(p)) for p in others))})(?:\.\w+)?['\"]") if others else None
    return lambda path: path in others or bool(line and line.search(read(path)))


def _touched(path: Path) -> float:
    try:
        return (path if path.exists() else path.parent).stat().st_mtime
    except OSError:
        return 0.0


__all__ = ["Users", "Turn", "Tests", "users", "beside", "tests", "theirs", "names", "read"]
