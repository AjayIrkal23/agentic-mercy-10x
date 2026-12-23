"""order_words.py: what a sentence orders, for the gates in front of what has no undo or runs in production. `owner_word.py` decides whose sentence it is and
how long it holds. The kinds that belong together, from the easiest to undo to the hardest:

  release   deploy, start, restart
  change    settings on a server or at a hosting service; a deploy brings them along
  rows      what stands in a database there: "deploy it" does not open that
  stop      take something down
  delete    remove data, a service or a file on a server

A word counts when it is an order and its object holds data or runs somewhere: "delete the old container" does; "fix the dropdown", "the delete button does
nothing" and "hope it is clear to you" do not. `tests/test_owner_word.py` holds the kinds of sentences that taught it.
"""
from __future__ import annotations

import re
from typing import Iterator

from lib.bans import A_RUN, KEEP_OFF, OF_PROD, SPARED, ban_at, first_free, free_part, hands_off, keeps_secret, near, one_spelling, suggested, takes_back
from lib.live_words import DATA, LIVE, OF_A_PAGE, WORK_KINDS, kept, live, named_there, operation, running, works
from lib.on_hold import WITHOUT_ME, another_day, not_yet, puts_off, refuses, taken_back
from lib.order_verbs import VERBS
from lib.places import A_PLACE, ALSO_PROD, DEV, ONLY_WHERE, PROD, meant, only_prod
from lib.prompt_text import clauses
from lib.typed_text import unquoted
from lib.verb_use import ONLY_NOUNS, doubted, is_order, thing, without_faults

_OPENED_BY = {"stop": ("stop", "delete"), "release": ("release", "restart", "stop"), "change": ("release", "toggle", "delete", "stop"), "rows": ("data", "toggle", "delete")}
# "restart the worker" and "delete the old container" are no word for the firewall, and none for the rows of a database
_ONLY_WITH = {("change", "delete"): re.compile(r"\b(?:envs?|variables?|ports?|firewall|ufw|domains?|dns|ssl|certificates?|proxy|nginx|traefik|cron\w*|rules?|limits?|settings?|config\w*|secrets?|keys?|access|webhooks?)\b"),
              ("rows", "delete"): re.compile(rf"{DATA.pattern}|\b(?:users?|accounts?|tenants?|compan(?:y|ies)|orders?|invoices?|products?|logs?|backups?|dumps?|restore)\b")}
