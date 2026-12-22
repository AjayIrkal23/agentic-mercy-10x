"""model_lines.py: what the lead is told about a mode or an effort that the owner set. Facts in one or two sentences."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from lib import plan_tier
from lib.model_mode import MODES

_WORK = {"*": "everything else", "critical": "the hard part", "impl": "building", "default": "other work", "explore": "looking around", "design": "design", "plan": "planning",
         "debug": "finding bugs", "audit": "audits", "review": "reviews", "verify": "verifying"}
_LASTS = {"only": "for this session, until he changes it", "project": "in this repository, until he changes it"}


def _work(roles) -> str:
    return " and ".join(_WORK.get(r, r) for r in roles)


def _lasts(until: object, scope: str = "") -> str:
    if until == "task":
        return "for this task"
    return "until five in the morning" if until else _LASTS.get(scope, "for this task" if scope else _LASTS["only"])


def runs_on(model: str) -> str:
    """What an agent really gets when he names `model`: his plan may end below it."""
    return min(model, plan_tier.ceiling(plan_tier.read()["tier"]), key=MODES.index)


def describe(mode: dict | None) -> str:
    """What the lead has to know about a mode (lib/model_state), "" when there is none."""
    if not mode or mode.get("scope") == "off":
        return "Subagent models are chosen automatically again." if mode and mode.get("changed") else ""
    return " ".join(filter(None, (_chosen(mode), _unwanted(mode.get("no") or []))))


def _chosen(mode: dict) -> str:
    lasts = _lasts(mode.get("until"), "only" if mode.get("lasts") else str(mode.get("scope")))
    if mode.get("parts"):
        return f"The owner chose the subagent models {lasts}: {', '.join(f'{runs_on(m)} for {_work([r])}' for r, m in mode['parts'].items())}."
    if mode.get("among"):
        return f"The owner named {' and '.join(mode['among'])} for subagents {lasts}."
    if not mode.get("model"):
        return ""
    runs = runs_on(mode["model"])
    asked = "asked for it" if runs == mode["model"] else f"asked for {mode['model']}, and his plan ends at {runs}"
    level = f" with at least {mode['least']} effort" if mode.get("least") else ""
    main = "" if mode["scope"] == "turn" else ", and the main session keeps its own model"  # "sonnet only, i am low on usage" does not switch that one
    return f"Every subagent runs on {runs}{level} {lasts}: the owner {asked}{main}."


def _unwanted(no: list[dict]) -> str:
    if not no:
        return ""
    what = [f"{b['model']} for {_work(b['roles']) if '*' not in b['roles'] else 'other subagents' if b.get('but') else 'subagents'}"
            f"{' in this task' if b['task'] else ' until five in the morning' if b.get('until') else ''}" for b in no]
    return f"The owner does not want {' or '.join(what)}{'' if all(b['task'] or b.get('until') for b in no) else ', until he changes it'}."


def describe_effort(level: str, until: object = None) -> str:
    if level == "usual":
        return "The owner wants the usual effort again."
    if level == "over":
        return "The effort that the owner set for a task or a day is over: the usual levels again."
    lasts = "for this session" if not until else _lasts("task" if until == "task" else until)
    return (f"The owner asked for {'maximum' if level == 'max' else level} effort {lasts}: every agent that starts from now on runs at `{level}`, with the "
            "mercy mod also the main session and agents that are continued. An agent that is at work already finishes at the level it started with.")


def describe_levels(levels: dict | None) -> str:
    """The levels that he set for parts of the work."""
    of = (levels or {}).get("of") or {}
    return f"Effort {_lasts((levels or {}).get('until'))}: {', '.join(f'{level} for {_work([who])}' for who, level in of.items())}." if of else ""


def command() -> str:
    """How the lead calls scripts/model-mode.py on this machine."""
    script = Path(__file__).resolve().parents[2] / "scripts" / "model-mode.py"
    usual = Path.home() / ".claude" / "scripts" / "model-mode.py"
    if os.name != "nt" and script == usual.resolve():
        return "python3 ~/.claude/scripts/model-mode.py"
    return f'"{sys.executable}" "{script}"'


def describe_open(said, force) -> str:
    """His prompt names something that no rule decides (lib/model_orders.Said), and the lead, which understands the sentence, has to act on it."""
    what = ", ".join([*said.models, *(f"{level} effort" for level in said.levels)]) or "the usual models or effort"
    stays = f"; {', '.join(force.words())} {'still holds' if len(force.words()) == 1 else 'still hold'}" if force.any else ""
    return (f"His prompt names {what}, and this hook left that to you: it has set nothing for it{stays}. If it is an order about your agents, carry it out before you start "
            f"one. On a call in this task a `model` or `effort` that he named counts, whatever holds. For more than single calls: `{command()} set reviews=opus/max rest=sonnet "
            "--until task` (or session, today, project), `ban opus`, `end`; it prints what holds then, and you tell him that in half a sentence.")


__all__ = ["command", "describe", "describe_effort", "describe_levels", "describe_open", "runs_on"]
