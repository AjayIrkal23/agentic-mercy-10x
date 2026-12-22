"""model_state.py: what the owner's words set for the agents, and for how long. The newest word wins.

lib/model_intent writes it once per prompt, scripts/model-mode.py when the lead stores what he meant; the guards, the mod and the status line read it.
<state>/model-modes/sessions/<sid>.json (the pin of a project: lib/model_pin):

  only, turn   the model he chose for the session, and for the running task. Each is a mode, see below
  bans         models he does not want: [{"model", "roles", "since", "task", "until"}]. One with `task` ends with the task
  effort       {"level", "own", "since", "until"}: the level for everything, and the one the session itself had then ("opus/medium", see own_effort).
               "usual" stands above a `max` that he picked with /effort, and above the effort of a pin
  levels       {"of": {role or agent type: level}, "since", "until"}: a level for part of the work
  named        {"models", "levels", "ends", "since"}: what his prompts of the running task named and no rule decided. On a call the lead may use it, and
               only this may be stored for him
  heard        when he wrote last while something held for the task only
  active       the mode in force. The mod and the status line read this and do not work it out

A mode is {"model", "scope", "since"} plus `parts` or `among` (lib/model_mode), `until`, `least` (the effort of a pin), and `no`: the bans in force. Bans alone are a
mode with the scope "ban" and no model. `until`: "task", the time when a stated day is over, or nothing: until he changes it."""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from lib import model_pin as _pins
from lib import platform as _plat
from lib.model_mode import EFFORTS, MODES, named
from lib.model_pin import load, repo_key, state_dir

SLOTS = ("only", "turn", "heard", "bans", "effort", "levels", "named")


def _session_file(session_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(session_id))
    return state_dir() / "model-modes" / "sessions" / f"{safe}.json"


def session(session_id: str) -> dict:
    """Everything stored for this session, {} without anything."""
    return load(_session_file(session_id)) if session_id else {}


def pinned(cwd: object) -> str | None:
    """The model he pinned for this project, or None."""
    return (_pins.read(repo_key(cwd)) or {}).get("model")


def pin_effort(cwd: object) -> str | None:
    """The least effort of every agent in this project, or None."""
    return (_pins.read(repo_key(cwd)) or {}).get("least")


def set_pin(cwd: object, model: str | None, level: str | None = None) -> bool:
    """Pin `model` for this project, None clears it. `level`: the least effort of its agents, "" for none; None keeps the one that is there.
    Open sessions of the project follow at once."""
    key = repo_key(cwd)
    if not key or (model is not None and model not in MODES) or level and level not in EFFORTS:
        return False
    if not _pins.write(key, model, pin_effort(cwd) if level is None else level):
        return False
    for f in (state_dir() / "model-modes" / "sessions").glob("*.json"):
        if load(f).get("repo") == key:
            _change(f, key)
    return True


# --- one session -------------------------------------------------------------------------------------------------- #
def day_ends(now: float) -> float:
    """"Today" is over at five in the morning: he often works past midnight. A word after midnight means the day that begins."""
    here = datetime.fromtimestamp(now)
    end = here.replace(hour=5, minute=0, second=0, microsecond=0)
    while end - here < timedelta(hours=5):
        end += timedelta(days=1)
    return end.timestamp()


def _again(ban: dict, *modes: dict | None) -> set[str]:
    """The roles for which he named the model after all, later than the ban."""
    later = [m for m in modes if m and m["since"] > ban["since"] and ban["model"] in named(m)]
    return {role for m in later for role, model in (m.get("parts") or {"*": ban["model"]}).items() if model == ban["model"]}


def _in_force(d: dict, key: str | None) -> dict | None:
    """His words for this task over those for the session over the project's pin, and the bans. After "dont use sonnet", "use sonnet for the reviews"
    lifts the ban for that role only (`but`)."""
    turn, standing = d.get("turn"), d.get("only") or _pins.read(key)
    turn = None if (turn or {}).get("parts") == {} else turn  # up to 6.0.0 this meant that he named a model for something unclear; now it is `named`
    mode = turn or standing
    if turn and standing and "parts" in turn:
        mode = {**turn, "parts": {**(standing.get("parts") or {"*": standing["model"]}), **turn["parts"]}}
    bans = [(b, _again(b, turn, standing)) for b in d.get("bans") or []]
    no = [{**b, "but": sorted(but)} if but else b for b, but in bans if "*" not in but and not but >= {*b["roles"]}]
    return {**(mode or {"model": None, "scope": "ban"}), "no": no} if no else mode