_ONLY_WITH |= {("change", "stop"): _ONLY_WITH["change", "delete"], ("rows", "toggle"): _ONLY_WITH["rows", "delete"]}
_ALONE = frozenset({"release", "data", "money", "send", "serve", "commit", "push", "secret"})  # the verb says enough, unless its object is a part of a page
_SURE = re.compile(r"(?:re)?-?deploy|go(?:ing)? live|cut ?over|roll|commit|pull request")  # nothing on a page is meant by these
_CODE = re.compile(r"\b(?:prs?|pull requests?|branch(?:es)?|main|master|dev|prod|production|github|repo|code|changes)\b")  # what is merged when it is no video
_GOES_OUT = re.compile(r"\b(?:deploy\w*|push\w*|releas\w*|merg\w*|live|prod|production)\b")
_MEANWHILE = re.compile(r"\b(?:while|during) $")  # "missed nothing while merging" is no ban
_LEADS = re.compile(r"\b(?:forward|redirect|route|point)\w*\b")  # "one more thing in coolify: who opens a, forward them to b"
_CARRIES_OUT = re.compile(r"\b(?:release|apply|approve|update|run|fix|correct|set|merge|import|move)\b")
_OUTAGE = re.compile(r"\b(?:down|offline|crash\w*|unreachable|bad gateway|50[234]|not (?:opening|loading|reachable|coming up))\b")
_REPAIR = re.compile(r"\b(?:fix\w*|solve|resolve|restore|repair|bring|asap|urgent\w*|do something)\b")
_NOT_YET = re.compile(r"\b(?:(?:is|are|was|were|has|have|it's)\s+(?:(?:still|also|even)\s+)?not|isn't|aren't|wasn't|hasn't|haven't)\s+(?:(?:yet|been|even)\s+){0,2}$")  # "it is not deployed yet" is news
_SHOWN_THERE = re.compile(r"\b(?:from|on|in|of) (?:the |my |our |this |that )?(?:[\w-]+ )?(?:web ?site|site|app|application|portal|platform)\b")  # "on my website is a banner remove it"
_SOMETHING_ELSE = re.compile(r"\s+(?!(?:exist|runn|remain)ing\b)\w{2,}ing\b")  # "stop loading all rows at once", "stop going live"
_COMPLAINS = re.compile(r"\b(?:why (?:did|do|have|are|were|would) (?:you|u)|who (?:told|asked) (?:you|u)|(?:when |why )?did i (?:ask|say|tell)|have i (?:asked|said|told))\b(?! (?:still |also |even )?(?:not|never|wait\w*|ask\w*|stop\w*|paus\w*)\b)")  # "why did you deploy it", not "why are you waiting, deploy it"
_HOLD_ON = re.compile(r"\s+(?:i|we|you|u|why|what|who|no|wait|bro)\b")  # "stop i didnt say deploy"
_VERB_AND_IT = re.compile(r"\b(?:fix|correct|add|update|change|set|insert|import|restore|move|edit|modify) (?:it|them|this|that|these|those)\b")
_COUNTED = re.compile(r"\b(?:\d[\w.,]*|one|two|three|four|five|exactly|only|duplicates?|duplicated)\b")
_TOLD = re.compile(r"(?:\b(?:recommend|suggest|advis|propos)\w*|(?<!\bi )(?<!\bwe )\b(?:said|says|told|asked|asks|wrote|writes|mentioned))\b (?:\w+ ){0,4}$")  # "the client asked us to delete .."
_LATER = re.compile(r"\b(?:once|after|when|then|at the end|finally|tonight|later)\b")
_GO = re.compile(r"^\W*(?:yes+|yeah|yep|yup|ya+|ok(?:ay)?|sure|go+|do it|do that|do this|do all|proceed|continue|confirm\w*|approved?|haa?n"
                 r"|carry on|start|both|all)\b")
_YES = re.compile(r"^\W*(?:yes+|yeah|yep|yup|ya+|sure|confirm\w*|approved?|haa?n|do (?:it|that|this|all|both))\b")
_NO_DELAY = re.compile(r"^\W*(?:don't|no need to) (?:ask|wait|worry|stop)\b(?: (?:me|for (?:me|it|that)|again|now))*\W*(?:(?:and|just)\s+)?")  # "dont ask, do it"
# what may stand in a go-ahead beside filling words: "ok go with option 2", "go ahead with the deletion"
_PLAN = re.compile(r"\b(?:carry|on|deletion|removal|clean ?up|restart|deploy\w*|release|rollout|migration|backfill|changes?|fix(?:es)?|plan|proposal|recommend\w*|suggest\w*|options?|steps?|phases?|points?|\d+)\b")
_DO_SO = re.compile(r"\b(?:do|implement|apply|finish) (?:it|this|that|thus|so|all|them)(?: like (?:that|this))?(?: (?:please|now|bro|properly|fast|then|also))*\W*$|\bdo (?:it|this) like (?:that|this)\b")  # below a proposal he pasted
_FILLING = re.compile(r"\b(?:yes+|ya+|yeah|yep|ok(?:ay)?|sure|please|bro|now|and|then|also|just|go|ahead|do|can|could|you|i|want|need|to|it|its|them|that|this|those|these|all|everything|both|of|fully|completely|properly"
                      r"|shall|may|me|ready|recommend|would|permanently|if|needed|from|there|here|too|once|again|first|for|me|the|a|rest|lets?|will|should|be|done|start|with|every|single|one|thing|things|up|out|off|asap|fast"
                      r"|proceed|continue|approved?|perfect|fine|great|good|nice|correct|agreed?)\b")
