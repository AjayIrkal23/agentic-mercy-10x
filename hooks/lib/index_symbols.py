"""index_symbols.py: brings one symbol index (jcodemunch) up to date, batch by batch.

What is to do follows from comparing the index with the disk, so a run that was killed goes on where it was; the engine commits
each batch. What the engine does not tell is kept beside the state of the repository, in `<key>.skip`, per indexed folder:
  refused      {path: time stamp} of files it will not take: tried, and still not in the index
  same         {path: time stamp} of files with a new stamp and the old content: the index keeps the old stamp
  no_sentence  see index_summaries.py
The first two count only while the file keeps that stamp.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
import time
from pathlib import Path

from . import coverage as cov
from . import platform as plat
from . import shards
from .index_run import BATCH_TIMEOUT_S, Damaged, Failed, engine, server_env

BATCH, BATCH_BYTES = 3000, 60_000_000  # per engine call: 10 to 20 s, and far below its limit of 32,766 SQL variables
SMALL = 30                             # a batch that fails is cut down to this size, to find the files behind it
MB, MB_PER_FILE = 300, 0.045           # memory of the builder; measured 870 MB for 28,672 files
ROUNDS = 3                             # files may change while this runs; what changes all the time waits for the next event


def read(db: Path, sql: str, *values) -> list:
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        return conn.execute(sql, values).fetchall()
    finally:
        conn.close()


def _all_notes(root: Path) -> dict:
    try:
        return dict(json.loads(cov.state_path(root).with_suffix(".skip").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return {}


def notes(root: Path, folder: str) -> dict:
    return _all_notes(root).get(folder) or {}


def note(root: Path, folder: str, **new) -> None:
    """Only the worker writes here, and it holds the lock of the repository."""
    plat.atomic_write(cov.state_path(root).with_suffix(".skip"), json.dumps({**_all_notes(root), folder: {**notes(root, folder), **new}}))


def real(path) -> str:
    """A path in the form that can be compared; Windows writes one folder in several ways."""
    return os.path.normcase(os.path.realpath(path))


def _store() -> Path:
    return Path(os.environ.get("CODE_INDEX_PATH") or Path.home() / ".code-index")


def db_of(folder: Path) -> "Path | None":
    """The index whose recorded source folder is `folder`: names follow the git remote, so they prove nothing."""
    want = real(folder)
    for db in sorted(_store().glob("*.db")):
        try:
            row = read(db, "SELECT value FROM meta WHERE key='source_root'")
        except sqlite3.Error:
            continue
        if row and row[0][0] and real(row[0][0]) == want:
            return db
    return None


def held(folder: Path) -> tuple:
    """(repo id, {path: time stamp}) of the index of `folder`; ("", {}) when there is none."""
    db = db_of(folder)
    if db is None:
        return "", {}
    repo_id = read(db, "SELECT value FROM meta WHERE key='repo'")[0][0]
    try:
        return repo_id, dict(read(db, "SELECT path, mtime_ns FROM files"))
    except sqlite3.DatabaseError as exc:
        if isinstance(exc, sqlite3.OperationalError):  # busy, not damaged
            raise
        raise Damaged(str(exc), repo_id) from exc


def _delete(repo_id: str) -> None:
    plat.run(["jcodemunch-mcp", "delete-index", repo_id], timeout=120, stdin_devnull=True)


def drop(folder: Path) -> None:
    """Delete the index of `folder`, if it has one."""
    db = db_of(folder)
    if db is not None:
        _delete(read(db, "SELECT value FROM meta WHERE key='repo'")[0][0])


def _sound(db: Path) -> bool:
    """Can this index be read, every page of it? One that is only busy counts as sound."""
    try:
        return bool(read(db, "SELECT 1 FROM meta WHERE key='source_root'")) and read(db, "PRAGMA quick_check(1)") == [("ok",)]
    except sqlite3.OperationalError as exc:
        return "no such table" not in str(exc)
    except sqlite3.DatabaseError:
        return False


def discard(repo_id: str) -> bool:
    """Delete an index that nobody can read any more; False when it can be read after all."""
    if _sound(_store() / f"{repo_id.replace('/', '-')}.db"):
        return False
    _delete(repo_id)
    return True


def _stat(path: Path) -> tuple:
    try:
        st = path.stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None, 0


def _batch(todo: list, disk: dict, most: int) -> list:
    size = 0
    for i, f in enumerate(todo[:most]):
        size += disk[f][1]
        if size > BATCH_BYTES and i:
            return todo[:i]
    return todo[:most]


def _index(base: Path, files: int, env: dict, paths: "list | None" = None) -> None:
    """One `index` run over `paths`, or over everything. An existing index keeps its name; a new one is named after its folder,
    because two clones of one repository would claim the same name."""
    need = int(MB + MB_PER_FILE * files)
    with tempfile.TemporaryDirectory(prefix="claude-index-") as tmp:
        cmd = ["jcodemunch-mcp", "index", "--no-ai-summaries", *([] if db_of(base) else ["--identity-mode", "local"])]
        if paths is not None:
            listing = Path(tmp) / "paths"
            listing.write_text("\n".join(paths) + "\n", encoding="utf-8")
            cmd += ["--paths-from", str(listing)]
        for again in (True, False):
            try:
                out = engine("jcodemunch", [*cmd, str(base)], env, need, BATCH_TIMEOUT_S * (1 if paths else 6))
            except Failed as exc:
                if paths and "No source files found" in str(exc):
                    return  # there is no index yet, and it takes none of these
                if re.search(r"sqlite_corrupt|malformed|not a database", str(exc)):
                    raise Damaged(str(exc), "".join(re.findall(r"unloadable_index \S+ (\S+?):", str(exc))[:1]) or held(base)[0]) from exc
                if not again or "trusted_folders" not in str(exc):
                    raise
            else:
                if db_of(base) is None:  # so it was with an empty file that a server had opened before the builder
                    raise Damaged("the engine reports success, and no index holds this folder", "".join(re.findall(r'"repo": "([^"]+)"', out)[:1]))
                return
            _trust(base, env)


def _trust(folder: Path, env: dict) -> None:
    """The engine refuses folders outside a list. A repository he works in belongs on it, wherever it lies."""
    rows = json.loads(plat.run(["jcodemunch-mcp", "config", "--json"], timeout=60, env=env, stdin_devnull=True).stdout)
    known = next((r["value"] for r in rows if r.get("key") == "trusted_folders"), [])
    plat.run(["jcodemunch-mcp", "config", "set", "trusted_folders", json.dumps([*known, str(folder)])], timeout=60, env=env, stdin_devnull=True)


def build(root: Path, folder: str, files: list, old: dict, save) -> None:
    """Bring the index of `folder` ("" is the whole repository) up to date; `save(record)` after every batch."""
    base, commit = root / folder, cov.head(root)
    want = {f[len(folder) + 1:] if folder else f for f in files}
    version = plat.run(["jcodemunch-mcp", "--version"], timeout=60, stdin_devnull=True).stdout.strip()
    if not version:
        raise Failed("jcodemunch-mcp does not start")
    db = db_of(base)
    if db and old.get("built_at", 0) < time.time() - time.monotonic() and not _sound(db):  # once after each start of the machine
        raise Damaged("pages of it are damaged", read(db, "SELECT value FROM meta WHERE key='repo'")[0][0])
    env = server_env("jcodemunch", JCODEMUNCH_PROVIDER_BUDGET_SECONDS="600")  # over its budget the engine reads every file again
    new = not held(base)[1]
    reader = version if new else old.get("engine")  # the version that read what is in the index
    marks = {} if new or reader != version else notes(root, folder)
    refused, same = marks.get("refused") or {}, marks.get("same") or {}

    def look() -> tuple:
        """(to do, {path: (stamp, size)}) after storing what the index holds now."""
        repo_id, have = held(base)
        disk = {f: _stat(base / f) for f in {*want, *have}}
        todo = []
        for f, (now, _size) in disk.items():
            if now is None:
                due = f in have
            elif f not in have:
                due = refused.get(f) != now
            else:  # code that git no longer lists is ignored by now, and the engine takes it out
                due = same.get(f) != now and (now != have[f] or (f not in want and bool(shards.code_files({f: True}))))
            if due:
                todo.append(f)
        there = [f for f in want if disk[f][0] is not None]
        note(root, folder, refused=refused, same=same)
        save({"repo_id": repo_id, "on_disk": len(there), "indexed": sum(f in have for f in there), "engine": reader,
              "refused": sum(f not in have and refused.get(f) == disk[f][0] for f in there), "built_at": int(time.time()),
              "head": old.get("head", "") if todo or reader != version else commit})
        return sorted(todo), disk

    todo, disk = look()
    if reader != version:  # a new parser: a path list does not finish that; without one the engine keeps the AI summaries
        _index(base, len(want), env)
        reader = version
        todo, disk = look()
    most, bad = BATCH, []
    for _ in range(ROUNDS):
        left, bad = todo, []
        while left:
            batch = _batch(left, disk, most)
            try:
                _index(base, len(want), env, batch)
            except Damaged:
                raise
            except Failed:
                if len(batch) > SMALL:
                    most = max(SMALL, len(batch) // 10)
                    continue
                if bad:
                    raise  # two small batches one after the other: it is not the files
                bad, left = batch, left[len(batch):]
                continue
            most, have = min(BATCH, most * 3), held(base)[1]
            for f in (*batch, *bad):  # tried, and the index still does not say what the disk says
                now = disk[f][0]
                if now is not None and have.get(f) != now:
                    (same if f in have else refused)[f] = now
            left, bad = left[len(batch):], []
            todo, now_disk = look()
            disk = {**disk, **now_disk}
        if bad or not todo:
            break
    if bad:
        raise Failed(f"the engine fails on {', '.join(bad[:3])}")
