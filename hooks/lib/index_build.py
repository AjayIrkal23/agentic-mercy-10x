"""index_build.py: the background worker that brings the indexes of one repository up to date. Started by index-lifecycle.py.

It compares what each index holds with what is on disk, so it needs no history: a kill, a reboot, a branch switch or a lost event
only means more to do next time. One worker per repository and one heavy step per machine, both by file locks that the system
frees when the process dies. A step is ended when it makes no progress, never the build. Low memory ends the run; `unfinished` in
the state makes the next event start it again. An index that its engine cannot read any more is deleted and built again, once a day.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import time
from pathlib import Path

from . import coverage as cov
from . import hook_telemetry as tel
from . import index_docs, index_summaries, index_symbols, shards, tool_env
from . import platform as plat
from .index_run import Damaged, Failed, Stop, lock, step_aside

RETRY_S = 1800  # after a failure
FORGET_AFTER_S = 7 * 86400
_TROUBLE = (Failed, OSError, sqlite3.Error, ValueError, KeyError, TypeError)
_ENGINES = {"jcodemunch": index_symbols, "jdocmunch": index_docs}


def _part(root: Path, name: str, files: list, limits: tuple, touched: dict, left_out: int = 0) -> None:
    """One engine over its files: choose the units, remove the others, bring the chosen ones up to date."""
    engine = _ENGINES[name]
    known = dict(((cov._state(root).get("coverage") or {}).get(name) or {}).get("units") or {})
    plan = shards.units(files, *limits, known=known)
    chosen = shards.active(plan, touched, known, lambda: shards.recent(root))
    keep = {u: r for u, r in known.items() if u in chosen}
    cov.save(root, name, {"on_disk": len(files), "left_out": left_out, "units": keep})
    # The whole repository first: while it has an index, the engine refuses one for a folder of it. An earlier version may have
    # left one that the state does not know.
    for unit in {**({} if "" in plan else {"": 0}), **known}:
        if unit not in chosen:
            engine.drop(root / unit)
    for unit in chosen:
        def save(record, unit=unit):
            keep[unit] = dict(record)
            cov.save(root, name, {"on_disk": record["on_disk"] if not unit else len(files), "left_out": left_out, "units": keep})
        old, own, start = known.get(unit) or {}, [f for f in files if not unit or f.startswith(unit + "/")], time.time()
        try:
            engine.build(root, unit, own, old, save)
        except Damaged as exc:
            repo_id = exc.repo_id or old.get("repo_id")
            if not repo_id or not _once_a_day(root, f"{name} {unit}") or not engine.discard(repo_id):
                raise
            _record(root, name, start, f"{repo_id} could not be read ({exc}); deleted and built again", len(own))
            engine.build(root, unit, own, {}, save)


def _once_a_day(root: Path, what: str) -> bool:
    """An index that comes out damaged every time would be built all day long."""
    now = time.time()
    if now - (cov._state(root).get("rebuilt") or {}).get(what, 0) < 86400:
        return False
    plat.locked_update(cov.state_path(root), lambda s: {**s, "rebuilt": {**(s.get("rebuilt") or {}), what: int(now)}})
    return True


def _record(root: Path, step: str, start: float, result: str, files: int) -> None:
    tel.record("index-lifecycle", "build", surface=step, result=result[:400], key=cov.rc.repo_key(root),
               seconds=round(time.time() - start, 1), files=files)


def update(root: Path) -> dict:
    """One pass over everything. {engine: "ok" | "later: why" | "failed: why"}."""
    state = cov._state(root)
    files = shards.listed(root)
    if files is None:
        _record(root, "git", time.time(), "git cannot list the files of this folder", 0)
        return {}
    code, docs, touched = shards.code_files(files), shards.doc_files(files), state.get("touched") or {}
    graph = (state.get("coverage") or {}).get("graphify") or {}
    if graph and len(code) > shards.GRAPH_MAX:
        cov.save(root, "graphify", {})  # it outgrew the graph, and nobody updates the old one
    steps = {
        "jcodemunch": ("jcodemunch-mcp", code, lambda: _part(root, "jcodemunch", code, (shards.WHOLE_MAX, shards.UNIT_MAX), touched, shards.left_out(files))),
        "jdocmunch": ("jdocmunch-mcp", docs, lambda: _part(root, "jdocmunch", docs, (shards.DOCS_MAX, shards.DOCS_MAX), touched)),
        "graphify": ("graphify", code if len(code) <= shards.GRAPH_MAX else [], lambda: index_docs.graph(root, code, graph)),
    }
    out, failed = {}, dict(state.get("failed") or {})

    def note(unfinished: bool) -> None:
        plat.locked_update(cov.state_path(root), lambda s: {**s, "failed": failed, "unfinished": unfinished})
    note(True)  # stays when this process is killed
    for name, (exe, has, run) in steps.items():
        if not has or not shutil.which(exe):
            continue
        if time.time() - failed.get(name, {}).get("at", 0) < RETRY_S:
            out[name] = "later: failed a short while ago"
            continue
        start = time.time()
        try:
            run()
            out[name] = "ok"
            failed.pop(name, None)
        except Stop as exc:
            out[name] = f"later: {exc}"
        except _TROUBLE as exc:
            out[name] = f"failed: {exc}"
            failed[name] = {"at": int(time.time()), "error": str(exc)[-400:]}
        _record(root, name, start, out[name], len(has))
    note(any(v != "ok" for v in out.values()))
    return out


def summaries(root: Path, stop) -> None:
    for folder, unit in cov.coverage(root).get("jcodemunch", {}).get("units", {}).items():
        start = time.time()
        try:
            said = index_summaries.run(root, folder, stop)
        except Stop as exc:
            said = f"later: {exc}"
        except _TROUBLE as exc:
            said = f"failed: {exc}"
        if said:
            _record(root, "summaries", start, said, unit.get("indexed", 0))


def forget_deleted() -> None:
    """The indexes and the state of a repository go a week after its last use when its folder is gone. When the folder above is
    missing too, it may be a disk that is not mounted."""
    folder = cov.state_path("x").parent
    for file in folder.glob("*.json"):
        try:
            state = json.loads(file.read_text(encoding="utf-8"))
            root = Path(state["repo_root"])
            if root.exists() or not root.parent.is_dir() or time.time() - file.stat().st_mtime < FORGET_AFTER_S:
                continue
            for name, engine in _ENGINES.items():
                for unit in ((state.get("coverage") or {}).get(name) or {}).get("units") or {}:
                    engine.drop(root / unit)
            for left in [p for p in folder.iterdir() if p.name.startswith(f"{file.stem}.")]:
                left.unlink()
        except _TROUBLE:
            continue


def work(root: Path) -> None:
    """Passes until nothing new was asked for meanwhile. Returns at once when another worker has this repository."""
    step_aside()
    tool_env.complete_path()
    with lock(cov.state_path(root).with_suffix(".lock")) as mine:
        while mine:
            start = time.time()
            done = update(root)
            if done.get("jcodemunch", "ok") != "ok":
                return  # the noted edits keep waiting

            def taken(state, start=start):
                waiting = (state.get("journal") or {}).get("entries") or []
                state["journal"] = {"entries": [e for e in waiting if e.get("ts", 0) > start]}
                return state
            plat.locked_update(cov.state_path(root), taken)
            if any(v != "ok" for v in done.values()):
                return

            def asked(start=start) -> bool:
                return cov._state(root).get("asked", 0) > start
            forget_deleted()
            summaries(root, asked)
            if not asked():
                return
