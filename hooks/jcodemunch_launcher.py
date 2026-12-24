#!/usr/bin/env python3
"""jcodemunch_launcher.py: starts the jcodemunch server so that no answer is older than the files without saying so, and that it reads import
paths of TypeScript as the compiler does (`lib/nearest_config.py`).

By itself the server compares its index with the disk at most every 30 seconds, for 12 of its tools, within two seconds. Five seconds
after a file had begun to use a function it called that function "safe to delete, confidence 1.0". Here it looks before every answer
about the code (`Look`):

  nothing changed      the answer is current
  up to 50 files       it reads them first, in a repository of up to INLINE_FILES code files. In a larger one that takes 10 to 80
                       seconds and hundreds of MB after every edit
  everything else      the answer names the files it does not know, and `check_delete_safe` searches them as text. More than 50, as after
                       a branch switch in another terminal, also start the background worker (only a git repository has one)

The file runs twice: as the command of the server, and in jcodemunch's own Python, the only one that can import the tool. Whatever goes
wrong with these additions, the server starts as it is: with an older or a later version of the tool, or while an update of this package
is changing its files. `--check` ends with 1 when they are not in place.
"""
from __future__ import annotations

import hashlib
import importlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from importlib import metadata
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
INSIDE, CHECK = "--inside", "--check"
INLINE_FILES = 5000
LOOK_S = 8.0  # for the look and the reading; what takes longer goes on behind the answer, which says so
NAMED = 12    # files that an answer names
ALSO = {"check_delete_safe", "check_edit_safe", "check_rename_safe", "get_dead_code_v2", "find_dead_code", "get_changed_symbols", "get_file_tree",
        "get_hotspots", "get_impact_preview", "get_class_hierarchy", "find_implementations", "get_untested_symbols", "assemble_task_context"}
ABSENT = {"safe_to_delete", "internal_only", "test_coverage_only"}  # verdicts that rest on something not being there
OLDER = "This answer is older than these changed files: what they use or define can be missing from it. A text search reads them as they are."
UNCLEAR = "It is not clear which files changed since the index was made, so this answer can be older than they are. A text search reads them as they are."


