#!/usr/bin/env python3
"""opus-guard.py: gives each subagent its model and effort, and writes down which model really answered.

PreToolUse on Agent: asks lib/model_mode.decide(), sets `model`, `effort` (model_mode.effort()) and the `[model]` at the start of the title. A fork keeps its
parent's model, and an agent type of a project or a plugin that the policy does not list keeps its own file's unless something speaks against it. It speaks
only when the call asked for another model or level.
PreToolUse on a shell command with scripts/model-mode.py: only the lead stores what he said, and an answer of his to a question counts like a prompt.
SubagentStop: tells lib/spawn_ledger how the run ended.

Log: hooks/.telemetry/<sid>.model-routing.jsonl, one row `asked` per spawn and one row `answered` per finished agent, joined by
`tool_use_id`. `answered` holds the model and effort that Claude Code reports, not the ones that were asked for.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import model_mode, model_state, plan_tier, spawn_ledger, usage_guard  # noqa: E402
from lib import platform as plat  # noqa: E402

LABEL = re.compile(r"^\s*\[(?:haiku|sonnet|opus|fable)[^\]]*\]\s*", re.I)


def log(sid: str, event: str, **fields) -> None:
    """One row of the routing log. Never raises."""
    if not sid or os.environ.get("CLAUDE_HOOK_DOCTOR"):
        return
    try:
        folder = Path(os.environ.get("CLAUDE_HOOK_TELEMETRY_DIR") or HOOKS / ".telemetry")
        folder.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in sid)
        row = {"ts": round(time.time(), 3), "event": event, **fields}
        plat.append_line(folder / f"{safe}.model-routing.jsonl", (json.dumps(row) + "\n").encode())
    except Exception:  # noqa: BLE001 - a full disk is no reason to stop a spawn
        pass


def facts(sid: str, cwd: object) -> dict:
    """What decide() needs to know about this session: plan, his mode, what he named in this task, the usage windows, whether his task is critical."""
    name = "".join(c if c.isalnum() or c in "-_" else "_" for c in sid)[:120]  # written by prompt_hook.py
    task = model_state.load(model_state.state_dir() / f"{name}.turn.json").get("task")
    return {"tier": plan_tier.read()["tier"], "mode": model_state.active(sid, cwd), "usage": bool(usage_guard.state()["active"]),
            "said": tuple((model_state.session(sid).get("named") or {}).get("models") or ()), "task": task.get("critical") if isinstance(task, dict) else None}


def levels(payload: dict) -> dict:
    """What he set about effort: `of` for parts of the work, `level` for everything, `pin` of this project, `said`: named in this task and left to the lead.
    `level` is also a `max` with /effort: no settings file can hold that one, so he chose it for now. A lower one is only his default for the main session."""
    stored = model_state.session(str(payload.get("session_id") or ""))
    level = (stored.get("effort") or {}).get("level")
    return {"of": (stored.get("levels") or {}).get("of"), "level": level or ("max" if (payload.get("effort") or {}).get("level") == "max" else None),
            "pin": None if level else model_state.pin_effort(payload.get("cwd")), "said": tuple((stored.get("named") or {}).get("levels") or ())}


def spawn(payload: dict) -> dict:
    call = payload.get("tool_input") or {}
    kind = str(call.get("subagent_type") or "general-purpose")
    if kind == "fork":
        return {}
    sid, title, brief = str(payload.get("session_id") or ""), LABEL.sub("", str(call.get("description") or "")), call.get("prompt")
    policy = model_mode.load_policy()
    known = facts(sid, payload.get("cwd"))
    role = model_mode.role_of(policy, kind)
    failed = spawn_ledger.failed(sid, role, title, brief)
    got = model_mode.decide(policy, agent_type=kind, asked=call.get("model"), title=title, brief=brief, failed=failed, **known)
    set_by_him = levels(payload)
    his = model_mode.his_level(set_by_him["of"], set_by_him["level"], role, kind.lower(), got["critical"])
    least = model_mode.least_effort(policy, known["tier"])
    change = {"effort": model_mode.effort(least, got["effort"], call=call.get("effort"), pin=set_by_him["pin"], his=his, said=set_by_him["said"])}
    if got["model"]:
        change = {"model": got["model"], "description": f"[{model_mode.family(got['model']) or got['model']}] {title}", **change}
    change = {k: v for k, v in change.items() if v}
    log(sid, "asked", tool_use_id=payload.get("tool_use_id"), agent=kind, asked=call.get("model"), model=got["model"],
        effort=change.get("effort"), why=got["why"], tier=known["tier"], usage_guard=known["usage"],
        mode=(known["mode"] or {}).get("scope"))
    if not change:
        return {}
    out = {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": {**call, **change}}
    if got["raised"] or (call.get("model") and call["model"] != got["model"]):
        out["additionalContext"] = f"This agent runs on {got['model']} ({got['why']})."
    elif call.get("effort") and change.get("effort") not in (None, call["effort"]):
        out["additionalContext"] = f"This agent runs at `{change['effort']}` effort{': the owner set it' if his else ', the least on this plan unless the owner names a lower one'}."
    return {"hookSpecificOutput": out}


def storing(payload: dict) -> dict:
    """The lead is about to store what he meant (scripts/model-mode.py). An agent may not, and what he answered to a question since his last prompt is noted first."""
    command = str((payload.get("tool_input") or {}).get("command") or "")
    if not re.search(r"model-mode\.py\W+(?:set|ban|end|clear|haiku|sonnet|opus|fable)\b", command):
        return {}
    if payload.get("agent_id"):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": "Only the main session stores what the owner said about models. Say in your report what you need."}}
    from lib import model_intent, turns
    for said in turns.messages(turns.transcript(payload), 6):
        if not said.answer:
            break
        model_intent.note_answer(str(payload.get("session_id") or ""), payload.get("cwd"), said.text, said.said_before)
    return {}


def main() -> int:
    answer: dict = {}
    try:
        payload = json.load(sys.stdin)
        if payload.get("hook_event_name") == "SubagentStop":
            if payload.get("agent_type"):  # without one it is Claude Code's own summary at a compaction, not an agent's work
                run = spawn_ledger.stopped(payload)
                log(str(payload.get("session_id") or ""), "answered", tool_use_id=run["tool_use_id"], agent_id=run["id"],
                    agent=payload["agent_type"], model=run["model"], effort=run["effort"])
        elif payload.get("tool_name") in ("Agent", "Task"):
            answer = spawn(payload)
        elif payload.get("hook_event_name") == "PreToolUse":
            answer = storing(payload)
    except Exception as exc:  # noqa: BLE001 - without an answer the agent file's own model applies
        print(f"opus-guard: {type(exc).__name__}: {exc}", file=sys.stderr)
        answer = {}
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
