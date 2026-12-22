"""model_state.py: what the owner's words set for the agents, and for how long. The newest word wins.

lib/model_intent writes it once per prompt; the guards, the mod and the status line read it. Under <state>/model-modes/:

  <project key>          his pin for one project: the model's name, and behind it the least effort of its agents ("opus xhigh")
  sessions/<sid>.json    {"only", "turn", "heard", "bans", "effort", "pin_effort", "repo", "active"}

  only, turn   the model he chose for the session, and for the running task (`heard`: when he wrote last while that one held)
  bans         models he does not want: [{"model", "roles", "since", "task"}]. One with `task` ends with the task
  effort       {"level", "own"}: the level his words ask for, and the one the session itself had then ("opus/medium", see
               own_effort). "usual" stands above a `max` that he picked with /effort, and above the effort of a pin
  active       the mode in force. The mod and the status line read only this file and do not work it out

A mode is {"model", "scope", "since"} plus `parts` or `among` (lib/model_intent), `least` (the effort of a pin), and `no`: the bans in force. Bans
alone are a mode with the scope "ban" and no model."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from lib import platform as _plat
from lib import repo_context as _rc
from lib.model_mode import EFFORTS, MODES, named


def load(path: Path) -> dict:
    """A JSON object from a file, {} when there is none that can be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def state_dir() -> Path:
    """The state folder, not created by a read."""
    env = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    return Path(env).expanduser() if env else _plat.claude_dir() / "state"


def _session_file(session_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(session_id))
    return state_dir() / "model-modes" / "sessions" / f"{safe}.json"


# --- which project ------------------------------------------------------------------------------------------------ #
def _main_checkout(root: Path) -> Path:
    """The repository itself when `root` is one of its linked worktrees: there `.git` is a file that names the shared folder."""
    try:
        git = root / (root / ".git").read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
        shared = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve()
        return shared.parent if shared.name == ".git" else shared
    except (OSError, ValueError, IndexError):  # a normal checkout, or a submodule: it has no `commondir`
        return root


def repo_key(cwd: object) -> str | None:
    """`<folder>-<hash of its real path>` of the project that `cwd` belongs to: the repository; outside one the nearest folder
    he pinned, else the folder the session was started in. A pin on the home folder counts for no folder below it."""
    if not cwd:
        return None
    try:
        root = _rc.git_root(str(cwd))
        if root:
            return _rc.repo_key(_main_checkout(root), digits=12)
        here, home = Path(str(cwd)).expanduser().resolve(), Path.home().resolve()
        for folder in (here, *here.parents):
            if folder != here and (folder == home or folder == folder.parent):
                break
            if (state_dir() / "model-modes" / (key := _rc.repo_key(folder, digits=12))).is_file():
                return key
        started = Path(os.environ.get("CLAUDE_PROJECT_DIR") or here).resolve()
        return _rc.repo_key(started if started in here.parents and started != home else here, digits=12)
    except (OSError, RuntimeError, ValueError):
        return None


def _pin(key: str | None) -> dict | None:
    path = state_dir() / "model-modes" / (key or "?")
    try:
        model, _, level = path.read_text(encoding="utf-8").strip().lower().partition(" ")
        since = path.stat().st_mtime
    except OSError:
        return None
    pin = {"model": model, "scope": "project", "since": since, "source": "project", **({"least": level} if level in EFFORTS else {})}
    return pin if model in MODES else None


def pinned(cwd: object) -> str | None:
    """The model he pinned for this project, or None."""
    return (_pin(repo_key(cwd)) or {}).get("model")


def pin_effort(cwd: object) -> str | None:
    """The least effort of every agent in this project, or None."""
    return (_pin(repo_key(cwd)) or {}).get("least")


def set_pin(cwd: object, model: str | None, level: str | None = None) -> bool:
    """Pin `model` for this project, None clears it. `level`: the least effort of its agents, "" for none; None keeps the one that is there.
    Open sessions of the project follow at once."""
    key = repo_key(cwd)
    if not key or (model is not None and model not in MODES) or level and level not in EFFORTS:
        return False
    level = pin_effort(cwd) if level is None else level
    path = state_dir() / "model-modes" / key
    if model is None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            return False
    elif not _plat.atomic_write(path, f"{model} {level or ''}".strip() + "\n"):
        return False
    for f in (path.parent / "sessions").glob("*.json"):
        if load(f).get("repo") == key:
            _change(f, key)
    return True


# --- one session -------------------------------------------------------------------------------------------------- #
def _again(ban: dict, *modes: dict | None) -> set[str]:
    """The roles for which he named the model after all, later than the ban. An unclear mention (empty parts) is none."""
    later = [m for m in modes if m and m["since"] > ban["since"] and ban["model"] in named(m) and m.get("parts") != {}]
    return {role for m in later for role, model in (m.get("parts") or {"*": ban["model"]}).items() if model == ban["model"]}


def _in_force(d: dict, key: str | None) -> dict | None:
    """His words for this task over "only" over the project's pin, and the bans. After "dont use sonnet", "use sonnet for the docs"
    lifts the ban for that role only (`but`)."""
    turn, standing = d.get("turn"), d.get("only") or _pin(key)
    mode = turn or standing
    if turn and standing and "parts" in turn:  # empty parts: he named a model, unclear for whom
        mode = {**turn, "parts": {"*": standing["model"], **turn["parts"]}} if turn["parts"] else standing
    bans = [(b, _again(b, turn, standing)) for b in d.get("bans") or []]
    no = [{**b, "but": sorted(but)} if but else b for b, but in bans if "*" not in but and not but >= {*b["roles"]}]
    return {**(mode or {"model": None, "scope": "ban"}), "no": no} if no else mode


