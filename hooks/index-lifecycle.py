#!/usr/bin/env python3
"""index-lifecycle.py: keeps the indexes of the repository he works in up to date, without a daemon and without waiting.

  session-start   note the folder, start the worker
  post-write      note the changed file; start the worker when many changes wait, when no worker was ever here or the part of a large
                  repository has no index yet, when a git command moved the commit, and now and then for a session that runs in
                  another folder. Tells the main conversation two things once: an index was finished, a folder note is far too long
  flush           end of a turn: start the worker when changes wait, the last run did not finish or the commit moved in another
                  terminal, and the last start is a while ago
  session-end     the same without the pause
  reprobe --root R [--path P]   the same start from the mod, from codefind and from jcodemunch_launcher.py
  build --root R  the worker itself (lib/index_build.py)

A few changed files need no run for the symbol index: its server reads up to 50 of them before it answers (jcodemunch_launcher.py).
Never indexed: `$HOME`, `~/.claude`, `~/.codex`, copies of this package, throwaway repositories in the temporary folder, and linked
worktrees, which live for hours and would each cost a full index; `coverage.line` points them to the index of the main checkout.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import coverage as cov  # noqa: E402
from lib import platform as plat  # noqa: E402
from lib import shards  # noqa: E402
from lib.mcp_ids import project_root  # noqa: E402

FLUSH_EVERY_S = 600
ASK_EVERY_S = 300
SCRATCH = {Path(p).resolve() for p in (tempfile.gettempdir(), "/tmp", "/var/tmp")}  # noqa: S108 - only compared


def repository(path) -> "Path | None":
    root = project_root(path or ".")
    if root is None or SCRATCH.intersection(root.parents) or cov.main_checkout(root):
        return None
    return root


def change(root: Path, path: "str | None" = None, edited: bool = False, ask: bool = False) -> dict:
    """Write what happened into the repository's state; returns the state."""
    now = time.time()
    rel = shards.relative(root, path) if path else None

    def put(state):
        state["repo_root"], state["repo_key"] = str(root), cov.rc.repo_key(root)
        if rel:
            touched = {**(state.get("touched") or {}), rel: now}
            state["touched"] = dict(sorted(touched.items(), key=lambda kv: kv[1])[-40:])
            if edited:
                others = [e for e in (state.get("journal") or {}).get("entries") or [] if e.get("path") != rel]
                state["journal"] = {"entries": [*others, {"path": rel, "ts": now}]}
        if ask:
            state["asked"] = now
        return state
    return plat.locked_update(cov.state_path(root), put)


def start(root: Path, path: "str | None" = None) -> None:
    change(root, path, ask=True)
    if not os.environ.get("CLAUDE_HOOK_DOCTOR"):  # the doctor fires every hook once and must not build anything
        # Not in his folder: Windows would not let him move or delete it meanwhile.
        plat.spawn_detached([plat.python_exe(), str(Path(__file__).resolve()), "build", "--root", str(root)], cwd=str(HOOKS))


def _symbols(state: dict) -> dict:
    return (state.get("coverage") or {}).get("jcodemunch") or {}


def _new_index(session: str, state: dict, rel: "str | None") -> str:
    """One sentence with the id of the index that holds `rel`, once per session, when it was finished after the session's start."""
    from lib import gate_state
    units = _symbols(state).get("units") or {}
    unit = shards.unit_of(rel, units) if rel is not None else None
    record = units.get(unit) or {}
    done = record.get("indexed", 0) + record.get("refused", 0) >= record.get("on_disk", 1)
    if not (record.get("repo_id") and done and gate_state.first_time(session, "index-part", record["repo_id"])):
        return ""
    return f'{unit or "This repository"} has a symbol index now: jcodemunch repo="{record["repo_id"]}", {record["indexed"]:,} files.'


def after_write(payload: dict) -> str:
    tool, args, session = str(payload.get("tool_name") or ""), payload.get("tool_input") or {}, str(payload.get("session_id") or "")
    if tool.lower() == "bash" or tool.lower().endswith("shell"):  # the dispatcher lets only git commands through that move the commit
        root = repository(payload.get("cwd"))
        if root:
            start(root)
        return ""
    file = args.get("file_path") or args.get("notebook_path")
    root = repository(Path(file).parent) if file else None
    if root is None:
        return ""
    state, rel = change(root, file, edited=True), shards.relative(root, file)
    since, waiting = time.time() - state.get("asked", 0), len((state.get("journal") or {}).get("entries") or [])
    due = waiting > cov.SELF_REFRESH_MAX or "unfinished" not in state or shards.unindexed(_symbols(state), rel)
    if since > ASK_EVERY_S and due or since > FLUSH_EVERY_S and repository(payload.get("cwd")) != root:  # no turn ends in this folder
        start(root)
    if payload.get("agent_id"):  # it hears of an index when it starts, and a note that is too long is no work of its own
        return ""
    from lib import dox, gate_state
    note = dox.long_note(root, Path(file).resolve())
    if note and not gate_state.first_time(session, "long-note", str(root)):
        note = ""
    return "\n".join(s for s in (_new_index(session, state, rel), note) if s)


def main() -> int:
    mode, *rest = sys.argv[1:] or ["session-start"]
    if mode in ("build", "reprobe"):
        named = dict(zip(rest[::2], rest[1::2]))
        root = repository(named.get("--root"))
        if root and mode == "reprobe":
            start(root, named.get("--path"))
        elif root:
            from lib import index_build, safe_git
            os.environ.update(safe_git.env(root))  # for every git and every engine that this process starts
            index_build.work(root)
        return 0
    payload = json.load(sys.stdin)
    if mode == "post-write":
        said = after_write(payload)
        if said:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": said}}))
        return 0
    root = repository(payload.get("cwd"))
    if root is None:
        return 0
    state = cov._state(root)
    since = time.time() - state.get("asked", 0)
    if mode == "session-start":
        for unit in _symbols(state).get("units") or {}:  # the session is told about these at its start
            _new_index(str(payload.get("session_id") or ""), state, unit)
        state, here = change(root, payload.get("cwd")), shards.relative(root, payload.get("cwd"))
        fresh = (cov.coverage(root).get("jcodemunch") or {}).get("fresh")
        if not fresh or since > ASK_EVERY_S or shards.unindexed(_symbols(state), here):  # headless runs start by the dozen
            start(root)
    elif mode == "session-end" or since > FLUSH_EVERY_S:
        behind = any(not part["fresh"] for name, part in cov.coverage(root).items() if name in ("jcodemunch", "jdocmunch"))
        if behind or state.get("unfinished") or (state.get("journal") or {}).get("entries"):
            start(root)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - an index is a help, never a reason to stop work
        print(f"index-lifecycle: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(0)
