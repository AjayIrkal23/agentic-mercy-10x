"""model_orders.py: the orders about models and effort that cannot be misread.

read(s, force) -> Said. `s` is lib/model_words.clean(prompt), where a model is `@opus`; `force` is what he set before.

A clause counts only when every word in it is known (the lists in lib/model_words), and only when the prompt orders one model. Everything else that names a model, a level
or the usual way is left open: it changes nothing, the lead hears of it, and what the lead sets counts (lib/model_lines, scripts/model-mode.py). One unknown
word is enough: "docs can be on low effort", "the text should say opus only" and "make the plan with fable" are about something that no list of words can know.
Questions and statements ("opus is eating my limit") are neither.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from lib.model_mode import MODES
from lib.model_words import (AFTER, AGAIN, ALL, ASKS, BREAK, CHOOSES, CLOSES, END, FILL, GOVERNS, IN_USUAL, LEVEL, LIMITS, NOT, ONLY, OTHERS, REASON, STARTS, STATES, TIMES, USE, USUAL,
                             VERBS, WORDS)

MANY, LOG = 6, 30  # with more mentions than that he describes something, or it is a table or a log
REACH = 60  # words around a mention that can belong to its order. It keeps the time linear, whatever he pastes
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


class _Clause(NamedTuple):
    words: list[str]
    names: list[str]
    levels: list[str]
    known: bool
    foreign: bool  # somebody else speaks, or it holds only under a condition
    sentence: int


def _is_level(t: list[str], i: int, talks: bool, held: str) -> bool:
    """`max` is a level beside "effort", a model or "agents", and a number elsewhere: "max 5 agents", "15 minutes max"."""
    if t[i] not in LEVEL or any(w.isdigit() or w in ("width", "w", "parallel") for w in t[max(0, i - 1):i] + t[i + 1:i + 2]):
        return False
    if talks or t[i + 1:i + 2] == ["mode"] or LEVEL[t[i]] == held:
        return True
    near = t[max(0, i - 12):i + 12]
    left = next((w for w in reversed(t[max(0, i - 12):i]) if w not in ONLY and w not in ("with", "at", "on", "in", "agents", "mode")), "")
    return left[:1] == "@" or bool({"agents", "everything", "all"} & set(near)) and i > 0 and t[i - 1] in ("on", "at", "to", "use", "with")


def _reach(t: list[str], a: int, b: int) -> tuple[int, int, bool]:
    """The clause around the mention t[a:b], and whether all of it is known. He leaves commas out, so a clause may begin at "use", when nothing before it
    governs that word ("the app should use"), and end where the next one begins, when nothing before that leads to it ("to fix")."""
    def known(i: int) -> bool:
        return t[i] in WORDS or t[i] in LEVEL or t[i][0] == "@" or t[i].isdigit() or i > 0 and t[i - 1] in ("this", "these") and t[i] not in STATES

    lo = a
    while lo > max(0, a - REACH) and known(lo - 1):
        lo -= 1
    left = lo == 0
    if not left and not set(t[max(0, lo - 4):lo]) & {"for", "on", "in", "at"}:  # "for the grading use opus" is about the grading
        others = {"make", "let", "lets"} & set(t[:lo])  # "make the ai use high effort", "let the checking agents use sonnet"
        starts = [i for i in range(lo, a + 1) if t[i] in STARTS and t[i - 1] not in GOVERNS and not (others or t[i - 1] == "agents" or i == lo and t[i - 1].endswith("s"))]
        left, lo = bool(starts), min(starts, default=lo)
    hi = b
    while hi < min(len(t), b + REACH) and known(hi):
        hi += 1
    right = hi == len(t)
    if not right and "let" not in t[lo:a]:  # "let @haiku check the photos" is about the photos
        order = USE | ONLY | NOT | END | {"isfine"}
        ends = [i for i in range(b, hi + 1) if t[i - 1] not in AFTER | NOT | USE and order & set(t[lo:i]) and (  # not in "the opus plan costs"
            t[i] in VERBS or t[i - 1] in CLOSES and t[i] not in AFTER or t[i] in REASON)]
        right, hi = bool(ends), max(ends, default=hi)
    return lo, hi, left and right and all(map(known, range(a, b)))


def _clauses(s: str, held: str) -> list[_Clause]:
    out: list[_Clause] = []
    talks = held != "usual" and (" effort " in s or f" {held} " in s or all(w in WORDS or w in LEVEL or w in ".,?" for w in s.split()))
    for nr, sentence in enumerate(re.split(r"(?<= [.?])(?= )", s)):
        if sentence.endswith(" ?") and not re.search(r" (?:can|could|will|would) you | please | lets | we ", sentence):
            continue
        words: list[str] = []
        for w in sentence.split():  # "use sonnet and haiku no opus": what he refuses is a clause of its own
            named = any(x[0] == "@" for x in words[-5:])
            if named and w in STATES and words[-1][0] == "@" and any(x[0] == "@" for x in words[-6:-1]):  # "sonnet only bro opus is eating my limit"
                words.insert(-1, ",")
            again = w in ("use", "run", "switch", "go", "take", "start") and (named or words[-1:] == ["no"])  # "dont use sonnet use opus", "no use opus"
            words += [","] * (w in ("no", "not", "dont", "never", "without") and named or again) + [w] * (w not in (".", "?"))
        foreign, at = set(), 0
        for i in range(len(words) + 1):
            if i < len(words) and words[i] not in BREAK:
                continue
            t, before, at = words[at:i], words[at - 1:at], i + 1
            if t and next((w for w in t if w not in FILL), "") in ASKS:  # "why are you using haiku bro use opus"
                t = t[next((k for k in range(1, len(t)) if t[k] in STARTS and t[k - 1] in CLOSES), len(t)):]
            if not t:
                continue
            if before == ["and"]:
                foreign -= TIMES
            foreign |= (OTHERS | TIMES) & set(t)
            goes = held != "usual" and {"go", "goto", "back", "switch"} & set(t) and not {"it", "this", "that"} & set(t) and all(w in WORDS or w in LEVEL for w in t)
            about_effort = bool(talks or goes or "effort" in t)  # `goes`: "too slow, go to medium"
            at_all = [k for k in range(len(t)) if t[k][0] == "@" or _is_level(t, k, about_effort, held)]
            if not at_all:
                out.append(_Clause(t, [], [], all(w in IN_USUAL or w.isdigit() for w in t), bool(foreign), nr))
                continue
            lo, hi, known = _reach(t, at_all[0], at_all[-1] + 1)
            names, levels = [n for w in t if w[0] == "@" for n in re.findall(r"@(\w+)", w)], [LEVEL[t[k]] for k in at_all if t[k] in LEVEL]
            out.append(_Clause(t[lo:hi] if known else t, names, levels, known, bool(foreign), nr))
    return out


def _states(c: _Clause) -> bool:
    """The model is what the clause speaks about: "opus is eating my limit", "sonnet failed twice"."""
    if c.words[0] == "also" or {"banned", "forbidden"} & set(c.words):  # "make sure opus is doing this" begins with "also" here
        return False
    at = max((i for i, w in enumerate(c.words) if w[0] == "@"), default=-1)
    after = next((w for w in c.words[at + 1:] if w != "agents"), "") if at >= 0 else ""
    return after in STATES or len(after) > 4 and after.endswith("ed") and after not in WORDS


def _twice(has: set[str]) -> bool:
    """"Dont turn off opus only", "dont stop using opus": he refuses the refusal, so what holds goes on."""
    return bool(has & {"dont", "not", "never"} and has & (END | {"stop", "avoid", "skip"}))


def _order(c: _Clause, alone: bool, force: Force) -> dict | None:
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


def _level(c: _Clause, force: Force) -> str | None:
    has, levels, held = set(c.words), list(dict.fromkeys(c.levels)), force.level
    if len(levels) != 1 or _twice(has) or not force.any and "the" in has and has & {"set", "turn", "change", "make", "put", "bring"} and not has & {"agents", "everything"}:
        return None  # "turn the effort to medium": his products call models with an effort, too
    if has & NOT or has & END and not ("enough" in has and levels[0] != held):
        return "usual" if levels[0] in (held, "max") else None
    return levels[0]


def _until(c: _Clause) -> str | None:
    return "task" if {"this", "these", "task"} & set(c.words) else "day" if "today" in c.words else None


class _Usual(NamedTuple):
    models: bool = False
    effort: bool = False
    unclear: bool = False
    sure: bool = False  # he names the models or the project, or says nothing but "back to normal": only then the pin of a project goes, too


def _usual(clauses: list[_Clause], force: Force) -> _Usual:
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
    clauses = _clauses(s, force.level)
    named = [c for c in clauses if c.names or c.levels]
    if len(named) > LOG:
        return Said()
    found: list[tuple[_Clause, dict | None, str | None]] = []
    vague: set[int] = set()  # sentences in which one mention is unclear: "use max effort and opus for the payroll" is about the payroll as a whole
    for c, then in zip(clauses, [*clauses[1:], None]):
        limited = then and then.sentence == c.sentence and not then.known and not then.names and then.words[0] in LIMITS  # "use fable but only for the plan"
        clear = c.known and not c.foreign and not limited and len(named) <= MANY
        model, level = bool(c.names) and not _states(c), bool(c.levels) and not re.match(rf"(?:(?:{'|'.join(LEVEL)}|effort|mode) )+(?:{'|'.join(STATES)}) (?!off |over )", " ".join(c.words) + " ")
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