def _change(path: Path, key: str | None, change=lambda d: None) -> None:
    """Applies `change` to a session's file under its lock and works `active` out again. Writes only when something differs."""
    def step(old: dict) -> dict:
        d = {k: old.get(k) for k in ("only", "turn", "heard", "bans", "effort")}
        change(d)
        d.update(repo=key, pin_effort=(_pin(key) or {}).get("least"), active=_in_force(d, key))
        return d

    old = load(path)
    new = step(old)
    if new != old and (old or new["active"] or new["effort"]):
        _plat.locked_update(path, step)
    elif old and time.time() - path.stat().st_mtime > 86_400:
        os.utime(path)  # hooks/tools/state-cleanup.py takes it away 14 days after the last change, and a window can stay open longer


def _over(d: dict, key: str | None, now: float) -> bool:
    """Whether a new request of his ends the model that he chose for the task. One sentence does not tell where a task ends: 20 of 27 such choices
    fell by a word about the same page. In doubt it stays: Opus and Fable until he was silent for an hour, at most for twelve, a cheaper model,
    which would hold critical work down, for ten minutes. Below a standing order ("opus only", "dont use sonnet") the first new request ends it."""
    turn, standing = d.get("turn") or {"parts": {}}, d.get("only") or _pin(key)
    rank, opus = MODES.index(turn.get("model") or MODES[0]), MODES.index("opus")
    if turn.get("parts") == {} or standing and rank < MODES.index(standing["model"]) or any(b["model"] in named(turn) for b in d.get("bans") or []):
        return True
    return now - turn["since"] >= (43_200 if rank >= opus else 600) or rank >= opus and now - (d.get("heard") or turn["since"]) >= 3600


def said(session_id: str, cwd: object, want: dict | None = None, *, new_task: bool = False) -> None:
    """One prompt of his: `want` is what lib/model_intent.parse() found in it. A new task ends what he said for the last one, see _over()."""
    if want and want.get("ends"):  # "no more opus only, use sonnet for this"
        said(session_id, cwd, want["ends"], new_task=new_task)
    now, key, scope, no = time.time(), repo_key(cwd), (want or {}).get("scope"), (want or {}).get("no") or []
    lasting = {b["model"] for b in no if not b["task"] and "*" in b["roles"]}
    if scope == "project" or scope == "off" and not want.get("unsure") or pinned(cwd) in lasting:  # type: ignore[union-attr]
        set_pin(cwd, want["model"] if scope == "project" else None, want.get("least"))  # type: ignore[index,union-attr]

    def change(d: dict) -> None:
        bans = [b for b in d.get("bans") or [] if not (new_task and b["task"])]
        if new_task and _over(d, key, now) or scope in ("off", "project", "only"):
            d["turn"] = None
        if scope in ("off", "project"):
            d["only"] = None
        if scope == "off":  # "use sonnet and opus smartly" and "no more opus only" say nothing about a third model
            bans = [b for b in bans if want.get("among") and b["model"] not in want["among"]]  # type: ignore[union-attr]
        elif scope in ("only", "project"):
            bans = [b for b in bans if b["model"] != want["model"] and not b["task"]]  # type: ignore[index]
        for b in no:
            bans = [x for x in bans if {**x, "since": 0} != {**b, "since": 0}] + [{**b, "since": now}]
            for slot in ("turn", "only") if not b["task"] else ("turn",):
                if "*" in b["roles"] and named(d.get(slot)) == {b["model"]}:
                    d[slot] = None  # it named nothing else
        if scope in ("only", "turn", "part"):
            rec = {**{k: v for k, v in want.items() if k not in ("no", "ends")}, "since": now, "source": "prompt"}  # type: ignore[union-attr]
            d["only" if scope == "only" else "turn"] = _joined(d.get("turn"), rec) if scope == "part" else rec
        d.update(bans=bans or None, heard=now if d.get("turn") else None)

    _change(_session_file(session_id), key, change)


def _joined(old: dict | None, rec: dict) -> dict:
    """"Fable for the plan" and, later in the same task, "the rest on opus": the second adds to the first."""
    if not old or not rec.get("parts") or old.get("among"):
        return rec
    parts = {**(old["parts"] if "parts" in old else {"*": old["model"]}), **rec["parts"]}
    return {**rec, "parts": parts, "model": max(parts.values(), key=MODES.index)}


def active(session_id: str, cwd: object) -> dict | None:
    """The mode in force for this session and project, or None."""
    return _in_force(load(_session_file(session_id)) if session_id else {}, repo_key(cwd))


# --- effort ------------------------------------------------------------------------------------------------------- #
def effort(session_id: str) -> str | None:
    """The level his words ask for in this session: one of EFFORTS, or "usual"; None when he said nothing that still holds."""
    return (load(_session_file(session_id)).get("effort") or {}).get("level") if session_id else None


def own_level(session_id: str) -> str | None:
    """The level of the session itself, as the status line saw it last (scripts/statusline.py)."""
    return load(state_dir() / "session-bridge" / _session_file(session_id).name).get("effort") if session_id else None


def set_effort(session_id: str, cwd: object, level: str | None) -> None:
    """His words ask for `level`: one of EFFORTS, "usual", or None for nothing any more."""
    _change(_session_file(session_id), repo_key(cwd), lambda d: d.update(effort=level and {"level": level, "own": None}))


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


__all__ = ["EFFORTS", "active", "effort", "load", "own_effort", "own_level", "pin_effort", "pinned", "repo_key", "said", "set_effort", "set_pin", "state_dir"]
