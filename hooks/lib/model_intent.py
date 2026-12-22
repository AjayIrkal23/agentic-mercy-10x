"""model_intent.py: which model and effort the owner's own words ask for.

parse(text)                      -> what one prompt says about models, or None
effort(text, held)               -> what it says about effort (lib/effort_words)
note_prompt(sid, cwd, text)      -> called once per human prompt: stores or clears the mode and the effort (lib/model_state)
unclear(text)                    -> he names a model and parse() cannot tell what for: the lead's `model` on a call counts
active(sid, cwd)                 -> the mode in force, or None
describe(mode)                   -> one or two factual sentences about a mode, for a hook line or a status view (lib/model_lines)

A result has `model`, `scope` and `words` (the text that matched):
  only      every agent, for the rest of the session: "opus only", "run in fable strictly", "they are all fable"
  project   every agent in this repository, also in later sessions: "use opus for this project"
  turn      every agent of the running task: "use opus". With `tied` he named the thing it is for ("for the readme")
  part      a model for part of the work. `parts` maps a policy role to a model ("*" = everything not named,
            "critical" = the hard part), `among` lists the models an agent may run on when he named several.
            `model` is the strongest one he named
  off       the automatic choice again: "back to normal", "use sonnet and opus smartly" (`among`: the models he named)
            In `ends` of another result when one sentence does both: "no more opus only, use sonnet for this"
  ban       only models he does not want: "dont use sonnet"
Models he does not want are in `no` as {"model", "roles", "task"}: for which roles ("*" = all), and whether it ends with the task
("for the readme"). Beside an order they count when they last ("never again") or when the order leaves other work open.

Only an instruction to the worker counts. Pasted text, quotes, code, paths, questions, complaints and the models of
his own products ("use sonnet for bill analysis") do not. When the wording is unclear the answer is None.
"""
from __future__ import annotations

import re

from lib import effort_words, model_off, prompt_text, spawn_ledger
from lib import model_state as _ms
from lib import model_told as said
from lib.model_lines import describe, describe_effort
from lib.model_mode import MODES as ORDER
from lib.model_mode import named
from lib.model_words import G, around, clean, part_of, renewed

_GROUP = re.compile(rf"{G}(?:(?: ,)?(?: and| or)?(?: only)? {G})*")


def _tokens(text: object) -> str:
    return clean(text).replace(" ok ? ", " . ") if isinstance(text, str) else ""


def _mentions(s: str) -> list[tuple[list[str], str, str, str, bool, bool]]:
    """(models, as typed, rest of the sentence before it, and after it, the sentence asks, "clear the opus flag") per mention."""
    out: list[tuple[list[str], str, str, str, bool, bool]] = []
    off, at = [m for m in (model_off.ended(s), model_off.own_choice(s)) if m], 0
    while (m := _GROUP.search(s, at)) and len(out) <= 100:
        a, at = m.span()
        models = re.findall(r"@(\w+)", m[0])
        if len(models) > 20:
            return []
        if len(models) > 1 and (" only " in m[0] or " or " not in m[0] and " and " not in m[0] and (
                re.search(r" (?:not|no) $", s[:a]) or said.fine(s[at:]) and re.search(r" (?:dont|do not|never|not)(?: \w+){1,4} $", s[max(0, a - 60):a]))):
            models, at = models[:1], a + 1 + len(models[0])  # "not @x, @y", "no @x, only @y", "dont use @x, @y is ok": the second one is wanted
        elif len(models) > 1 and said.TOLD_OF.match(s[at:]):  # "use opus, sonnet is too weak"
            models.pop()
        left, right, asked = around(s, a, at)
        out.append((models, s[a:at], left, right, asked, any(m.start() <= a <= m.end() for m in off)))
    return out if len(out) <= 100 else []  # a table or a log, not something he typed


def unclear(text: str, proposals: bool = False) -> dict | None:
    """He names a model outside a question, a report and his product, and parse() has no answer. The lead understands the
    sentence better than a pattern does: with this mode a `model` that it puts on a call counts, Fable and a full usage window included.
    `proposals`: only "can we do it on opus ?" counts, because the prompt is a question or a complaint."""
    names = [m for models, _, left, right, asked, off in _mentions(renewed(_tokens(text)))
             if not off and (asked or not proposals) and not said.banned(left, right) and said.unclear(left, right, asked) for m in models]
    return {"model": max(names, key=ORDER.index), "scope": "part", "parts": {}, "words": ""} if names else None


