"""model_intent.py: takes what the owner's words say about models and effort from a prompt into lib/model_state.

note_prompt(sid, cwd, text)     called once per human prompt. The orders that cannot be misread are stored (lib/model_orders); what else names a model, a level or the
                                usual way is noted as `named`: the lead decides what he meant, and may store no more than that (scripts/model-mode.py)
note_answer(sid, cwd, ...)      he answered a question of the lead: what he names there counts the same way
active(sid, cwd)                the mode in force, or None
describe..., tell(...)          what the lead hears (lib/model_lines)

A mode has `model` and `scope`:
  only      every agent, for the rest of the session: "opus only". With `until`, for the day he named: "sonnet only today"
  project   every agent in this repository, also in later sessions: "use opus for this project"
  turn      every agent of the running task: "use opus"
  part      a model for part of the work, stored by the lead. `parts` maps a policy role or an agent type to a model ("*" = everything not named, "critical" = the
            hard part). `among`: he named several models and leaves the choice: "use sonnet or opus"
  off       the automatic choice again: "back to normal", "use sonnet and opus smartly" (`among`: the models he named)
  ban       only models he does not want: "dont use sonnet". They are in `no` as {"model", "roles", "task"}, beside an order, too
"""
from __future__ import annotations

import re

from lib import model_orders, model_words, prompt_text, spawn_ledger
from lib import model_state as _ms
from lib.model_lines import describe, describe_effort, describe_open
from lib.model_mode import named
from lib.model_orders import Force, Said

# "once all these changes are done deploy it": more words than a go-ahead has, and still the same work
_SAME_WORK = re.compile(r"^\W*(?:(?:ok|okay|so|bro|now|and|then) )*(?:once|after|when|as soon as) .{0,80}?\b(?:done|finished|ready|completed?|over)\b"
                        r"|\b(?:these|those|the above) (?:changes|things|points|issues|fixes|pages|screens)\b")


def read(text: str, force: Force = Force()) -> Said:
    """What one prompt says, with what he set before."""
    return model_orders.read(model_words.clean(text), force)


def force(session_id: str, cwd: str) -> Force:
    """What holds at the moment. A `max` that he picked with /effort counts like the words."""
    mode, stored = _ms.active(session_id, cwd), _ms.session(session_id)
    level = (stored.get("effort") or {}).get("level") or ("max" if _ms.own_level(session_id) == "max" else "usual")
    return Force(frozenset(named(mode)), frozenset(b["model"] for b in (mode or {}).get("no") or []), level, bool(stored.get("levels")))


def note_prompt(session_id: str, cwd: str, text: str, at_work: bool = False) -> dict | None:
    """Store what this prompt says. Returns the mode in force plus `changed`, or None when there is none and nothing
    changed. After "back to normal" it returns {"model": None, "scope": "off", "changed": True}. `effort` is in the answer only when this
    prompt changed it, `open` (a Said) when it names something that no rule decides.
    `at_work`: Claude has not finished the turn, so what he says now is about the work that is running."""
    try:
        before, was = _ms.active(session_id, cwd), force(session_id, cwd)
        said, level = Said(), None
        if not prompt_text.is_machine_text(text):
            step, words = prompt_text.moves(text), prompt_text.own_words(text)
            said = read(text, was)
            want, level = said.mode, said.level
            if want and want["scope"] == "project" and level not in (None, "usual"):
                want, level = {**want, "least": level}, None  # "all agents on opus with extra effort in this project": its agents, not this session
                _ms.set_effort(session_id, cwd, None)
            elif level and not ((want or {}).get("unsure") and was.level == "usual" and not was.parts):  # "ok go normal" where only a pin holds leaves its effort alone, too
                _ms.set_effort(session_id, cwd, level, said.until)  # also when he repeats it: he may have picked another one with /effort in between
            new = step == "new" and not at_work and not _SAME_WORK.search(prompt_text.plain(words))
            spawn_ledger.prompt(session_id, words, not step)
            _ms.said(session_id, cwd, want, new_task=new, names=_names(said) if said.open else None)
        now, holds = _ms.active(session_id, cwd), force(session_id, cwd)
        changed = _key(before) != _key(now)
        if not said.level and (was.level != holds.level or was.parts and not holds.parts):
            level = "over"  # it was for a task or a day
        elif level == was.level and not was.parts:
            level = None
        if (said.mode or {}).get("unsure") and (now or {}).get("scope") == "project" and not (changed or level):
            said = Said(ends=True)  # "ok go normal" where only the pin of the project holds: the lead has to tell whether he means that
            _ms.said(session_id, cwd, None, names=_names(said))
        if now is None and not (changed or level or said.open):
            return None
        out = {**(now or {"model": None, "scope": "off" if changed else None}), "changed": changed}
        return {**out, **({"effort": level, "effort_until": said.until} if level else {}), **({"open": said, "force": holds} if said.open else {})}
    except Exception:  # noqa: BLE001 - a prompt hook never fails on this
        return None


def note_answer(session_id: str, cwd: object, answer: str, question: str) -> None:
    """His answer to a question that the lead put on the screen. "Yes" takes the names from the question."""
    names = _all_names(answer)
    if not any(names.values()) and re.match(r"\W*(?:yes|ya|yep|ok|okay|sure|do it)\b", answer, re.I):
        names = _all_names(question)
    if any(names.values()):
        _ms.said(session_id, cwd, None, names=names)


def _names(said: Said) -> dict:
    return {"models": list(said.models), "levels": list(said.levels), "ends": said.ends}


def _all_names(text: str) -> dict:
    words = model_words.clean(text).split()
    return {"models": sorted({n for w in words for n in re.findall(r"@(\w+)", w)}), "levels": sorted({model_orders.LEVEL[w] for w in words if w in model_orders.LEVEL}),
            "ends": bool(model_orders.USUAL & set(words))}


def _key(mode: dict | None):
    return None if mode is None else (mode.get("model"), mode.get("scope"), mode.get("least"), mode.get("until"), str(mode.get("parts")), str(mode.get("among")),
                                      sorted((b["model"], *b["roles"], b["task"], *b.get("but", ())) for b in mode.get("no") or []))


def active(session_id: str, cwd: str) -> dict | None:
    """The mode in force: {"model", "scope", "since", "source"}, with `parts` or `among`, `until`, and `no`."""
    return _ms.active(session_id, cwd)


__all__ = ["active", "describe", "describe_effort", "describe_open", "force", "note_answer", "note_prompt", "read"]