def _change(path: Path, key: str | None, change=lambda d: None) -> None:
    """Applies `change` to a session's file under its lock and works `active` out again. Writes only when something differs."""
    def step(old: dict) -> dict:
        d = {k: old.get(k) for k in SLOTS}
        change(d)
        d.update(repo=key, pin_effort=(_pins.read(key) or {}).get("least"), active=_in_force(d, key))
        return d

    old = load(path)
    new = step(old)
    if new != old and (old or any(new[k] for k in ("active", "effort", "levels", "named"))):
        _plat.locked_update(path, step)
    elif old and time.time() - path.stat().st_mtime > 86_400:
        os.utime(path)  # hooks/tools/state-cleanup.py takes it away 14 days after the last change, and a window can stay open longer


def _ended(since: float, heard: float | None, now: float, strong: bool) -> bool:
    """Whether a new request ends what he chose for the task. One sentence does not tell where a task ends: 20 of 27 such choices fell by a word about the
    same page. In doubt it stays: until he was silent for an hour, at most for twelve; what makes the work weaker, and would hold critical work down, for ten minutes."""
    return now - since >= (43_200 if strong else 600) or strong and now - (heard or since) >= 3600


def _turn_over(d: dict, key: str | None, now: float) -> bool:
    """Below a standing order ("opus only", "dont use sonnet") the first new request ends a weaker model for the task."""
    turn, standing = d["turn"], d.get("only") or _pins.read(key)
    rank = MODES.index(turn.get("model") or MODES[0])
    weaker = standing and rank < MODES.index(standing["model"]) or any(b["model"] in named(turn) for b in d.get("bans") or [])
    return bool(weaker) or _ended(turn["since"], d.get("heard"), now, rank >= MODES.index("opus"))


def _expire(d: dict, key: str | None, now: float, new_task: bool) -> None:
    """Takes out what is over: a stated day, and with a new request what he said for the last task."""
    for slot in ("only", "effort", "levels"):
        until = (d.get(slot) or {}).get("until")
        if isinstance(until, (int, float)) and now >= until:
            d[slot] = None
    d["bans"] = [b for b in d.get("bans") or [] if not (new_task and b["task"]) and not now >= (b.get("until") or now + 1)] or None
    if not new_task:
        return
    if d.get("turn") and _turn_over(d, key, now):
        d["turn"] = None
    for slot in ("effort", "levels", "named"):
        held = d.get(slot)
        if held and (slot == "named" or held.get("until") == "task"):
            low = slot != "named" and any(EFFORTS.index(x) < EFFORTS.index("xhigh") for x in ([held["level"]] if slot == "effort" else held["of"].values()) if x in EFFORTS)
            if _ended(held["since"], d.get("heard"), now, not low):
                d[slot] = None


def _for_the_task(d: dict) -> bool:
    return bool(d.get("turn") or d.get("named") or any((d.get(slot) or {}).get("until") == "task" for slot in ("effort", "levels")))


def _without(named_before: dict | None, what: str) -> dict | None:
    """A clear order is newer than what his earlier prompts of this task left open."""
    left = {**named_before, what: []} if named_before else {}
    return left if left.get("models") or left.get("levels") else None


def said(session_id: str, cwd: object, want: dict | None = None, *, new_task: bool = False, names: dict | None = None, by_lead: bool = False) -> None:
    """One prompt of his, or what the lead stores for him (`by_lead`): `want` is a mode as lib/model_orders gives it, with the scopes off (the automatic choice
    again; `unsure`: the pin of the project stays), ban, and lift (the bans on `models` are over). `names`: what the prompt named and nothing decided."""
    now, key, scope, no = time.time(), repo_key(cwd), (want or {}).get("scope"), (want or {}).get("no") or []
    lasting = {b["model"] for b in no if not b["task"] and "*" in b["roles"]}
    ends = (want or {}).get("ends") or []  # "no more sonnet only" says nothing about a pin on another model
    if scope == "project" or scope == "off" and not (want.get("unsure") or ends) or pinned(cwd) in {*lasting, *ends}:  # type: ignore[union-attr]
        set_pin(cwd, want["model"] if scope == "project" else None, want.get("least"))  # type: ignore[index,union-attr]

    def change(d: dict) -> None:
        _expire(d, key, now, new_task)
        day = {"until": day_ends(now)} if (want or {}).get("day") else {}
        if scope in ("off", "project", "only"):
            d["turn"] = None
        if scope in ("off", "project") or ends:
            d["only"] = None
        bans = d.get("bans") or []
        if scope == "off":  # "use sonnet and opus smartly" says nothing about a third model
            about = want.get("among") or ends  # type: ignore[union-attr]
            bans = [b for b in bans if about and b["model"] not in about]
        elif scope in ("only", "project", "lift"):
            bans = [b for b in bans if b["model"] not in (want.get("models") or [want["model"]]) and not (b["task"] and scope != "lift")]  # type: ignore[index,union-attr]
        for b in no:
            bans = [x for x in bans if (x["model"], x["roles"]) != (b["model"], b["roles"])] + [{**b, "since": now, **day}]
            for slot in ("turn", "only") if not b["task"] else ("turn",):
                if "*" in b["roles"] and named(d.get(slot)) == {b["model"]}:
                    d[slot] = None  # it named nothing else
        if scope in ("only", "turn", "part"):
            rec = {**{k: v for k, v in want.items() if k not in ("no", "day", "ends", "lasts")}, "since": now, "source": "prompt", **day}  # type: ignore[union-attr]
            slot = "only" if scope == "only" or want.get("lasts") else "turn"  # type: ignore[union-attr]
            d[slot] = _joined(d.get(slot), rec) if scope == "part" else rec
        if scope in ("only", "turn", "project", "off") and not by_lead:
            d["named"] = _without(d.get("named"), "models")
        if names:
            old = d.get("named") or {"models": [], "levels": [], "ends": False}
            d["named"] = {**{k: sorted({*old[k], *names[k]}) for k in ("models", "levels")}, "ends": bool(old["ends"] or names["ends"]), "since": now}
        d.update(bans=bans or None, heard=now if _for_the_task(d) else None)

    _change(_session_file(session_id), key, change)