class Look:
    """Stands in front of five functions of the tool. Raises AttributeError when a version does not have them."""

    def __init__(self, tool, delete_tool, code_files, start_worker):
        self.tool, self.code_files, self.start_worker = tool, code_files, start_worker
        self.plain = (tool.refresh_before_read, tool._changes, tool._indexable, delete_tool.check_delete_safe, tool._git)
        self.here = threading.local()  # what `changes` found for the answer in this thread: `root` and `files`, {path: time stamp}
        self.known: dict = {}          # {path: time stamp} of files that the index holds, or was given, as they are
        self.older: dict = {}          # {repo: (root, files the index does not know; None when that is unclear)}
        self.started: dict = {}
        tool.REFRESH_MAX_FILES, tool.REFRESH_COOLDOWN_SECONDS, tool.REFRESH_BUDGET_SECONDS  # noqa: B018 - they have to be there
        tool.READ_TOOLS = frozenset(tool.READ_TOOLS) | ALSO
        tool.REFRESH_COOLDOWN_SECONDS, tool.REFRESH_BUDGET_SECONDS = 0.0, LOOK_S
        tool.refresh_before_read, tool._changes, tool._indexable, delete_tool.check_delete_safe, tool._git = self.refresh, self.changes, self.indexable, self.deletable, self.git

    def git(self, root, deadline, *args):
        """The tool's one way to git. A folder without git, which it would never refresh, is told to it as a repository that tracks nothing (`walk`)."""
        if args[0] == "rev-parse":
            self.here.disk = (self.plain[4](root, deadline, *args) or b"").strip() != b"true"
            return b"true"
        out = self.plain[4](root, deadline, *args) if not self.here.disk else b"" if args[0] == "diff" else self.walk(root, deadline)
        if args[0] == "ls-files":
            self.here.untracked = (out or b"").decode("utf-8", "replace").split("\0")
        return out

    def walk(self, root, deadline):  # the files on disk as `git ls-files -z` prints them; None when that is more than one answer may cost
        found = []
        for folder, dirs, names in os.walk(root):
            at = "" if folder == str(root) else _rel(folder, root) + "/"
            dirs[:] = [d for d in dirs if d != ".git" and self.code_files([f"{at}{d}/x.ts"])]  # not into `node_modules`, `dist` and the like
            found += [at + n for n in names]
            if len(found) > 4 * INLINE_FILES or time.monotonic() > deadline:
                return None
        return "\0".join(found).encode("utf-8", "replace")

    def indexable(self, root, index, candidates, deadline):
        """New files: only those that the worker would index. Without this, 200 new pictures hid a new source file."""
        return self.plain[2](root, index, self.code_files(candidates), deadline)

    def changes(self, root, head, index, deadline):
        self.here.root, self.here.files = root, None
        got = self.plain[1](root, head, index, deadline)
        if got is None:
            return None
        stored, held = getattr(index, "file_mtimes", None) or {}, set(index.source_files)  # git names no change of an untracked file, also one the index holds
        unnamed = [(str(Path(root, p)), _stamp(Path(root, p)), stored.get(p)) for p in sorted(held if self.here.disk else held.intersection(self.here.untracked))]
        real, files = [], {}
        for kind, path in [*got[0], *(("modified" if now else "deleted", p) for p, now, was in unnamed if not now or now[0] != was or self.known.get(p, now) != now)]:
            stamp = _stamp(path)
            if stamp and len(files) <= self.tool.REFRESH_MAX_FILES and (self.known.get(path) == stamp or _same(index, root, path)):
                self.known[path] = stamp  # only the time stamp is new, as after `git stash pop`
                continue
            files[path] = stamp
            real.append((kind, path))
        self.here.files = files
        return ([] if len(index.source_files) > INLINE_FILES else real), got[1]

    def refresh(self, repo, storage_path=None):
        try:
            return self._refresh(repo, storage_path)
        except Exception:  # noqa: BLE001 - the server would swallow it and answer as if nothing had changed
            self.older[repo] = (None, None)
            return {"reason": "undetermined", "refreshed": None, "note": UNCLEAR}

    def _refresh(self, repo, storage_path):
        self.here.root, self.here.files, self.here.disk, self.here.untracked = None, {}, False, ()
        said = self.plain[0](repo, storage_path)
        root, files, reason = self.here.root, self.here.files, (said or {}).get("reason")
        if (said or {}).get("refreshed"):
            self.known.update({p: s for p, s in files.items() if s})  # what the index does not take is not given to it again
            files = {}
        elif reason == "in_progress" and not files:  # the reading that an earlier answer began
            root, files = self.older.get(repo, (None, None))
        unclear = files is None or reason in ("undetermined", "too_many_files")
        self.older[repo] = (root, None if unclear else list(files))
        if not files and not unclear:
            return said
        if reason in ("too_many_files", "failed") and time.monotonic() - self.started.get(root, -20) >= 20:
            self.started[root] = time.monotonic()
            self.start_worker(root)
        block = {k: v for k, v in (said or {}).items() if k in ("reason", "refreshed", "stale_files", "stale_files_basis")}
        if not files:
            return {**block, "note": UNCLEAR}
        return {"stale_files": len(files), "refreshed": 0, **block, "changed": [_rel(p, root) for p in list(files)[:NAMED]], "note": OLDER}

    def deletable(self, repo, symbol, **more):
        said, (root, files) = self.plain[3](repo=repo, symbol=symbol, **more), self.older.get(repo, (None, []))
        if files == [] or said.get("verdict") not in ABSENT:
            return said
        target = said.get("target") or {}
        name = re.compile(rf"(?<!\w){re.escape(str(target.get('name') or symbol))}(?!\w)")
        # in its own file the definition holds the name once
        using = [p for p in files or () if len(name.findall(_text(p))) > (_rel(p, root) == target.get("file"))]
        if files and not using:
            return said
        return {**{k: v for k, v in said.items() if k != "stop_rule"}, "verdict": "index_is_older", "confidence": 0.0,
                "blockers": [{"kind": "changed_file_with_the_name", "file": _rel(p, root)} for p in using[:NAMED]],
                "recommended_action": "Files that changed after the index was made hold this name." if using else UNCLEAR}


