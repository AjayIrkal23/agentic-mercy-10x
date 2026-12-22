"""model_lines.py: what the lead is told about a mode or an effort that the owner set. Facts in one or two sentences."""
from __future__ import annotations

from lib import plan_tier
from lib.model_mode import MODES

_WORK = {"*": "everything else", "critical": "the hard part", "impl": "implementation", "default": "docs and other work"}
_LASTS = {"only": "for this session, until he changes it", "project": "in this repository, until he changes it",
          "turn": "for this task", "part": "for this task"}


def _work(roles) -> str:
    return " and ".join(_WORK.get(r, r) for r in roles)


def runs_on(model: str) -> str:
    """What an agent really gets when he names `model`: his plan may end below it."""
    return min(model, plan_tier.ceiling(plan_tier.read()["tier"]), key=MODES.index)


def describe(mode: dict | None) -> str:
    """What the lead has to know about a mode (lib/model_state), "" when there is none."""
    if not mode or mode.get("scope") == "off":
        return "Subagent models are chosen automatically again." if mode and mode.get("changed") else ""
    return " ".join(filter(None, (_chosen(mode), _unwanted(mode.get("no") or []))))


def _chosen(mode: dict) -> str:
    lasts = _LASTS.get(str(mode.get("scope")), "")
    if mode.get("parts") == {}:
        return f"The owner's prompt names {mode['model']}, and this hook could not tell for which agents. A `model` set on a call counts for this task."
    if mode.get("parts"):
        return f"The owner chose the subagent models {lasts}: {', '.join(f'{m} for {_work([r])}' for r, m in mode['parts'].items())}."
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
            f"{' in this task' if b['task'] else ''}" for b in no]
    return f"The owner does not want {' or '.join(what)}{'' if all(b['task'] for b in no) else ', until he changes it'}."


def describe_effort(level: str, unclear: bool = False) -> str:
    if unclear:
        return f"The owner's prompt names {level} effort, and this hook could not tell what for. An `effort` set on a call counts."
    if level == "usual":
        return "The owner wants the usual effort again."
    return (f"The owner asked for {'maximum' if level == 'max' else level} effort for this session: every agent that starts from now on runs at `{level}`, with the "
            "mercy mod also the main session and agents that are continued. An agent that is at work already finishes at the level it started with.")


__all__ = ["describe", "describe_effort", "runs_on"]