def _joined(old: dict | None, rec: dict) -> dict:
    """"Fable for the plan" and, later in the same task, "the rest on opus": the second adds to the first."""
    if not old or not rec.get("parts") or old.get("among"):
        return rec
    parts = {**(old["parts"] if "parts" in old else {"*": old["model"]}), **rec["parts"]}
    return {**rec, "parts": parts, "model": max(parts.values(), key=MODES.index)}


def active(session_id: str, cwd: object) -> dict | None:
    """The mode in force for this session and project, or None."""
    return _in_force(session(session_id), repo_key(cwd))


# --- effort ------------------------------------------------------------------------------------------------------- #
def effort(session_id: str) -> str | None:
    """The level his words ask for in this session: one of EFFORTS, or "usual"; None when he said nothing that still holds."""
    return (session(session_id).get("effort") or {}).get("level")


def own_level(session_id: str) -> str | None:
    """The level of the session itself, as the status line saw it last (scripts/statusline.py)."""
    return load(state_dir() / "session-bridge" / _session_file(session_id).name).get("effort") if session_id else None


def set_effort(session_id: str, cwd: object, level: str | None, until: str | None = None, *, of: dict | None = None, by_lead: bool = False) -> None:
    """His words ask for `level`: one of EFFORTS, "usual", or None for nothing any more. `until`: "task" or "day". `of`: levels for parts of the work instead."""
    now = time.time()
    end = {"since": now, **({"until": "task" if until == "task" else day_ends(now)} if until in ("task", "day") else {})}

    def change(d: dict) -> None:
        if of:
            d["levels"] = {"of": {**((d.get("levels") or {}).get("of") or {}), **of}, **end}
        else:
            d.update(effort=level and {"level": level, "own": None, **end}, levels=None)  # one level for everything is newer than those for parts
            d["named"] = d.get("named") if by_lead else _without(d.get("named"), "levels")
        d["heard"] = now if _for_the_task(d) else None

    _change(_session_file(session_id), repo_key(cwd), change)


def own_effort(session_id: str, model: str, level: str) -> str | None:
    """The session itself runs at `level` on `model`, as the status line shows it: without what `ultrathink`, a skill or the mod
    add. The first time this is noted beside his words. Another level later means that he has picked one since, so his words
    are over. Another model brings its own saved level along, which is no choice. Returns the level that is still in force."""
    path = _session_file(session_id)
    stored = load(path)
    his = stored.get("effort")
    own = f"{model}/{level}"
    if not his or his.get("own") == own:
        return his and his["level"]
    noted, _, before = (his.get("own") or "").partition("/")
    over = noted == model and before != level or his["level"] == "usual" and level != "max" and not stored.get("pin_effort")

    def change(d: dict) -> None:
        if (d.get("effort") or {}).get("level") == his["level"]:
            d["effort"] = None if over else {**his, "own": own}

    _change(path, stored.get("repo"), change)
    return None if over else his["level"]


__all__ = ["EFFORTS", "active", "day_ends", "effort", "load", "own_effort", "own_level", "pin_effort", "pinned", "repo_key", "said", "session", "set_effort", "set_pin", "state_dir"]