_PROPOSES = re.compile(r"\?|\b(?:shall|should|may|can) i\b|\b(?:do you )?want me to\b|\bok(?:ay)? to\b|\bsay (?:the word|yes|go|push|deploy)\b|\bwait\w* (?:for|on)\b|\byour (?:ok|word|go|yes|approval)\b|\bi(?: \w+)? recommend\b|\bmy recommendation\b|^\W*recommend(?:ed|ation)?\b|\bi(?:'d| would)\b|\bready to\b"
                       r"|\bnext(?: step)?s?:|\bneeds? you")
_OTHERS_SAY = re.compile(r"(?:\b(?:recommends|suggests|advises|proposes|says|asks|wants|writes|tells|mentions)|\b(?:he|she|they|client|customer|manager|boss|team|support|\w+s) (?:\w+ ){0,2}"
                         r"(?:recommend|suggest|advise|propose|say|said|told|asked|want|wrote|mentioned|plan)(?:ed)?)\b[^?]{0,80}$")  # "they recommend to delete .."


_SENTENCE = re.compile(r"(?<=[?!\n])|(?<=\.)(?=\s)")


def found(name: str, text: str):
    return re.finditer(rf"\b(?:{VERBS[name]})(?![\w-])", text)


def _left(text: str) -> str:
    """What a sentence holds beside filling words."""
    return _FILLING.sub("", text).strip(" '.,?!:\n-")


def _bare(sentence: str, m: re.Match) -> bool:
    """The verb at ``m`` has no object of its own here: "delete them", "restart it?". What it means stands in front."""
    return not _left(sentence[:m.start()] + " " + sentence[m.end():])


def _opens(clause: str, name: str, m: re.Match, context: str, answer: bool) -> bool:
    rest = clause[m.end():]
    if name not in _ALONE:
        what, near = thing(clause, m), clause[max(0, m.start() - 100):m.end() + 140]
        what = what if _left(_COUNTED.sub(" ", what)) else ""  # "it", "these two", "exactly the 96"
        if name in ("restart", "stop"):
            return not (name == "stop" and _SOMETHING_ELSE.match(rest)) and running(what, near, context.lower()) or name == "restart" and named_there(what, near)
        if what and not answer:
            return kept(what, near, clause)
        return live(_SHOWN_THERE.sub(" ", near) if name == "delete" else near, clause) or live(context.lower()) and (answer or not _left(_COUNTED.sub(" ", clause[:m.start()] + rest)))
    if m.group().startswith("merg"):
        return _bare(clause, m) or bool(_CODE.search(clause))
    return bool(_SURE.match(m.group())) or not OF_A_PAGE.search(rest) or bool(LIVE.search(rest))


def _stops_only_work(clause: str, m: re.Match, kind: str, ban: str) -> bool:
    """"Dont stop when i sleep" forbids nothing, and "stop it" or "stop the deployment" is no word for a deploy."""
    what = thing(clause, m)
    return m.group() == "stop" and bool(_HOLD_ON.match(clause, m.end())) or bool(ban) and (not what.strip() or bool(_SOMETHING_ELSE.match(clause, m.end()))) or kind != "stop" and not _left(A_RUN.sub(" ", f"{' '.join(m.group().split()[1:-1])} {what}"))


def parts(text: str) -> Iterator[tuple[str, bool, str, int]]:
    """(clause, does it ask, its sentence, where it stands in it)"""
    for sentence in _SENTENCE.split(text):
        at = 0
        for clause, question in clauses(sentence):
            at = max(at, sentence.find(clause, at))
            yield clause[:3000], question, sentence, at  # nobody types a longer one, but a log without marks may be one


def held(clause: str, m: re.Match, sentence: str, at: int, anywhere: bool = False) -> str:
    """"no" or "maybe": forbidden (`bans.py`). "ask": he wants to be asked first, or it is for another day (`on_hold.py`); "dont deploy without my ok" is that, too."""
    ban, doubt = ban_at(clause, m, anywhere), doubted(clause, m)
    if ban == "no" and WITHOUT_ME.match(sentence, at + m.end()) or not ban and doubt in ("", "maybe") and not_yet(clause, m, sentence, at):
        return "ask"
    return ban or doubt


