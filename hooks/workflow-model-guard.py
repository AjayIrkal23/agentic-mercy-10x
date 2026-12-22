#!/usr/bin/env python3
"""workflow-model-guard.py: PreToolUse on Workflow. The model rules for workflow agents in a session without the mercy mod.

With the mod there is nothing to do here: its `agent.spawn` hook sees every workflow agent. It says so by setting
MERCY_MODEL_ROUTER to the session id. Without it, this hook puts the same rules into the script
(lib/workflow_script.wrap), into the saved workflows that the script starts by name, and again into a script that was changed
for an earlier run. A saved workflow is handed over as an inline script, its file stays as it is.
A failed attempt is not known here: a workflow states `model: 'opus'` on its own fix rounds.

Unchanged: a resumed run (its journal belongs to the original script), a script that starts no agent, one whose `meta` block
has no clear end, and everything on an error.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import model_mode, workflow_script  # noqa: E402
from lib import platform as plat  # noqa: E402

_spec = importlib.util.spec_from_file_location("opus_guard", HOOKS / "opus-guard.py")
_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_guard)


def saved_script(call: dict, cwd: str) -> str | None:
    """The text of a saved workflow named by `scriptPath` or `name`, or None."""
    if call.get("scriptPath"):
        places = [Path(cwd or ".") / str(call["scriptPath"])]
    else:
        places = [root / "workflows" / f"{call.get('name')}.js" for root in (Path(cwd or ".") / ".claude", plat.claude_dir())]
    return next((p.read_text(encoding="utf-8") for p in places if p.is_file()), None)


NOTHING = {"of": None, "level": None, "pin": None, "said": ()}


def config(policy: dict, known: dict, levels: dict = NOTHING, mine: bool = False) -> dict:
    """What the wrapper needs: the role of every agent type, and the answer for every case an agent can meet. A script may take the
    types from a file at run time, so all of them are there. `levels`: what he set about effort (opus-guard.py). `mine`: the lead wrote the script."""
    answers, said = {k: v for k, v in known.items() if k not in ("task", "said")}, known.get("said") or ()
    kinds = {*((known.get("mode") or {}).get("parts") or {}), *(levels["of"] or {})} - {*policy["roles"].values(), "*", "critical"}
    table, his = {}, {}
    for key in sorted({*policy["roles"].values(), "default", "", *kinds}):  # "": a type that the policy does not list
        role, kind = (model_mode.role_of(policy, key), key) if key in kinds else (key or "default", "")
        for words in (None, "critical"):
            mark = "!" if words else ""
            his[f"{key}|{mark}"] = model_mode.his_level(levels["of"], levels["level"], role, kind, bool(words))
            for asked in ("", *model_mode.MODES):
                got = model_mode.choose(policy, role, words=words, asked=asked or None, listed=kind in policy["roles"] if kind else bool(key), kind=kind, **answers)
                table[f"{key}|{asked}|{mark}"] = f"{got['model'] or ''}/{got['effort'] or ''}"
    return {"roles": policy["roles"], "types": sorted(kinds), "table": table, "his": his, "said": list(levels["said"]), "pin": levels["pin"], "mine": mine,
            "named": {m: model_mode.choose(policy, "default", asked=m, said=said, **answers)["model"] for m in said}, "least": model_mode.least_effort(policy, known["tier"]), "critical": policy["critical"], "task": bool(known.get("task"))}


def workflow(payload: dict) -> dict:
    call, sid, cwd = payload.get("tool_input") or {}, str(payload.get("session_id") or ""), str(payload.get("cwd") or "")
    if call.get("resumeFromRunId") or (sid and os.environ.get("MERCY_MODEL_ROUTER") == sid):
        return {}
    script = call.get("script") or saved_script(call, cwd)
    if not isinstance(script, str):
        return {}
    known = _guard.facts(sid, cwd)
    cfg = config(model_mode.load_policy(), known, _guard.levels(payload), mine=bool(call.get("script")) or workflow_script.is_mine(script))
    wrapped = workflow_script.wrap(script, cfg, lambda name: saved_script({"name": name}, cwd))
    if wrapped in (None, script):
        return {}
    _guard.log(sid, "asked", tool_use_id=payload.get("tool_use_id"), agent=f"workflow:{call.get('name') or 'inline'}",
               tier=known["tier"], usage_guard=known["usage"], mode=(known["mode"] or {}).get("scope"))
    changed = {k: v for k, v in call.items() if k not in ("name", "scriptPath")}
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                   "updatedInput": {**changed, "script": wrapped}}}


def main() -> int:
    answer: dict = {}
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") == "Workflow":
            answer = workflow(payload)
    except Exception as exc:  # noqa: BLE001 - the script then runs as it was written
        print(f"workflow-model-guard: {type(exc).__name__}: {exc}", file=sys.stderr)
        answer = {}
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
