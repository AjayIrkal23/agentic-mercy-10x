#!/usr/bin/env python3
"""session-start.py: SessionStart facts, one short block.

  coverage   how much of this repository the code index holds, with the ids its tools take (`lib/coverage.line`)
  mode       a model rule or an effort he set for this session or repository (`lib/model_intent`); `/clear` and `/branch` take it along (`lib/model_carry`)
  problem    what the daily self-check or the memory guard could not settle alone (`lib/session_notices`)
  packages   known holes in what this repository installs, once per weekly scan (`installer/osv.py`)
  last time  where the previous session in this repository ended (`session-breadcrumb.py`)
  open work  the unfinished items of a task list, after a compaction (`lib/task_items`)

A resumed session has all of it in its transcript already, so it gets nothing.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

LONGEST = 700


def _coverage(payload: dict) -> str:
    from lib import coverage, repo_context
    root = repo_context.git_root(payload.get("cwd") or ".")
    return coverage.line(str(root)) if root else ""


def _mode(payload: dict) -> str:
    from lib import model_intent, model_state
    sid = str(payload.get("session_id") or "")
    mode, level = model_intent.active(sid, str(payload.get("cwd") or "")), model_state.effort(sid)
    return " ".join(filter(None, (mode and model_intent.describe(mode), level and level != "usual" and model_intent.describe_effort(level))))


def _problem(_payload: dict) -> str:
    from lib import session_notices
    return "\n".join(line for line in (session_notices.selfheal_line(), session_notices.memwatch_line()) if line)


def _packages(payload: dict) -> str:
    from lib import gate_state, platform as plat, repo_context
    root = str(repo_context.git_root(payload.get("cwd") or "."))
    scan = json.loads((plat.state_dir() / "osv.json").read_text(encoding="utf-8")).get(root) or {}
    return scan["line"] if scan.get("line") and gate_state.first_time("osv", "said", f"{root} {scan['at']}") else ""


def _last_time(payload: dict) -> str:
    from lib import breadcrumb
    return breadcrumb.line(payload.get("cwd") or ".", str(payload.get("session_id") or ""))


def _open_work(payload: dict) -> str:
    from lib import task_items
    return task_items.line(str(payload.get("session_id") or ""))


def main() -> int:
    payload = json.load(sys.stdin)
    source = payload.get("source") or "startup"
    try:
        from lib import model_carry
        model_carry.follow(str(payload.get("session_id") or ""), payload.get("cwd"), source)
    except Exception as exc:  # noqa: BLE001 - then he has to say it again
        print(f"session-start: {type(exc).__name__}: {exc}", file=sys.stderr)
    if source == "resume":
        return 0
    if source == "compact":
        from lib import gate_state
        gate_state.save(str(payload.get("session_id") or ""), "shell-write", {})  # what shell-write-gate.py said has left the context
    parts = (_coverage, _mode, _open_work) if source == "compact" else (_coverage, _mode, _problem, _packages, _last_time)
    lines = []
    for part in parts:
        try:
            lines.append(part(payload)[:LONGEST])
        except Exception:  # noqa: BLE001 - one missing source costs its own line
            continue
    text = "\n".join(line for line in lines if line)
    if text:
        print(json.dumps({"additionalContext": text}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
