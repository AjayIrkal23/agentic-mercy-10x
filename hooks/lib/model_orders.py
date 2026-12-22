"""model_orders.py: the orders about models and effort that cannot be misread.

read(s, force) -> Said. `s` is lib/model_words.clean(prompt), where a model is `@opus`; `force` is what he set before. lib/model_clauses finds the clauses.

A clause counts only when every word in it is known (the lists in lib/model_words), and only when the prompt orders one model. Everything else that names a model, a level
or the usual way is left open: it changes nothing, the lead hears of it, and what the lead sets counts (lib/model_lines, scripts/model-mode.py). One unknown
word is enough: "docs can be on low effort", "the text should say opus only" and "make the plan with fable" are about something that no list of words can know.
Questions and statements ("opus is eating my limit") are neither.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from lib.model_clauses import Clause, split, states
from lib.model_mode import MODES
from lib.model_words import AGAIN, ALL, CHOOSES, END, LEVEL, LIMITS, NOT, ONLY, STATES, USE, USUAL, WORDS

MANY, LOG = 6, 30  # with more mentions than that he describes something, or it is a table or a log
LESS = ["low", "medium", "high"]


class Force(NamedTuple):
    """What he set before: the models of a mode, those he does not want, a level ("usual": none), and whether there are levels for parts of the work."""
    models: frozenset[str] = frozenset()
    banned: frozenset[str] = frozenset()
    level: str = "usual"
    parts: bool = False

    @property
    def any(self) -> bool:
        return bool(self.models or self.banned or self.level != "usual" or self.parts)

    def words(self) -> list[str]:
        level = [f"{self.level} effort"] if self.level != "usual" else ["the effort for parts of the work"] if self.parts else []
        return [" and ".join(sorted(self.models))] * bool(self.models) + [f"no {m}" for m in sorted(self.banned)] + level


class Said(NamedTuple):
    mode: dict | None = None       # what lib/model_state.said() stores
    level: str | None = None       # "low" to "max", or "usual"
    until: str | None = None       # of the level: "task", "day" or None for the session
    models: tuple[str, ...] = ()   # named and left to the lead
    levels: tuple[str, ...] = ()
    ends: bool = False             # he may want the usual way back

    @property
    def open(self) -> bool:
        return bool(self.models or self.levels or self.ends)


def _twice(has: set[str]) -> bool:
    """"Dont turn off opus only", "dont stop using opus": he refuses the refusal, so what holds goes on."""
    return bool(has & {"dont", "not", "never"} and has & (END | {"stop", "avoid", "skip"}))


def _order(c: Clause, alone: bool, force: Force) -> dict | None:
    """What a known clause says about its models: a mode, a ban, `lift` (of a ban), `end` (of what holds), or None when it is no order."""
    has, names = set(c.words), list(dict.fromkeys(c.names))
    refuses, ends = has & NOT, bool(has & END)
    end = {"model": None, "scope": "end", "models": names} if force.models & set(names) else None
    if _twice(has) or not alone and has & {"that", "those"}:  # "the hard part is the sync, give that to fable"
        return None
    if any(w[0] == "@" and a in ("the", "a", "an") and b not in ("model", "models", "agents") for a, w, b in zip(["", *c.words], c.words, [*c.words[1:], ""])):
        return None  # "the opus plan": a thing with that name
    if {"also", "too"} & has and force.models - set(names):
        return None  # beside the one that holds, or instead of it?
    if (ends or refuses) and has & (ONLY | {"mode"}):
        return end
    if "isfine" in has and set(names) <= force.banned:
        return {"model": None, "scope": "lift", "models": names}
    if "isfine" in has and has & AGAIN:
        return None  # "opus is allowed again", and he had not ruled it out: no order to run everything on it
    if refuses:
        if has & (ALL - {"anything", "anywhere"}):
            return end
        return {"no": [{"model": n, "roles": ["*"], "task": bool(has & {"this", "these", "now", "task"})} for n in names], **({"day": True} if "today" in has else {})}
    if ends:
        return end
    if len(names) > 1:
        rows = sorted(names, key=MODES.index)
        if any("|" in w for w in c.words):  # "use sonnet or opus": one of them. "Use sonnet and opus smartly" leaves the choice as it is
            return {"model": rows[-1], "scope": "part", "among": rows}
        return {"model": None, "scope": "off", "among": rows} if "only" not in has else None
    place = has & {"for", "on", "in", "with", "by", "now", "please", "bro", "today", "hereafter", "isfine", *LEVEL}
    if not (alone or has & (USE | ONLY | ALL) or c.words[0] in ("with", "on", "in", "by", "please") or c.words[0][0] == "@" and place or "isfine" in has):
        return None
    this_work = has & {"finish", "complete", "do", "done", "fix", "build", "implement"}
    lasts = has & (ONLY | {"hereafter", "today", "everywhere"}) or "everything" in has and not this_work or "all" in has and (len(has) < 4 or "agents" in has) or has & {"every", "each"} and "agents" in has
    pins = "project" in has and has & {"for", "in", "on", "always"} and not this_work
    if any(w not in WORDS and w not in LEVEL and w[0] != "@" and not w.isdigit() for w in c.words):  # "use opus only for this page"
        return {"model": names[0], "scope": "turn", "tied": True}  # it says nothing about agents that run already
    return {"model": names[0], "scope": "project" if pins else "only" if lasts else "turn", **({"day": True} if "today" in has and not this_work else {})}


def _level(c: Clause, force: Force) -> str | None:
    has, levels, held = set(c.words), list(dict.fromkeys(c.levels)), force.level
    if len(levels) != 1 or _twice(has) or not force.any and "the" in has and has & {"set", "turn", "change", "make", "put", "bring"} and not has & {"agents", "everything"}:
        return None  # "turn the effort to medium": his products call models with an effort, too
    if has & NOT or has & END and not ("enough" in has and levels[0] != held):
        return "usual" if levels[0] in (held, "max") else None
    return levels[0]


def _until(c: Clause) -> str | None:
    return "task" if {"this", "these", "task"} & set(c.words) else "day" if "today" in c.words else None


class _Usual(NamedTuple):
    models: bool = False
    effort: bool = False
    unclear: bool = False
    sure: bool = False  # he names the models or the project, or says nothing but "back to normal": only then the pin of a project goes, too


def _usual(clauses: list[Clause], force: Force) -> _Usual:
    """The usual way again. Words that name neither models nor effort count only when nothing before them is about something else."""
    before, size, got = True, sum(len(c.words) for c in clauses), _Usual()
    for c in clauses:
        has = set(c.words)
        model, effort = bool(has & {"model", "models", "agents", "routing", "models+effort"}), bool(has & {"effort", "models+effort"})
        clear = has & USUAL and (model or effort or has & (AGAIN | {"go", "goto", "switch", "everything"}))  # not "normal", "use default", "auto mode on"
        before_that = has & {"models", "models+effort", "effort"} and has & (AGAIN - {"again"}) or "unpin" in has  # not "run the agents again"
        usual = clear or before_that or model and has & CHOOSES and has & {"you", "your", "yourself", "itself", "own"}
        if (usual or has & USUAL) and not c.names and not c.levels and force.any:
            it = has & {"it", "this", "that", "them"} and has & {"make", "turn", "put", "set", "change", "keep", "bring"} and not (model or effort)
            if usual and c.known and not c.foreign and not has & NOT and (model or effort or "unpin" in has or before and not it):
                sure = model or "unpin" in has or "project" in has and bool(has & {"this", "in", "for"}) or {"back", "normal"} <= has and size <= 8
                got = _Usual(got.models or model or not effort, got.effort or effort or not (model or "unpin" in has), got.unclear, got.sure or sure)
            elif len(c.words) <= 15:
                got = got._replace(unclear=True)
        before = before and c.known
    if any(got):
        return got
    about = {"model", "models", "models+effort", "effort", "mode", "yourself", "whatever"}
    return _Usual(unclear=force.any and size <= 20 and any(about & set(c.words) for c in clauses if not c.names and not c.levels))


def read(s: str, force: Force = Force()) -> Said:
    if s.count("@") > 2 * LOG:
        return Said()
    clauses = split(s, force.level)
    named = [c for c in clauses if c.names or c.levels]
    if len(named) > LOG:
        return Said()
    found: list[tuple[Clause, dict | None, str | None]] = []
    vague: set[int] = set()  # sentences in which one mention is unclear: "use max effort and opus for the payroll" is about the payroll as a whole
    for c, then in zip(clauses, [*clauses[1:], None]):
        limited = then and then.sentence == c.sentence and not then.known and not then.names and then.words[0] in LIMITS  # "use fable but only for the plan"
        clear = c.known and not c.foreign and not limited and len(named) <= MANY
        model, level = bool(c.names) and not states(c), bool(c.levels) and not re.match(rf"(?:(?:{'|'.join(LEVEL)}|effort|mode) )+(?:{'|'.join(STATES)}) (?!off |over )", " ".join(c.words) + " ")
        got = (_order(c, len(clauses) == 1, force) if clear and model else None, _level(c, force) if clear and level else None)
        found.append((c._replace(names=c.names if model else [], levels=c.levels if level else []), *got))
        if model and not got[0] or level and not got[1]:
            vague.add(c.sentence)
    orders = [order for c, order, _ in found if order and c.sentence not in vague]
    levels = [(level, _until(c)) for c, _, level in found if level and c.sentence not in vague]
    open_models = [n for c, *_ in found if c.sentence in vague for n in c.names]
    open_levels = [x for c, *_ in found if c.sentence in vague for x in c.levels]
    if open_models or len({str(o.get("among") or o["model"]) for o in orders if o.get("scope") not in (None, "lift", "end")}) > 1:
        open_models, orders = [n for c, *_ in found for n in c.names], []  # one unclear mention, and what he means by the others is unclear, too
    if open_levels or len({level for level, _ in levels} - {"usual"}) > 1:
        open_levels, levels = [x for c, *_ in found for x in c.levels], []
    back = _usual(clauses, force)
    chosen, until = next((x for x in levels if x[0] != "usual"), levels[0] if levels else ("usual", None) if back.effort else (None, None))
    if not levels and any({"less", "lower"} & set(c.words) and {"effort", "think", "thinking"} & set(c.words) or {"think", "much"} <= set(c.words) for c in clauses if not c.foreign):
        open_levels += LESS  # "less effort for the search": how much less is for the lead to say
    mode = _joined(orders, back, force)
    left, left_levels = tuple(n for n in MODES if n in open_models), tuple(dict.fromkeys(open_levels))
    nothing_new = not chosen and (not mode or mode.get("model") in force.models)
    return Said(mode, chosen, until, left, left_levels, bool(back.unclear and nothing_new or force.any and (left or left_levels)))


def _joined(orders: list[dict], back: _Usual, force: Force) -> dict | None:
    """One result for lib/model_state.said() from the orders of one prompt."""
    of = {scope: [n for o in orders if o.get("scope") == scope for n in o["models"]] for scope in ("lift", "end")}
    modes, no = [o for o in orders if o.get("scope") not in (None, "lift", "end")], [b for o in orders for b in o.get("no", ())]
    day = {"day": True} if any(o.get("day") for o in orders) else {}
    if modes:
        best = max(modes, key=lambda o: ("off", "part", "turn", "only", "project").index(o["scope"]))
        no = [b for b in no if b["model"] not in (best.get("among") or [best["model"]])] if best["scope"] != "only" else []
        ends = list(MODES) if back.models else of["end"]
        return {**best, **day, **({"no": no} if no else {}), **({"ends": ends} if ends else {})}
    if back.models or of["end"]:
        no = [b for b in no if b["model"] not in force.models]
        how = ({} if back.sure else {"unsure": True}) if back.models else {"ends": of["end"]}
        return {"model": None, "scope": "off", **({"no": no} if no else {}), **how}
    if of["lift"]:
        return {"model": None, "scope": "lift", "models": of["lift"]}
    return {"model": None, "scope": "ban", "no": no, **day} if no else None


__all__ = ["LEVEL", "Force", "Said", "read"]
