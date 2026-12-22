"""model_clauses.py: the clauses of a prompt, and whether every word of them is known.

split(s, held) -> [Clause]. `s` is lib/model_words.clean(prompt), where a model is `@opus`; `held` is the level that he set before, "usual" when he set none.
Questions are left out. What a clause orders is for lib/model_orders.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from lib.model_words import AFTER, ASKS, BREAK, CLOSES, END, FILL, GOVERNS, IN_USUAL, LEVEL, NOT, ONLY, OTHERS, REASON, STARTS, STATES, TIMES, USE, VERBS, WORDS

REACH = 60  # words around a mention that can belong to its order. It keeps the time linear, whatever he pastes


class Clause(NamedTuple):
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


def split(s: str, held: str) -> list[Clause]:
    out: list[Clause] = []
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
                out.append(Clause(t, [], [], all(w in IN_USUAL or w.isdigit() for w in t), bool(foreign), nr))
                continue
            lo, hi, known = _reach(t, at_all[0], at_all[-1] + 1)
            names, levels = [n for w in t if w[0] == "@" for n in re.findall(r"@(\w+)", w)], [LEVEL[t[k]] for k in at_all if t[k] in LEVEL]
            out.append(Clause(t[lo:hi] if known else t, names, levels, known, bool(foreign), nr))
    return out


def states(c: Clause) -> bool:
    """The model is what the clause speaks about: "opus is eating my limit", "sonnet failed twice"."""
    if c.words[0] == "also" or {"banned", "forbidden"} & set(c.words):  # "make sure opus is doing this" begins with "also" here
        return False
    at = max((i for i, w in enumerate(c.words) if w[0] == "@"), default=-1)
    after = next((w for w in c.words[at + 1:] if w != "agents"), "") if at >= 0 else ""
    return after in STATES or len(after) > 4 and after.endswith("ed") and after not in WORDS


__all__ = ["Clause", "split", "states"]
