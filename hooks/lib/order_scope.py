"""order_scope.py: does his order reach what a call works on? "Restart the worker" is no word for the database, "delete the codex branches" none for `release/1.4`.

    targets(command)                       the names a line starts, stops or removes: containers, services, units, processes, branches, volumes, buckets
    covers(words, command)                 False when the words name something else than the call works on. In doubt True: the kind of change was judged before (`order_words.py`)
    of_the_points(points, kind, ..)        "1 yes 2 no" (`answers.py`): his word at the point which this call belongs to

``words``: his own, and Claude's question or offer when he only said yes to it.
"""
from __future__ import annotations

import re

from lib.live_words import about
from lib.on_hold import puts_off
from lib.order_words import goes_ahead, offers, reads, refuses, says_do_so
from lib.prompt_text import own_words

_VERBS = r"(?:re)?start|stop|rm|remove|kill|pause|unpause|update|delete|reload|up|down|disable|enable|mask|try-restart|reload-or-restart"
_NAMED = re.compile(  # program, verb, names
    rf"\bdocker(?:\s+container)?\s+(?:{_VERBS})\s(?P<docker>[^\n;|&\"')]*)"
    rf"|\bdocker(?:\s+|-)compose\s+(?:(?:-[fp]|--file|--project-name|--profile|--env-file)[= ]\S+\s+|--?[\w-]+\s+)*(?:{_VERBS})\b(?P<compose>[^\n;|&\"')]*)"
    r"|\bdocker\s+volume\s+(?:rm|remove)\s(?P<volume>[^\n;|&\"')]*)"
    rf"|\bsystemctl\s+(?:--?\S+\s+)*(?:{_VERBS})\s+(?P<unit>[^\n;|&\"')]*)|\bservice\s+(?P<service>[\w@.-]+)\s+(?:{_VERBS})\b|\bpm2\s+(?:{_VERBS})\s+(?P<pm2>[^\n;|&\"')]*)"
    r"|\bkubectl\s[^\n;|&]{0,200}?\b(?:rollout\s+restart|scale|delete|drain|set\s+image)\s+(?:deploy\w*|pods?|po|sts|statefulsets?|svc|services?|ds|daemonsets?|jobs?|cronjobs?|node)[/ ]+(?P<kube>[\w.-]+)"
    r"|\bgit\s+push\s+\S+\s+(?:--delete|-d)\s+(?P<branch>[^\n;|&\"')]*)|\bgit\s+push\s+\S+\s+:(?P<gone>[\w./-]+)|\b(?:aws\s+s3\s+rb|mc\s+rb|gsutil\s+rb)\s+(?:--?\S+\s+)*(?:\w+://)?(?P<bucket>[\w./-]+)")
_UPDATE = re.compile(r"docker(?:\s+container)?\s+update\b")
_TAKES_A_VALUE = frozenset("-t --time --timeout --wait-timeout -s --signal --pull --scale".split())  # `docker update` has no other options
_A_NAME = re.compile(r"[A-Za-z0-9][\w./@-]*")
_COLLECTION = re.compile(r"\bdb\.(?!getSiblingDB|getCollection|adminCommand|runCommand|dropDatabase|auth|getName)(\w+)\.\w+\(|\bgetCollection\(\s*\\?[\"'](\w+)|\b(?:delete\s+from|truncate(?:\s+table)?|drop\s+table(?:\s+if\s+exists)?|insert\s+into)\s+[\"`]?(?:\w+\.)?(\w+)"
                         r"|\bupdate\s+[\"`]?(?:\w+\.)?(\w+)[\"`]?\s+set\b", re.I)

_WORD = re.compile(r"[a-z0-9]+")
_KINDS = {  # what a name or a word of his stands for
    "db": "db database databases mongo mongodb mongod postgres postgresql pg pgsql mysql mysqld mariadb redis clickhouse elastic elasticsearch meili meilisearch rabbitmq minio sqlserver".split(),
    "worker": "worker workers queue queues job jobs cron scheduler consumer mailer notify notifier".split(),
    "api": "api apis backend be".split(),
    "web": "web frontend fe ui www nextjs client".split(),
    "proxy": "nginx traefik caddy proxy haproxy".split()}
