#!/usr/bin/env python3
"""model-mode.py: shows what decides the subagent models here, stores what the owner meant, or changes the pin of this repository.

    model-mode.py                              the pin, this session, open sessions with a mode, the plan, the usage guard

For Claude, when a prompt of his names a model or an effort and the hook left it open (hooks/lib/model_orders.py):

    model-mode.py set WHO=MODEL[/EFFORT] ... [--until task|today|session|project]
        WHO: all, rest, hard (critical work), an agent type, or a kind of work: building, backend, frontend, design, plans, bugs, reviews, audits,
        security, checks, research, search, media, deploys. `reviews=max` sets only the effort. Without --until it holds for this task.
    model-mode.py ban MODEL ... [--until task|today|session]
    model-mode.py end [models|effort|project]  the usual way again; the pin of the project falls only with `project`

    Only what his own prompts of this task named can be stored, and only in the main session. It prints what holds then.

By hand:

    model-mode.py opus | sonnet | haiku | fable [effort]
                                               pin this repository (the same as saying "use opus for this project"); with
                                               low | medium | high | xhigh | max behind it, its agents think at least that hard
    model-mode.py clear                        remove the pin
    model-mode.py own <session> <model> <level>     for the mercy mod: the session itself now runs at this level (lib/model_state,
                                               own_effort); prints the effort his words still ask for, or nothing

The clear orders ("opus only", "max effort") the prompt hook stores by itself (hooks/lib/model_intent.py).
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import model_lines, model_mode, model_state  # noqa: E402

UNTIL = ("task", "today", "session", "project")
WHO = {word: role for role, words in {
    "*": "all rest others everything else", "critical": "hard critical risky", "impl": "building build builders builder implementation coding", "design": "design designs designer ui",
    "backend-implementor-specialist": "backend server", "frontend-implementor-specialist": "frontend client", "plan": "plan plans planning planner architecture spec",
    "debug": "bug bugs debugging debug", "review": "review reviews reviewer", "audit": "audit audits auditor", "security": "security", "verify": "check checks verify verifying verification qa",
    "research": "research", "explore": "search searching searches explore looking", "media": "media video videos images", "release": "deploy deploys release releases",
}.items() for word in words.split()}


class Refused(ValueError):
    pass


def _holds(sid: str, cwd: str) -> str:
    from lib import model_intent
    stored = model_state.session(sid)
    effort = stored.get("effort") or {}
    level = effort.get("level")
    until = effort.get("until")
    lines = [model_intent.describe(model_state.active(sid, cwd)), f"{level.capitalize()} effort{' for this task' if until == 'task' else ' until five in the morning' if until else ''}." if level else "",
             model_lines.describe_levels(stored.get("levels"))]
    return " ".join(filter(None, lines))


def status(cwd: str) -> list[str]:
    from lib import plan_tier, usage_guard
    tier = plan_tier.read()
    guard = usage_guard.state()
    least, usual = model_state.pin_effort(cwd), model_mode.least_effort(model_mode.load_policy(), tier["tier"])
    rows = [f"repository    {model_state.repo_key(cwd)}", f"pin           {model_state.pinned(cwd) or 'none'}" + (f", at least {least} effort" if least else ""),
            f"plan          {tier['tier']} (up to {plan_tier.ceiling(tier['tier'])}{f', every agent at {usual} effort' if usual else ''})"]
    until = f" until {time.strftime('%a %H:%M', time.localtime(guard['resets_at']))}" if guard["resets_at"] else ""
    used = f"{guard['pct']:.0f} % of the {str(guard['window'] or 'current').replace('_', ' ')} window used" if guard["pct"] is not None else "no reading"
    rows.append(f"usage guard   {'on' + until if guard['active'] else 'off'} ({used})")
    for f in sorted((model_state.state_dir() / "model-modes" / "sessions").glob("*.json"), key=lambda p: -p.stat().st_mtime)[:5]:
        said = _holds(f.stem, "")
        if said:
            rows.append(f"session {f.stem[:8]}  {said}")
    return rows


# --- what the lead stores for him ------------------------------------------------------------------------------------- #
def _who(word: str, policy: dict) -> str:
    low = word.lower()
    if low in WHO or low in policy["roles"]:
        return WHO.get(low, low)
    raise Refused(f"no agent type stands for `{word}`. Put `model` or `effort` on the calls that do this work, or use one of: {', '.join(sorted(WHO))}, or an agent type")


def _split(value: str) -> tuple[str, str]:
    """`opus/max`, `opus` or `max` as (model, level)."""
    model, level = "", ""
    for part in filter(None, value.lower().split("/")):
        if part in model_mode.MODES and not model:
            model = part
        elif part in model_mode.EFFORTS and not level:
            level = part
        else:
            raise Refused(f"`{part}` is neither a model ({', '.join(model_mode.MODES)}) nor an effort ({', '.join(model_mode.EFFORTS)})")
    if not model and not level:
        raise Refused("nothing behind the `=`")
    return model, level


def _allowed(sid: str, cwd: str, models: set[str], levels: set[str]) -> None:
    """His word is the only source: what his prompts of this task named, and what holds already because he said it."""
    stored = model_state.session(sid)
    named = stored.get("named") or {}
    mine = {*(named.get("models") or ()), *model_mode.named(model_state.active(sid, cwd))}
    mine_levels = {*(named.get("levels") or ()), (stored.get("effort") or {}).get("level"), *((stored.get("levels") or {}).get("of") or {}).values()}
    missing = [*sorted(models - mine), *(f"{x} effort" for x in sorted(levels - mine_levels))]
    if missing:
        raise Refused(f"his prompts of this task do not name {' or '.join(missing)}. Nothing was stored")


def _options(argv: list[str]) -> tuple[list[str], str]:
    until, rest = "task", []
    it = iter(argv)
    for a in it:
        if a == "--until" or a.startswith("--until="):
            until = a.partition("=")[2] or next(it, "")
        else:
            rest.append(a)
    if until not in UNTIL:
        raise Refused(f"--until takes one of: {', '.join(UNTIL)}")
    return rest, until


def set_for_him(sid: str, cwd: str, argv: list[str]) -> None:
    pairs, until = _options(argv)
    policy = model_mode.load_policy()
    want = {}
    for pair in pairs:
        who, eq, value = pair.partition("=")
        if not eq:
            raise Refused(f"`{pair}` has no `=`; say for example reviews=opus/max")
        want.update({_who(w, policy): _split(value) for w in who.split(",") if w})
    if not want:
        raise Refused("nothing to set; say for example: set reviews=opus/max rest=sonnet")
    parts, levels = {k: m for k, (m, _) in want.items() if m}, {k: x for k, (_, x) in want.items() if x}
    _allowed(sid, cwd, {*parts.values()}, {*levels.values()})
    if until == "project":
        if {*parts, *levels} != {"*"} or not parts:
            raise Refused("a project holds one model for all of its agents: `set all=opus --until project`. For a part of the work take --until session")
        if not model_state.set_pin(cwd, parts["*"], levels.get("*")):
            raise Refused("the pin could not be written")
        model_state.said(sid, cwd, {"model": parts["*"], "scope": "project"}, by_lead=True)
        return
    day = {"day": True} if until == "today" else {}
    if {*parts} == {"*"}:
        model_state.said(sid, cwd, {"model": parts["*"], "scope": "turn" if until == "task" else "only", **day}, by_lead=True)
    elif parts:
        strongest = max(parts.values(), key=model_mode.MODES.index)
        model_state.said(sid, cwd, {"model": strongest, "scope": "part", "parts": parts, **({} if until == "task" else {"lasts": True}), **day}, by_lead=True)
    if levels:
        end = {"task": "task", "today": "day"}.get(until)
        if {*levels} == {"*"} == {*want}:
            model_state.set_effort(sid, cwd, levels["*"], end, by_lead=True)
        else:
            model_state.set_effort(sid, cwd, None, end, of=levels, by_lead=True)


def ban_for_him(sid: str, cwd: str, argv: list[str]) -> None:
    models, until = _options(argv)
    if not models or {*models} - {*model_mode.MODES} or until == "project":
        raise Refused("say for example: ban opus --until session")
    _allowed(sid, cwd, {*models}, set())
    no = [{"model": m, "roles": ["*"], "task": until == "task"} for m in models]
    model_state.said(sid, cwd, {"model": None, "scope": "ban", "no": no, **({"day": True} if until == "today" else {})}, by_lead=True)


def end_for_him(sid: str, cwd: str, argv: list[str]) -> None:
    what = {*argv} or {"models", "effort"}
    if what - {"models", "effort", "project"}:
        raise Refused("say: end, end models, end effort or end project")
    if not (model_state.session(sid).get("named") or {}).get("ends"):
        raise Refused("his prompts of this task do not end anything. Nothing was changed")
    if what & {"models", "project"}:
        model_state.said(sid, cwd, {"model": None, "scope": "off", **({} if "project" in what else {"unsure": True})}, by_lead=True)
    if "effort" in what:
        model_state.set_effort(sid, cwd, "usual", by_lead=True)


def store(word: str, cwd: str, argv: list[str]) -> int:
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    try:
        if not sid:
            raise Refused("this works only inside a session of Claude Code")
        {"set": set_for_him, "ban": ban_for_him, "end": end_for_him}[word](sid, cwd, argv)
    except Refused as why:
        print(f"model-mode: {why}.", file=sys.stderr)
        return 1
    print(f"Holds now: {_holds(sid, cwd) or 'nothing of his; models and effort are chosen automatically.'}")
    return 0


def main(argv: list[str]) -> int:
    word, cwd = (argv[0].lower() if argv else "status"), os.getcwd()
    if word in ("set", "ban", "end"):
        return store(word, cwd, argv[1:])
    if word == "own" and len(argv) == 4:
        print(model_state.own_effort(*argv[1:]) or "")
        return 0
    if word in model_mode.MODES and len(argv) <= 2 or word == "clear" and len(argv) == 1:
        level = argv[1].lower() if len(argv) == 2 else ""
        if level and level not in model_state.EFFORTS:
            print(f"model-mode: {level} is no effort ({', '.join(model_state.EFFORTS)})", file=sys.stderr)
            return 2
        if not model_state.set_pin(cwd, None if word == "clear" else word, level):
            print("model-mode: the pin could not be written", file=sys.stderr)
            return 1
    elif word not in ("status", "show"):
        print(__doc__)
        return 2
    print("\n".join(status(cwd)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