def reads(own: str, kind: str, context: str = "", answer: bool = False, target: str = "", given: bool = False) -> str:
    """'yes', 'no', 'ask' (not now, or not without him) or '' for his own words in one message. ``context`` is what Claude had written before it: it can say what "them" are, never give the order.
    ``target``: "dev" or "prod" when the call names one of them. "Only dev" forbids what does not say that it is dev, and "deploy to dev" opens no production.
    ``given``: somebody else's text, and he said "do this" about it."""
    own = one_spelling(own)
    own = suggested(own) if kind in ("release", "change", "push", "commit") else own
    back = None if given else taken_back(own, kind)
    if back:  # "deploy it. no wait": what stood in front of it is forbidden now, what stands behind it counts
        before, after = (_reads(part, kind, context, answer, target, given) for part in back)
        return after or ("no" if before else "")
    return _reads(own, kind, context, answer, target, given)


def _reads(own: str, kind: str, context: str, answer: bool, target: str, given: bool) -> str:
    sure, agreed = without_faults(own), says_do_so(own)  # "it is not coming in prod" forbids nothing
    keep_off = target == "prod" and KEEP_OFF.search(sure)
    verdict, ordered = "no" if keep_off or hands_off(sure, kind, target) else "", set()
    for clause, question, sentence, at in parts(re.sub(r"\s[+&]\s", ", ", own)):
        wish, waiting = " should " in clause and _LEADS.search(clause), []  # "if someone opens a, it should forward them to b"
        first, why = _OPENED_BY.get(kind, (kind,))[0], question and _COMPLAINS.search(clause)
        if why and any(len(clause[why.end():m.start()].split()) <= 3 and _opens(clause, first, m, context, answer) and not only_prod(clause, m, target) for m in found(first, clause) if m.start() >= why.end()):
            verdict = verdict or "ask"
        if question and not wish:
            continue
        for name in _OPENED_BY.get(kind, (kind,)):
            only = _ONLY_WITH.get((kind, name))
            if only and not only.search(clause) and not only.search(context.lower()):
                continue
            for m in found(name, clause):
                before, ban = near(clause, m), held(clause, m, sentence, at, anywhere=name == "secret" or m.group() in ONLY_NOUNS)
                if _MEANWHILE.search(before) or m.group().endswith("ed") and _NOT_YET.search(before) or name == "stop" and _stops_only_work(clause, m, kind, ban) or not meant(clause, m, target, keep_off):
                    continue
                if ban in ("no", "ask"):  # "dont push to main" is no word against dev, and "close the chat and dont start it again" none against a server
                    of_prod = only_prod(clause, m, target)
                    if not of_prod and (name in (kind, "release") or name in ("restart", "data") and _opens(clause, name, m, context, answer)):
                        verdict = ban if ban == "no" else verdict or ban
                    ordered -= {name} if (takes_back(clause, m) if ban == "no" else target == "prod" and OF_PROD.search(clause)) and not of_prod else set()
                    waiting.append(clause[m.start():])
                if not ban and (name == "secret" or is_order(clause, m, agreed)) and _opens(clause, name, m, context, answer) and (
                        given or agreed or not _TOLD.search(before)):  # "the client asked to delete the old rows, do it"
                    ordered.add(name)
        whole = kind in (*WORK_KINDS, "stop") and operation(clause)
        whole = whole if whole and meant(clause, whole, target, keep_off) else None
        if whole and not (ban := held(clause, whole, sentence, at)) and (
                whole.group() == "downtime" or is_order(clause, whole) and not _TOLD.search(near(clause, whole))):  # "I have asked the clients for 30 min of downtime"
            return "yes"
        verdict = verdict or (ban if whole and ban in ("no", "ask") else "")
        about = own[:2000] if _LEADS.search(clause) or kind == "rows" and not _left(_VERB_AND_IT.sub(" ", clause, count=1)) else clause  # "some entries are missing in production, add them"
        named = {m.start() for m in works(clause, kind, SPARED.sub(" ", free_part(about, waiting)))}  # the thing that runs stands in what is not forbidden
        for m in works(clause, kind, about):
            ban = held(clause, m, sentence, at)
            if not meant(clause, m, target, keep_off) or ban in ("no", "ask") and only_prod(clause, m, target):
                continue
            if not ban and m.start() in named and (wish or is_order(clause, m)) and not _TOLD.search(near(clause, m)):
                return "yes"
            if ban in ("no", "ask") and kind != "release" and LIVE.search(clause[max(0, m.start() - 60):m.end() + 60]):  # "dont change the env on the server" is no word against a deploy
                verdict = verdict or ban
    if ordered:
        return "no" if kind == "secret" and keeps_secret(own) else "yes"
    if kind in ("release", "change") and not verdict and not given and len(own.split()) <= 50 and _OUTAGE.search(own) and first_free(_REPAIR, own) and not OF_A_PAGE.search(own):
        return "yes"  # "the site is down, fix it fast"
    if kind == "rows" and answer and not verdict and DATA.search(context.lower()) and any(first_free(_CARRIES_OUT, c) and not q for c, q in clauses(own)):
        return "yes"  # "Release the held-back records?" - "release the 18 now"
    if kind in ("release", "push") and not verdict and ONLY_WHERE.fullmatch(own) and _GOES_OUT.search(context.lower()) and (ALSO_PROD if target == "prod" else A_PLACE).search(own):
        return "yes"  # "Say "prod" if you want it there too." - "prod"
    return verdict


