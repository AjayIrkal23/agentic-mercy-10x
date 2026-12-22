#!/usr/bin/env python3
"""finish-check.py report | run: Stop. Is the work that Claude calls finished really finished?

  report  while Claude waits (milliseconds): the task list written in this turn still has open items (`lib/task_items`)
  run     in the background, wakes Claude: the project's own lint, type check, related tests and semgrep on the files this turn changed
          (`lib/turn_checks`), unless they passed after the last change already

No model is asked. Silent on a turn that changed nothing, after "stop", and while agents still work. One block per cause and three per prompt of the
owner; what is still true after that is one line. What no check could look at never blocks: one line says it, once for each reason. `report` shows its line to
him. Claude Code hands the line of a background hook only to Claude, with the next message, so that one says that he has not seen it.

It does not judge the words of the final message. In a replay of 30 days no report contradicted the checks of its turn, and every alarm was false.
"""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import gate_state, platform as plat, task_items, turns  # noqa: E402

MOST_BLOCKS = 3
AT_WORK = frozenset({"subagent", "workflow", "teammate", "cloud session"})
_CLAUSE = (r"(?:(?:ok(?:ay)?|please|just)[,\s]+)?(?:stop(?:\s+(?:now|here|there))?|don['’]?t do anything(?:\s+else)?|do nothing(?:\s+else)?|leave it(?:\s+there)?"
           r"|no more changes|that['’]?s (?:all|it|enough)|skip (?:the )?(?:checks?|tests?|verif(?:y|ication)))")
STOP = re.compile(rf"^\s*{_CLAUSE}(?:\s*[.,;!]+\s*{_CLAUSE})*\s*[.!]*\s*$", re.I)


def at_work(tasks) -> bool:
    """Agents still change files, or a check still runs in the background: the turn is not over."""
    from lib import turn_evidence
    return any(isinstance(t, dict) and (t.get("type") in AT_WORK or bool(turn_evidence.kinds_of(str(t.get("command") or "")))) for t in tasks or [])


def project_checks(session: str, transcript: str, start: str, state: dict, save) -> tuple[list[tuple[str, str]], list[str]]:
    """The failure as a cause named after the check, and the checks that could not run. `owed` is the start of the first turn whose check found no room, because
    another session was checking or memory was low: its files are looked at again at the next Stop. `clean` is the last change of a run without a failure: a
    long build is checked piece by piece, and what failed stays in the next run until it is gone."""
    from lib import spawn_ledger, turn_checks, turn_env, turn_evidence
    since = state.get("owed") or start
    evidence = turn_evidence.collect(turns.tool_rows(transcript, since))
    changed = {path: when for path, when in evidence.written.items() if turn_evidence.CODE.search(path) and when > state.get("clean", "")}
    last = max(changed.values(), default="")
    if not changed or state.get("checked") == last and not state.pop("owed", ""):
        return [], []
    state["checked"] = last
    save()
    began = time.time()
    kind, failure, skipped, ran, notes = turn_checks.run(sorted(changed), since, evidence.passed_after(last), evidence.written)
    if any(why.endswith(turn_env.WAITS) for why in skipped):
        state["owed"] = since
    else:
        state.pop("owed", None)
        if not kind:
            state["clean"] = last
    if kind and any(os.path.exists(p) and os.path.getmtime(p) > began for p in changed):
        return [], []  # somebody is working on these files again; the next Stop looks at the result
    if kind or ran and not skipped:
        spawn_ledger.check(session, not kind, failure)
    if kind == "test" and evidence.weakened:
        failure += f"\nExisting tests that lost assertions in this turn: {', '.join(evidence.weakened[:3])}."
    return ([(kind, failure)] if kind else []), [*skipped, *notes]


def answer(causes: list[tuple[str, str]], skipped: list[str], state: dict, elsewhere: int) -> tuple[str, str]:
    """(why Claude goes on, the line to say instead). `elsewhere`: blocks that the other mode already used for this prompt."""
    block, notes = [], []
    for cause, text in causes:
        if cause in state["causes"] or len(state["causes"]) + len(block) + elsewhere >= MOST_BLOCKS:
            notes.append(text.split("\n", 1)[0].partition(", the last lines")[0].rstrip(".:")[:300] + ".")
        else:
            block.append((cause, text))
    if block:
        state["causes"] += [cause for cause, _ in block]
        return "\n\n".join(text for _, text in block), ""
    said = []
    if notes and not state.get("told"):
        state["told"] = True
        said.append("Not finished: " + " ".join(notes))
    new = []
    for text in skipped:  # "reason (details)": once for a session and reason, and what does not fit into the line stays for the next one
        reason = text.partition(" (")[0]
        if reason not in state["skipped"] and len("; ".join([*new, text])) < 700:
            state["skipped"].append(reason)
            new.append(text)
    if new:
        said.append("Not checked: " + "; ".join(new) + ".")
    return "", " ".join(said)


def in_the_background() -> None:
    """Low priority, and an end together with Claude Code, however that one ends. A check that is running then ends with this process."""
    if hasattr(os, "nice"):
        os.nice(10)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    parent = os.getppid()

    def watch() -> None:
        while os.getppid() == parent and plat.pid_alive(parent):
            time.sleep(1)
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main() -> int:
    mode, payload = (sys.argv[1:] or ["report"])[0], json.load(sys.stdin)
    session, transcript = str(payload.get("session_id") or ""), str(payload.get("transcript_path") or "")
    open_items = task_items.line(session) if mode == "report" else ""
    if os.environ.get("CLAUDE_HOOK_DOCTOR") or mode == "report" and not open_items or at_work(payload.get("background_tasks")):
        return 0
    start, said = turns.current_turn(transcript)
    if not start or STOP.match(said[-1]):
        return 0
    name, other = ("finish-run", "finish-check") if mode == "run" else ("finish-check", "finish-run")  # both run at one Stop: a file each
    state = gate_state.load(session, name)
    if state.get("prompt") != start:
        state = {"prompt": start, "causes": [], "skipped": state.get("skipped") or [], **({"owed": state["owed"]} if state.get("owed") else {})}
    before = json.dumps(state)
    if mode == "run":
        in_the_background()
        causes, skipped = project_checks(session, transcript, start, state, lambda: gate_state.save(session, name, state))
    elif not task_items.written_since(session, start):
        return 0  # the list belongs to an earlier task
    else:
        causes, skipped = [("items", f"{open_items}\nAn item is settled when its status is `done`, or `blocked` with the reason in `note`.")], []
    used = gate_state.load(session, other)
    reason, line = answer(causes, skipped, state, len(used.get("causes") or []) if used.get("prompt") == start else 0)
    if json.dumps(state) != before:
        gate_state.save(session, name, state)
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))
    elif line:
        print(json.dumps({"additionalContext": f"The finish check of the last turn. {line} The user has not seen this."} if mode == "run" else {"systemMessage": line}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
