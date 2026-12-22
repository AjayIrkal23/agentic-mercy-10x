#!/usr/bin/env python3
"""session-start.py: SessionStart facts, one short block.

  coverage   how much of this repository the code index holds, with the ids its tools take (`lib/coverage.line`)
  mode       a model rule or an effort he set for this session or repository (`lib/model_intent`); `/clear` and `/branch` take it along (`lib/model_carry`)
  problem    what the daily self-check or the memory guard could not settle alone (`lib/session_notices`)
  packages   known holes in what this repository installs, once per weekly scan (`installer/osv.py`)
  last time  where the previous session in this repository ended (`session-breadcrumb.py`)
  open work  the unfinished items of a task list, after a compaction (`lib/task_items`)

Of the third and the fourth he sees a sentence himself (`systemMessage`): Claude keeps what it is told here to itself, and each is said only once. So a `-p` run,
which nobody reads, leaves them for the next session. A resumed session has all of it in its transcript already, so it gets nothing.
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
    from lib import model_lines, model_state
    sid = str(payload.get("session_id") or "")
    mode, stored = model_state.active(sid, str(payload.get("cwd") or "")), model_state.session(sid)
    his = stored.get("effort") or {}
    level = his.get("level") not in (None, "usual") and model_lines.describe_effort(his["level"], his.get("until"))
    return " ".join(filter(None, (mode and model_lines.describe(mode), level, model_lines.describe_levels(stored.get("levels")))))


def _problem(_payload: dict) -> tuple:
    from lib import session_notices
    said = zip(session_notices.daily_run(), session_notices.memory_guard())
    return tuple("\n".join(filter(None, lines)) for lines in said)


def _packages(payload: dict) -> tuple:
    from lib import gate_state, platform as plat, repo_context
    root = str(repo_context.git_root(payload.get("cwd") or "."))
    scan = json.loads((plat.state_dir() / "osv.json").read_text(encoding="utf-8")).get(root) or {}
    new = scan.get("line") and gate_state.first_time("osv", "said", f"{root} {scan['at']}")
    return (scan["line"], f'{scan["line"]} Say "update them" and Claude does it.') if new else ("", "")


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
    from lib import limit_resume
    news = () if limit_resume.session_kind() == "print" else (_problem, _packages)
    parts = (_coverage, _mode, _open_work) if source == "compact" else (_coverage, _mode, *news, _last_time)
    lines, shown = [], []
    for part in parts:
        try:
            said = part(payload)
        except Exception:  # noqa: BLE001 - one missing source costs its own line
            continue
        line, for_him = said if isinstance(said, tuple) else (said, "")
        lines.append(line[:LONGEST])
        shown.append(for_him)
    answer = {"additionalContext": "\n".join(filter(None, lines)), "systemMessage": "\n".join(filter(None, shown))}
    if any(answer.values()):
        print(json.dumps({k: v for k, v in answer.items() if v}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
