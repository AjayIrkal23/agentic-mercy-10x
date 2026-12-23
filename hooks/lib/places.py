"""places.py: which system a sentence means, dev or production. For `order_words.py`.

"Push all the changes to dev" orders no push to `main`, and "deploy to dev and dont deploy to prod" is an order for one of the two. Until 2026-12-23 both opened production: the place
was looked for in the whole clause, and "all", "both" and "everything" counted as one. Now it is looked for in the words that belong to the verb, and in the clause only when they name none.

    meant(clause, m, target, ..)   is an order at ``m`` one for the system that the call names? ``keep_off``: he has said elsewhere that production is to be left alone. ``before``: the
                                   sentence that can say what "it" is
    only_prod(clause, m, target)   a ban at ``m`` is about production, and the call goes to dev
"""
from __future__ import annotations

import re
from functools import lru_cache

from lib.bans import KEEP_OFF, OF_PROD, SPARED
from lib.on_hold import WAITS_FOR
from lib.verb_use import AN_ACT

_DEVS = "dev|development|staging|sandbox"
DEV, PROD = (re.compile(rf"(?<![a-z])(?:{names})(?![a-z])") for names in (_DEVS, "prod|production"))
ALSO_PROD = re.compile(  # "make it live in dev" and "push both files to dev" are about dev
    rf"\b(?:prod|production|main|master|everywhere)\b|\blive\b(?! (?:in|on|at|to) (?:the )?(?:{_DEVS})\b)|^\W*(?:both|all)\W*$|\bboth (?:environments?|servers?|places|branches|of them)\b"
    r"|\b(?:to|on|in|into) (?:the )?(?:release|both|all)\b(?=\W*$| (?:of them|environments?|servers?|places|branch(?:es)?|now|and|also|too|please|bro)\b)|\b(?:and|also) (?:in |on )?the (?:normal|real|actual)\b")
A_PLACE = re.compile(rf"{DEV.pattern}|{ALSO_PROD.pattern}")
ONLY_WHERE = re.compile(r"\W*(?:(?:dev|development|staging|prod|production|main|master|live|on|to|in|the|and|both|now|also|too|as well|pls|please|bro|first|then)\b\W*)+")  # nothing but where, and when
_NOT_THERE = re.compile(r"\b(?:not|never|except|no) (?:(?:in|on|to|at|into|for) )?(?:the |my )?(?:main|master|prod|production|live)\b")
_LATER_THERE = re.compile(rf"\b(?:main|master|prod|production|live)\b (?:only )?{WAITS_FOR}")  # "to dev now, and to prod tomorrow"


def _part(clause: str, m: re.Match) -> str:
    """The verb with its object and its place, up to the next act."""
    act = AN_ACT.search(clause, m.end())
    return clause[m.start():act.start() if act else None]


@lru_cache(maxsize=64)  # each verb of a clause asks about the whole of it
def _names(text: str) -> tuple[bool, bool]:
    for spared in (KEEP_OFF, SPARED, _NOT_THERE, _LATER_THERE):
        text = spared.sub(" ", text)
    return bool(DEV.search(text)), bool(ALSO_PROD.search(text))


def meant(clause: str, m: re.Match, target: str, keep_off: bool = False, before: str = "") -> bool:
    if target != "prod":
        return True
    named = map(_names, (_part(clause, m), clause, before))  # "commit and push it to dev"; "The dev api hangs. Restart it?"
    dev, prod = next((places for places in named if any(places)), (False, False))
    return prod or not dev and not keep_off


def only_prod(clause: str, m: re.Match, target: str) -> bool:
    if target != "dev":
        return False
    part = _part(clause, m)
    part = part if A_PLACE.search(part) else clause
    return bool(OF_PROD.search(part)) and not DEV.search(part)


__all__ = ["ALSO_PROD", "A_PLACE", "DEV", "ONLY_WHERE", "PROD", "meant", "only_prod"]