_KIND_OF = {word: kind for kind, names in _KINDS.items() for word in names}
_WHOLE_APP = re.compile(r"\b(?:apps?|application|site|website|system|portal|platform)\b")  # all of it but its data
_ALL = re.compile(r"\b(?:all|every\w*|both|whole|entire|stack|containers|services)\b")
_ONLY_OLD = re.compile(r"\b(?:old|unused|exited|stopped|duplicate)\b")
_TWO_WORDS = re.compile(r"\bback end\b|\bfront end\b")
_NAMES_NOTHING = frozenset("old new the my our this that it on in at to from server prod production dev live and all test main data app 1 2 3 v1 v2".split())
_IDENTIFIER = re.compile(r"`([\w.-]{3,60})`|\b(?:collection|table)\s+[`\"']?([\w.-]{3,60})")
_HARDEST_FIRST = ("delete", "stop", "rows", "change", "release")
MAX = 20_000


def _tokens(text: str) -> set[str]:
    words = set(_WORD.findall(re.sub(r"([a-z])([A-Z])", r"\1 \2", text[:MAX]).lower().replace("_", " ")))
    return words | {w[:-3] + "y" if w.endswith("ies") else w[:-1] for w in words if len(w) > 3 and w.endswith("s")}


def _kinds(tokens) -> set[str]:
    return {_KIND_OF[t] for t in tokens if t in _KIND_OF}


def _marks(texts: list[str]) -> set[str]:
    """The words of these texts, and what kind of program they name."""
    words = set().union(*map(_tokens, texts))
    return words | {f"a {kind}" for kind in _kinds(words)}


def targets(command: str) -> list[str]:
    found = []
    for m in _NAMED.finditer(command[:MAX]):
        words, names, all_take_one = next(filter(None, m.groupdict().values()), "").split(), [], bool(_UPDATE.match(m.group()))
        if any("$" in w or "`" in w for w in words):
            continue  # nobody can say here what a variable holds
        for before, word in zip(["", *words], words):
            a_value = before.startswith("-") and "=" not in before and (all_take_one or before in _TAKES_A_VALUE)
            if not a_value and _A_NAME.fullmatch(word) and not re.fullmatch(r"[0-9a-f]{12,64}", word):
                names.append(word.removesuffix(".service"))
        found += names
    return list(dict.fromkeys(found))[:50]


def of_the_points(points: list[tuple[str, str]], kind: str, target: str, command: str) -> str:
    """What he answered to the points about this kind of change. A "no" to something harder ("drop the index?") closes a smaller kind only when no other point got a "yes".
    With a "yes" and a "no" for one kind the words on the line decide, and without one that tells them apart it is a no. A deletion that he left open, or wants
    explained first, is a no too."""
    yes, no, harder = [], [], []
    for his, item in points:
        own, offer = own_words(his), item if "?" in item else re.sub(r"[.:](?=\s|$)", "?", item) + "?"  # what he answers with yes was an offer, its question if it has one
        main, alone = next((k for k in _HARDEST_FIRST if offers(offer, k)), ""), reads(own, kind, "", False, target)
        verdict = alone or reads(own, kind, item, True, target) or (
            "no" if refuses(own) or puts_off(own) or kind == main == "delete" and not goes_ahead(own) else "yes" if goes_ahead(own) or says_do_so(own) else "")
        if alone or main == kind or offers(offer, kind, target if verdict == "yes" else "") or says_do_so(own) and about(item, kind):
            (yes if verdict == "yes" else no if alone or main == kind else harder).append(item) if verdict else None
    if yes and no:
        line, wanted, refused = _marks([command]), _marks(yes), _marks(no)
        return "yes" if len((wanted - refused) & line) > len((refused - wanted) & line) else "no"
    return "no" if no or harder and not yes else "yes" if any(covers(item, command) for item in yes) else ""


def covers(words: str, command: str) -> bool:
    words, names = words[:MAX].lower(), targets(command)
    said = _tokens(words) | {part.replace(" ", "") for part in _TWO_WORDS.findall(words)}
    asked_for, for_all = _kinds(said), bool(_ALL.search(words))
    for name in names:
        kinds = _kinds(_tokens(name))
        if "db" in kinds:
            if "db" not in asked_for and (not for_all or _ONLY_OLD.search(words)):
                return False  # a database wants to be named, or everything
        elif kinds and asked_for and not kinds & asked_for and not for_all and not _WHOLE_APP.search(words):
            return False  # "restart the worker" is no word for the api
    named = [name for name in names if name.lower() in words or (_tokens(name) - _NAMES_NOTHING - _KIND_OF.keys()) & said]
    if named and len(named) < len(names):
        return False  # he named some of them: the others are no part of it
    touched = {name.lower() for m in _COLLECTION.finditer(command[:MAX]) for name in m.groups() if name} if not names else set()
    meant = {name.lower() for m in _IDENTIFIER.finditer(words) for name in m.groups() if name} if touched else set()
    return not meant or bool(set().union(*map(_tokens, touched)) & (said - _NAMES_NOTHING))


__all__ = ["targets", "covers", "of_the_points"]