def parse(text: str) -> dict | None:
    """What this prompt says about the worker's model (see the module text), or None."""
    s = renewed(effort_words.aside(_tokens(text)))
    if said.API_BATCH.search(s) and " agents " not in s:
        return None  # his product calls the model there; subagents never run through it
    normal, over = model_off.usual_again(s), None
    said_so = model_off.own_choice(s) or (off if (off := model_off.ended(s)) and not _asks(s, off) else None)
    if said_so or normal.models:
        over = {"model": None, "scope": "off", "words": (said_so[0].strip() if said_so else "back to normal").replace("@", "")}
        over |= {"among": named} if said_so and not normal.models and (named := re.findall(r"@(\w+)", said_so[0])) else {}
        over |= {} if said_so or normal.sure else {"unsure": True}  # it may be about his product: the pin of the project stays
    if "@" not in s:
        return over
    found: list[tuple[list[str], list[str], str, bool]] = []  # (models, roles, scope, for a thing that he named)
    no: list[tuple[dict, bool]] = []  # (ban, it says that it lasts)
    words: list[str] = []
    others: set[str] = set()  # named, and not understood
    some: set[str] = set()  # not for everything
    joined_or = product = False
    mentions = _mentions(s)
    several = len({x for ms, *_ in mentions for x in ms}) > 1
    named_only = {tuple(ms) for ms, _, left, right, _, cleared in mentions if not cleared and (right.startswith(" only ") or left.endswith(" only "))}
    listed = len(named_only) > 1  # "a haiku only, a sonnet only and an opus only switch" names the feature
    unwanted = {m for ms, _, left, right, *_ in mentions if said.banned(left, right) for m in ms}
    for models, raw, left, right, asked, cleared in mentions:
        if cleared:
            continue
        if said.not_all(left, right):
            some |= set(models) if not listed and said.ban(left, right, asked) else set()
            continue
        if said.banned(left, right):
            if not listed and (kind := said.ban(left, right, asked)):
                clause = re.split(r" (?:and|but|,) ", left)[-1] if "@" in left else left  # "@x for the docs and dont use @y"
                roles = part_of(f" {clause.lstrip()}", right, False)
                ends = kind == "thing" or kind == "never thing" and not roles
                no += [({"model": m, "roles": roles or ["*"], "task": ends}, kind.startswith("never") and not ends) for m in models]
            continue
        product |= said.product(left, right)
        roles, thing = part_of(left, right, several), said.tied(left, right)
        ok = said.told(left, right, asked) or not product and said.also(left, right, asked) and (
            bool(roles) and (bool(found) or left == " ") or thing and bool(found) and left.endswith((" and ", " but ", " , ", " then ")))
        if not ok or (listed and tuple(models) in named_only):
            others |= set(models) if said.product(left, right) or said.unclear(left, right, asked) else set()
            continue
        joined_or |= " or " in raw
        found.append((models, roles, said.scope_of(left, right, bool(roles)), thing))
        words.append(" ".join([*left.split()[-3:], raw]))
    if product and len({m for ms, *_ in found for m in ms}) > 1:
        return None  # he writes about the models of his product
    out = _order(found, {m for ms, *_ in mentions for m in ms} - unwanted, unwanted, joined_or) if found else over
    if some:  # "dont run everything on opus", "not only opus, use sonnet too"
        over = {"model": None, "scope": "off", "among": sorted({*some, *(m for ms, *_ in found for m in ms)}, key=ORDER.index),
                "words": f"not only {' or '.join(sorted(some))}"}
        out = out if (out or {}).get("parts") else over
    if not out:
        return {"model": None, "scope": "ban", "no": [b for b, _ in no], "words": f"no {no[0][0]['model']}"} if no and not found else None
    if out.get("tied") and (more := others - {out["model"]}):  # "haiku for the readme, and the api takes opus"
        out = {"model": max({out["model"], *more}, key=ORDER.index), "scope": "part", "parts": {}}
    free = out["scope"] == "off"
    work_left = free or "parts" in out and "*" not in out["parts"]
    used = {out.get("model"), *(out.get("parts") or {}).values(), *(out.get("among") or [])}
    kept = [b if lasts or free else {**b, "task": True} for b, lasts in no if (lasts or work_left) and b["model"] not in used]
    return {"words": " … ".join(words).replace("@", "")[:120], **out, **({"no": kept} if kept else {}), **({"ends": over} if over and not free else {})}