def _rel(path, root) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")


def _stamp(path):  # size and inode too: two writes within one tick of the kernel clock carry one time stamp
    try:
        return (at := os.stat(path)).st_mtime_ns, at.st_size, at.st_ino
    except OSError:
        return None


def _text(path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _same(index, root, path) -> bool:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() == (index.file_hashes or {}).get(_rel(path, root))
    except OSError:
        return False


def _ours(module: str):
    sys.path.insert(0, str(HOOKS))
    try:
        return importlib.import_module(f"lib.{module}")
    finally:
        sys.path.remove(str(HOOKS))  # no file of ours stands in for a module of the tool


def _look(python: str) -> None:
    plat, shards = _ours("platform"), _ours("shards")
    from jcodemunch_mcp import refresh_on_read
    from jcodemunch_mcp.tools import check_delete_safe
    Look(refresh_on_read, check_delete_safe, lambda files: shards.code_files(dict.fromkeys(files, False)),
         lambda root: plat.spawn_detached([python, str(HOOKS / "index-lifecycle.py"), "reprobe", "--root", root], cwd=str(HOOKS)))


def _nearest(_python: str) -> None:
    config = _ours("nearest_config")
    from jcodemunch_mcp.parser import imports
    config.Nearest(imports)


def prepare(python: str) -> list:
    """Put both additions in place, each for itself; what is lost by those that do not fit. `python` is the interpreter of our hooks."""
    lost = []
    for add, what in ((_look, "its answers can be old after an edit"),
                      (_nearest, "it can find nobody for a used file where a tsconfig has `baseUrl`, two apps have the same alias or a workspace shares packages")):
        try:
            add(python)
        except Exception as exc:  # noqa: BLE001 - a session without these additions is better than one without the index
            lost.append(f"jcodemunch runs without the additions of jcodemunch_launcher.py: {what} ({type(exc).__name__}: {exc})")
    return lost


def entry():
    """What the command `jcodemunch-mcp` starts in the installed version: `cli_entry:cli`, in earlier ones `server:main`."""
    for point in metadata.entry_points(group="console_scripts", name="jcodemunch-mcp"):
        return point.load()
    from jcodemunch_mcp.server import main as server
    return server


def inside(python: str, argv: list) -> int:
    broken = prepare(python)
    if broken:
        print(*broken, sep="\n", file=sys.stderr)
    if argv == [CHECK]:
        return bool(broken)
    sys.argv = ["jcodemunch-mcp", *argv]
    return entry()() or 0


def command(argv: list) -> tuple:
    env = {**{k: v for k, v in os.environ.items() if k not in ("PYTHONEXECUTABLE", "PYTHONHOME")}, "PYTHONSAFEPATH": "1"}
    try:
        if str(HOOKS) not in sys.path:
            sys.path.insert(0, str(HOOKS))
        from lib import safe_git, tool_env
        env = safe_git.env(".", env)  # the server starts git in the open project
        python = tool_env.python_of("jcodemunch-mcp", "jcodemunch-mcp", "jcodemunch_mcp")
    except Exception:  # noqa: BLE001 - an update is changing the files of this package at this moment
        python = None
    if python is None:  # or it is installed in a way we do not know: the plain server
        return [shutil.which("jcodemunch-mcp") or str(Path.home() / ".local" / "bin" / "jcodemunch-mcp"), *argv], env
    return [python, "-I", "-X", "utf8", str(Path(__file__).resolve()), INSIDE, sys.executable, *argv], env


def main() -> int:
    if sys.argv[1:2] == [INSIDE]:
        return inside(sys.argv[2], sys.argv[3:])
    argv, env = command(sys.argv[1:])
    if INSIDE not in argv and CHECK in argv:
        return 1
    if os.name != "nt":
        os.execve(argv[0], argv, env)
    return subprocess.run(argv, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