def asks_him(text: str) -> bool:
    """The end of a text of Claude asks him for something: a question, "say push", "waiting for your ok"."""
    return bool(_PROPOSES.search(unquoted(text[-1500:]).lower()))


def offers(text: str, kind: str, target: str = "") -> bool:
    """This text of Claude offers that kind of change: "The worker container hangs. Restart it?" The sentence that offers has to name the act; only for "it" does
    the sentence before say what it is about. So "yes" to one question opens nothing that stands beside it, nor what Claude only quotes, and "Deploy to dev?" no production."""
    before = ""
    for sentence in _SENTENCE.split(one_spelling(unquoted(text))):
        if not sentence.strip():
            continue
        if _PROPOSES.search(sentence):
            asks_for_it = not _left(_PROPOSES.sub(" ", sentence))
            if asks_for_it:
                sentence, before = before, ""  # "I can delete the old images to free 20 GB. Should I?"
            for name in _OPENED_BY.get(kind, (kind,)):
                only = _ONLY_WITH.get((kind, name))
                for m in found(name, sentence) if not only or only.search(before + sentence) else ():
                    if not ban_at(sentence, m) and not another_day(sentence, m) and meant(sentence, m, target, before=before) and (asks_for_it or not _OTHERS_SAY.search(sentence[:m.start()])) and _opens(sentence, name, m, before, False):
                        return True
            verb = next((m for m in works(sentence, kind, before + sentence) if not ban_at(sentence, m) and meant(sentence, m, target, before=before)), None) if not OF_A_PAGE.search(sentence) else None
            if verb and (asks_for_it or not _OTHERS_SAY.search(sentence[:verb.start()])) and (_bare(sentence, verb) or next(works(sentence, kind, sentence), None)):
                return True
        before = sentence
    return False


def goes_ahead(own: str, only: bool = False) -> bool:
    """ "yes", "ok do it", "go ahead with the deletion". The "ok" in "ok look at this mail" is none: behind a weak word the first clause holds nothing else.
    ``only``: his whole message holds nothing else."""
    own = _NO_DELAY.sub("", one_spelling(own))
    if only:
        return bool(_GO.match(own)) and not _left(own)
    first = re.split(r"[,;.!?\n]|\b(?:and|but|then|also|so)\b", re.sub(r"^\W+", "", own), maxsplit=1)[0]
    return not puts_off(own) and (bool(_YES.match(own)) or bool(_GO.match(own)) and not _left(_PLAN.sub(" ", first)))


def says_do_so(own: str) -> bool:
    """ "do this", "implement it" at the end: he hands over a text that says what to do."""
    return bool(first_free(_DO_SO, one_spelling(own)))


def waits(own: str) -> bool:
    """The order says itself that other work comes first."""
    return bool(_LATER.search(own))


__all__ = ["DEV", "PROD", "asks_him", "found", "goes_ahead", "held", "offers", "parts", "reads", "refuses", "says_do_so", "waits"]