def _order(found: list, named: set[str], unwanted: set[str], joined_or: bool) -> dict | None:
    """The mode that his orders make up together. `named`: every model in the prompt that he does not reject."""
    parts: dict[str, str] = {}
    loose: list[str] = []
    split: set[str] = set()  # two models for one kind of work, "opus for backend, sonnet for frontend": only the lead can tell them apart
    for models, roles, *_ in found:
        if len(models) == 1 and roles:
            for role in roles:
                if parts.setdefault(role, models[0]) != models[0]:
                    split.add(role) if role != "*" else parts.setdefault("critical", models[0])
        else:
            loose += [m for m in models if m not in loose and m not in unwanted]
    top = max({*named, *parts.values(), *loose}, key=ORDER.index, default=None)
    parts = {role: m for role, m in parts.items() if role not in split}
    if parts or split:
        if len(loose) == 1:
            parts.setdefault("*", loose[0])
        whole = list(parts) == ["*"] and {*named, parts["*"]} == {parts["*"]}
        return {"model": top, "scope": "turn"} if whole else {"model": top, "scope": "part", "parts": parts}
    if len(loose) == 1:
        scopes = {scope for _, _, scope, _ in found}
        if scopes == {"lead"}:
            return {"model": loose[0], "scope": "part", "parts": {}}
        scope = "project" if "project" in scopes else "only" if "only" in scopes else "turn"
        return {"model": loose[0], "scope": scope, **({"tied": True} if scope == "turn" and all(thing for *_, thing in found) else {})}
    if len(found) > 1 and all(len(models) == 1 for models, *_ in found) and any(thing for *_, thing in found):  # "use sonnet, but opus for the login page"
        rest = [models[0] for models, _, _, thing in found if not thing]
        return {"model": top, "scope": "part", "parts": {"*": rest[-1]} if rest else {}}
    if sorted(loose) == ["opus", "sonnet"] and not joined_or:
        return {"model": None, "scope": "off", "among": ["sonnet", "opus"]}
    return {"model": top, "scope": "part", "among": sorted(loose, key=ORDER.index)} if loose else None


def _asks(s: str, m: re.Match) -> bool:
    left, _, asked = around(s, m.start() + 1, m.end())
    return asked and not said.POLITE.search(left)


def effort(text: str, held: str = "usual") -> str | None:
    """The level this prompt asks for: "low" to "max", "usual" for the normal levels again, or None. `held`: the one he set before."""
    s = _tokens(text)
    return effort_words.read(s, held) or ("usual" if model_off.usual_again(s).effort else None)


# --- the mode in force -------------------------------------------------------------------------------------------- #
# "once all these changes are done deploy it": more words than a go-ahead has, and still the same work
_SAME_WORK = re.compile(r"^\W*(?:(?:ok|okay|so|bro|now|and|then) )*(?:once|after|when|as soon as) .{0,80}?\b(?:done|finished|ready|completed?|over)\b"
                        r"|\b(?:these|those|the above) (?:changes|things|points|issues|fixes|pages|screens)\b")


def note_prompt(session_id: str, cwd: str, text: str, at_work: bool = False) -> dict | None:
    """Store what this prompt says. Returns the mode in force plus `changed`, or None when there is none and nothing
    changed. After "back to normal" it returns {"model": None, "scope": "off", "changed": True}. `effort` (see effort())
    is in the answer only when this prompt changed it, `effort_unclear` when he names a level that was not understood.
    `at_work`: Claude has not finished the turn, so what he says now is about the work that is running."""
    try:
        before = _ms.active(session_id, cwd)
        level = missed = None
        if not prompt_text.is_machine_text(text):
            step, own = prompt_text.moves(text), _ms.own_level(session_id)
            was = _ms.effort(session_id) or ("max" if own == "max" else "usual")
            level = effort(text, held=was)
            want = parse(text) or unclear(text, proposals=not step)
            if want and want["scope"] == "project" and level and level != "usual":
                want["least"], level = level, None  # "all agents on opus with extra effort in this project": its agents, not this session
                _ms.set_effort(session_id, cwd, None)
            elif level:
                _ms.set_effort(session_id, cwd, level)  # also when he repeats it: he may have picked another one with /effort in between
            else:
                missed = effort_words.named(_tokens(text))
            if level == was:
                level = None
            words = prompt_text.own_words(text)
            new = step == "new" and not at_work and not _SAME_WORK.search(prompt_text.plain(words))
            if want and want.get("parts") == {} and before and before["scope"] in ("turn", "part") and before.get("parts") != {} and (not new or want["model"] in named(before)):
                want = None  # a clear word for this task stays above an unclear one
            spawn_ledger.prompt(session_id, words, not step)
            _ms.said(session_id, cwd, want, new_task=new)
        now = _ms.active(session_id, cwd)
        changed = _key(before) != _key(now)
        if now is None and not (changed or level or missed):
            return None
        out = {**(now or {"model": None, "scope": "off" if changed else None}), "changed": changed}
        return {**out, **({"effort": level} if level else {"effort_unclear": missed} if missed else {})}
    except Exception:  # noqa: BLE001 - a prompt hook never fails on this
        return None


def _key(mode: dict | None):
    return None if mode is None else (mode.get("model"), mode.get("scope"), mode.get("least"), str(mode.get("parts")), str(mode.get("among")),
                                      sorted((b["model"], *b["roles"], b["task"], *b.get("but", ())) for b in mode.get("no") or []))


def active(session_id: str, cwd: str) -> dict | None:
    """The mode in force: {"model", "scope", "since", "source"}, with `parts` or `among` for scope "part", and `no`."""
    return _ms.active(session_id, cwd)


__all__ = ["ORDER", "active", "clean", "describe", "describe_effort", "effort", "note_prompt", "parse", "unclear"]
