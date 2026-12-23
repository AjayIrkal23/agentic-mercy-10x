"""git_bans.py: he said "dont push" or "dont commit" in the running task. For `commit-gate.py`: a push to a dev branch and a commit of the main session need no word of his else.

    stands(payload, act, to_dev)   ("no", his words) until he takes it back with "ok push", "deploy it" or a yes to "Shall I push?"; ("ask", his words) for "ask me before you
                                   commit"; else ("", "")
"""
from __future__ import annotations

import re

from lib import owner_word
from lib.bans import one_spelling
from lib.order_words import found, goes_ahead, held, offers, parts, reads
from lib.places import only_prod
from lib.prompt_text import own_words
from lib.typed_text import typed
from lib.verb_use import is_order

_ALL_OF_IT = re.compile(  # "dont push", "dont commit it yet", "dont push the changes to dev"; not "dont commit the env file"
    r"\s*(?:(?:it|them|this|that|these|those|anything|everything|and push|or push|(?:(?:the|my|your|our|any|all|these|those) )*(?:changes?|code|work|files|stuff)|kar\w*)\b\s*)?"
    r"(?:(?:to|on|in) (?:the )?(?:dev\w*|staging|git|github|remote|origin|repo|server|branch|main|master|prod\w*)\b\s*)?"
    r"(?:(?:directly|now|yet|today|for now|please|bro|again|by yourself|on your own|before|until|till|unless|without|because|since|ok|as|so|if|when|once|after|i|only|just|kar\w*|abhi|mat|nahi\w*|na|tomorrow|first|and|or|but|then|let)\b|\W*$)")


def _last_word(own: str, act: str, to_dev: bool) -> str:
    said = ""
    for clause, question, sentence, at in parts(one_spelling(own)):
        for m in found(f"a {act}", clause) if not question else ():
            how = held(clause, m, sentence, at) if not only_prod(clause, m, "dev" if to_dev else "") else "maybe"  # "dont push to main"
            if how in ("no", "ask") and _ALL_OF_IT.match(clause, m.end()):
                said = how
            elif not how and is_order(clause, m):
                said = "yes"
    return said


def _quote(text: str, act: str, to_dev: bool) -> str:
    """The words around the act: he types without marks, so his sentence can be the whole message."""
    words = text.split()
    near = (" ".join(words[max(0, i - 7):i + 7]) for i in [i for i, word in enumerate(words) if act in word.lower()][:20])
    return next((part for part in near if _last_word(own_words(part), act, to_dev) in ("no", "ask")), " ".join(words))[:120]


def stands(payload: dict, act: str, to_dev: bool = False) -> tuple[str, str]:
    for message in owner_word.of_the_task(payload):
        own, offered = own_words(message.text), (message.asked or message.said_before)[-1500:]
        said = _last_word(own, act, to_dev)
        if said in ("no", "ask"):
            return said, _quote(typed(message.text), act, to_dev)
        if said or reads(own, act, offered, message.answer) == "yes" or goes_ahead(own) and offers(offered, act):
            break
    return "", ""


__all__ = ["stands"]
