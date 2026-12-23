"""bans.py: what he forbids, and what he puts on hold. For `order_words.py` and `owner_word.py`: whatever reads an order from a sentence asks here first.

On 2026-12-23 "do not deploy it" opened a deploy. "Do the deploy" is one way to order it, so the pattern for that took "do not deploy" as a whole, and nobody looked inside the
match. The same hole was in "make it not public", "do everything without a deploy", "dont commit, push or deploy", and in "dont do this" below a text that he had pasted.

    one_spelling(text)              "dont", "do nt", "do not", "under no circumstances": one word for each, and nothing between it and what it forbids
    ban_at(clause, m)               "no": the verb at ``m`` is forbidden. "maybe": a ban in front may mean it too ("dont stop the app and delete the db"). "": it is free
    hands_off(text, kind, target)   "dont touch the server", "nothing in production", "cancel the deploy"
    refuses(text)                   his answer begins with a no
    halts(text)                     "now" for "stop", "wait", "hold on"; "that" for "leave it" and "not now", which can also be his answer to a question about something else
    taken_back(text)                (what stands in front of such a word in the same message, what stands behind it): "deploy it. no wait"
    goes_on(text)                   "ok continue": what he had put on hold may go on
"""
from __future__ import annotations

import re
from functools import lru_cache

from lib.verb_use import without_faults

_WORDS = r"don't|never|without|no need|must ?n[o']t|mustn't|should ?n[o']t|shouldn't|shall not|won't|will not|nothing|not|no more|except|excluding|apart from|other than|avoid(?:ing)?|refrain(?:ing)? from"
_HOLDS_BACK = r"stop|hold(?: off)?|skip|cancel|pause|postpone|delay|forget|ignore|abort"  # "skip the deploy", "hold off on the release", "stop deploying"
_ACTS = re.compile(r"(?:un|re)?-?(?:commit|push|deploy|merg|releas|publish|ship|start|boot|load|delet|remov|eras|purg|truncat|destroy|prun|drop|clear|clean|wip|reset|flush|stop|shut|kill|paus|disabl|enabl|migrat|seed|backfill"
                   r"|send|mail|post|pay|refund|transfer|charg|roll|launch|host|run|touch|chang|modif|edit|updat|upgrad|mov|renam|install|set|add|creat|print|show|expos|import|copy|copi|upload|sync|appl|configur|restor|rotat|swap"
                   r"|increas|reduc|scal|connect|disconnect|redirect|forward|point|insert|fix|rais)\w*")

# --- one spelling --------------------------------------------------------------------------------------------------- #
_DONT = re.compile(r"\b(?:do\s?n[o']?t|do\s+not|don\s?[;,'`´]?\s?t|don+t+|don't+|dnt)\b(?!')")
_NEVER = re.compile(r"\b(?:under|in|at) no (?:circumstances?|case|condition|cost)\b|\bnever ever\b|\bby no means\b")
_ASIDE = re.compile(r",?\s?\b(?:under any circumstances?|for any reason|at any cost|in any case|no matter what|by any means|i repeat|at all)\b,?")
_NEXT_TO_IT = re.compile(r"\b(don't|never|not|without)\s+(?:(?:also|then|so|instead|either|ever)\b,?\s*)+")  # these words would end the clause, and the ban with it
_A_LIST = re.compile(r"\b(?:don't|never|not|without|no need to|no(?= \w+ing\b))\s+(?:[\w']+\s+){0,2}[\w']+(?:\s*,\s*(?:[\w']+\s+){0,2}[\w']+){1,4}\s*,?\s*\b(?:or|nor)\b")  # "dont commit, push or deploy"
_A_BAN = re.compile(rf"\b(?:{_WORDS})\b")
_BOTH = re.compile(rf"\b({_ACTS.pattern})(?:\s*/\s*|\s+[&+]\s+)(?={_ACTS.pattern})")  # "dont commit & push", "dont commit/push"
_SUGGESTS = re.compile(r"\bwhy (?:don't (?:you|we|u)|not)(?: just)?(?=\s+\w)")


@lru_cache(maxsize=32)  # every kind of gate asks about the same message
def one_spelling(text: str) -> str:
    text = _NEVER.sub("never", _DONT.sub("don't", text.lower().replace("’", "'")))
    text = _NEXT_TO_IT.sub(r"\1 ", _ASIDE.sub(" ", text))
    return _A_LIST.sub(lambda m: m.group().replace(",", " or "), _BOTH.sub(r"\1 and ", text) if _A_BAN.search(text) else text)


def suggested(text: str) -> str:
    """"Why dont you deploy it" is an order, in kind words."""
    return _SUGGESTS.sub("please", text)


# --- a ban ---------------------------------------------------------------------------------------------------------- #
_UNSURE = (r"can't|cannot|can not|couldn't|could not|doesn't|wouldn't|would not|instead of|rather than|unable to"  # what does not work, or what somebody else does not do
           r"|(?:it|this|that|which|he|she|they|app|api|site|server|page|button|code|script|worker|job|bot) (?:won't|will not)")
_OF_HIMSELF = r"i (?:don't|won't|will not|never)(?! (?:\w+ )?(?:want|need|like|wish|allow|agree|permit|approve)\b)"  # "it has to be automatic, i dont do it manually"
_LAST = re.compile(rf"\b(?:(?P<himself>{_OF_HIMSELF})|(?P<unsure>{_UNSURE})|(?P<no>{_WORDS}|no(?= \w+ing\b[\w ,]*$))|(?P<held>{_HOLDS_BACK})(?= (?:(?:the|this|that|these|those|any|all|every|our|my|on|with|about|todays?|now|please) ){{0,3}}$))(?![\w'])")
_SMALL = (  # words that carry the ban on to the verb: "dont you ever let it", "no need to do any"
    r"(?:\w+ly|even|ever|just|please|pls|you|u|we|us|i|it|its|it's|them|they|this|that|these|those|also|again|now|yet|still|want|wanted|need|needed|have|has|had|like|to|try|go|going|start|do|doing|does|the|an?|any\w*|all"
    r"|every\w*|be|being|been|get|getting|let|is|are|was|should|must|allowed|allow|ready|time|with|in|on|at|for|of|from|bro|my|our|your|dare|right|really|run|trigger|make|cause|auto|force|hard|blindly|by|yourself|myself|more|day|today|ok|okay)")
_IS_SMALL = re.compile(_SMALL)
_ADVERBS = re.compile(r"(?:\s*(?:ever|even|you|please|now|yet|again|bro|pls|u|\w+ly)\b)*\s*")
_NEW_WORD = re.compile(r"\b(?:just|only|but|instead|rather|simply|then)\b")
_NEW_START = re.compile(rf"{_NEW_WORD.pattern}|(?<=\w\w )(?:i|we|you|he|she|they) (?=\w)")  # "dont add it to my pc i want to add it to the server"
_STOP_DOING = re.compile(r"\bstop \w+ing\b")
_CARES = re.compile(r"(?:forget|hesitate|wait|worry|ask|mind|miss|fear|skip|delay|think|care|bother|know)\w*$")  # "dont forget to deploy", "never mind deploy it"
_JOINED, _WITHIN = (re.compile(rf"\b(?:{names})(?:\s+{_SMALL})*\s*$") for names in ("and|or|nor", "to|that|which|who"))
_GOES_ON_WORKING = re.compile(r"\W*(?:to |ever |please )*stop(?:ping)?\b(?!\s+(?:the|it|this|that|them|my|our|any|all|\w+ing)\b)")  # "dont stop until it is done", not "dont stop the app"
_NO_WISH = re.compile(r"\s*(?:want|need|like|have) (?:it|this|that|them|these|those|any\w*)\b(?!.*\b(?:to|be|get)\s*$)")  # "i dont want it anywhere remove it"
_WISHED = re.compile(r"\b(?:be|get|want|wanted|need|like|have it|let)\b")
_NO_NOUN = re.compile(r"\bno(?: more)?\s+(?:(?:any|new|other|more)\s+)?$")
_AN_OBJECT = re.compile(r"\s+(?:it|this|that|them|these|those|the|all|every\w*|my|our)\b")
_BEHIND = re.compile(  # "deploy it not yet", "the deploy is not needed", "delete nothing", "deploy dont do it"
    r"\s*(?:(?:it|this|that|them|any\w*|now|here|there|please|is|are|it's|should be|to|on|in|the|dev|staging|prod|production|main|server) ){0,4}?"
    r"(?:not (?:now|yet|today|at the moment|right now|this time|allowed|possible|until|till|before|unless|without)|(?P<needless>not (?:needed|required|necessary)|no need)"
    r"|(?:not|never|nothing|no|don't(?: do(?: it| that| this)?)?)(?=\W*$| (?:now|yet|today|please|bro|for now|right now|until|till|before|unless|because|since|ok|okay|right|first)\b))")
_REMOVES = re.compile(r"delet|remov|eras|purg|drop|clea|wip|get|destroy|prun|stop|kill|shut|cancel")  # "remove it no need" gives the reason
_INSIDE = re.compile(r"\b(?:before|unless|after|about)\b")  # not "run till the migration": that is included
_NOT_NEEDED = re.compile(r"\b(?:is|are|was|were)\s+not\s+(?!to\b|be\b)\w+\b|\b(?:isn't|aren't|wasn't)\s+(?!to\b|be\b)\w+\b")  # "it is not needed delete it"


def _reaches(between: str, verb: str, after: str) -> str:
    """What a ban says about the verb behind these words."""
    content = [w for w in between.split() if not _IS_SMALL.fullmatch(w) and w not in ("and", "or", "nor")]
    start = _NEW_START.search(between, between.find(content[0]) + len(content[0]) - 1 if content else 0)
    if start and (content or start.group() not in ("i ", "we ", "you ", "he ", "she ", "they ")) and not _ADVERBS.fullmatch(between[:start.start()]):
        return ""  # "dont touch the db just restart the api", not "dont just deploy"
    if not content:
        news = verb.endswith("ed") and not _WISHED.search(between)  # "nothing was deployed", but "i dont want it deployed"
        return "maybe" if news or _NO_WISH.match(between) and _AN_OBJECT.match(after) and not verb.endswith(("ed", "ing")) else "no"
    if _CARES.match(content[0]) or _GOES_ON_WORKING.match(between):
        return ""
    joined = _JOINED.search(between)
    if not _ACTS.fullmatch(content[0]):  # "dont break anything and deploy it", but "dont block or remove"
        directly = joined and between[:joined.start()].split()[-1:] == content == content[:1]
        return "" if not directly else "maybe" if joined.group().startswith("and") or verb.endswith("ed") else "no"
    return ("no" if all(map(_ACTS.fullmatch, content)) else "maybe") if joined else "maybe" if _WITHIN.search(between) else ""


def banned(before: str, verb: str, after: str = "") -> str:
    """``before`` and ``after`` are the words around the verb in its own clause, all in `one_spelling`."""
    if _A_BAN.search(verb) or " no " in verb:  # "strictly do no deploy"
        return "no"
    if _INSIDE.search(verb):  # "do everything before the deploy"
        return "maybe"
    behind, has_object = _BEHIND.match(after), _AN_OBJECT.match(after)
    if behind and not (behind["needless"] and has_object and _REMOVES.match(verb)):  # "delete this is not needed"
        return "no"
    if _NO_NOUN.search(before):  # "no deploy today"; "no deploy it to dev" can be a correction
        return "maybe" if has_object else "no"
    found = [*_LAST.finditer(before)]
    last = found[-1] if found else None
    if not last or last["held"] and (has_object and not verb.split()[0].endswith("ing") or len(found) > 1 and not before[found[-2].end():last.start()].strip()):
        return ""  # "stop all delete all", "dont skip the deploy"
    if last["no"] == "no":  # "no touching, writing or deleting"
        return "no" if verb.endswith("ing") else "maybe"
    reach = _reaches(before[last.end():], verb, after)
    return "maybe" if reach == "no" and (last["unsure"] or last["himself"]) else reach


def near(clause: str, m: re.Match) -> str:
    """What stands in front of a verb, without what he only reports there."""
    return _NOT_NEEDED.sub(" ", without_faults(clause[max(0, m.start() - 120):m.start()]))


def ban_at(clause: str, m: re.Match, anywhere: bool = False) -> str:
    """``anywhere``: whatever stands between the ban and the word: "do not print the keys"."""
    before = near(clause, m)
    ban = banned(before, m.group(), clause[m.end():m.end() + 80])
    if ban or not anywhere:
        return ban
    last = next((x for x in reversed([*_LAST.finditer(before)]) if x["no"]), None)
    behind = before[last.end():] if last else ""
    start = _NEW_WORD.search(behind)
    reaches = last and (not start or _ADVERBS.fullmatch(behind[:start.start()])) and not _CARES.match((behind.split() or [""])[0])
    return "no" if reaches or _STOP_DOING.search(before) else ""


def first_free(rx: re.Pattern, text: str) -> re.Match | None:
    return next((m for m in rx.finditer(text) if not ban_at(text, m)), None)


_ALL_OF_IT = re.compile(r"\s*(?:(?:it|them|this|that|these|those|anything|any \w+)\b\s*)?(?:(?:directly|now|yet|today|for now|please|bro|again|by yourself|on your own|before|until|till|unless)\b|\W*$)")
_IF = re.compile(r"\b(?:if|when|unless|in case|while)\b")


def takes_back(clause: str, m: re.Match) -> bool:
    """A forbidden verb that forbids what he had just ordered: "delete the rest, confirm with me first, dont delete it directly", not "dont deploy it to prod"."""
    return bool(_ALL_OF_IT.match(clause, m.end())) and not _IF.search(clause[:m.start()])


_A_WORD, _ANY_ACT = re.compile(r"[\w']+"), re.compile(rf"{_ACTS.pattern}|(?:do|let|put|go|open|turn|switch|bring|get|allow|block)(?:t?ing)?|(?:mak|clos|tak|us)(?:e|ing)")
_UNTIL, _MAKE_SURE = re.compile(r"\b(?:until|till|because|before|unless|if|when|since)\b"), re.compile(r"\bmake sure(?: that)?(?: (?:you|u|we))?\s*$")
_HIDES = re.compile(rf"\b(?:{_WORDS})\b(?:\s+{_SMALL})*?\s+(?:show|print|give|open|send|read|paste|tell|share|display|expos|echo|cat)\w*\b(?: (?:me|us|it|them|that|this|those|these|any\w*))*(?=\W*$|[,.;!?\n]| (?:now|yet|bro|because|since|until|till|ok|please|first)\b)")


def keeps_secret(text: str) -> bool:
    """"The env, dont show me it"."""
    return bool(_HIDES.search(text))


def split_ban(clause: str) -> tuple[str, str]:
    """(what is free in a clause, what he forbids there): "dont touch settings.json just fix dispatch.py"."""
    bans = [m.span() for m in _STOP_DOING.finditer(clause)]
    for m in _LAST.finditer(clause) if _A_BAN.search(clause) else ():
        act = next((w for w in _A_WORD.finditer(clause, m.end()) if _ANY_ACT.fullmatch(w[0]) or not _IS_SMALL.fullmatch(w[0])), None)
        if m["no"] and act and _ANY_ACT.fullmatch(act[0]):
            bans.append((m.start(), act.end()))
    if not bans:
        return clause, ""
    at, end = min(bans)
    start = _NEW_START.search(clause, end)
    till = start.start() if start else len(clause)
    front = _MAKE_SURE.sub("", clause[:at])
    if all(map(_IS_SMALL.fullmatch, _A_WORD.findall(_UNTIL.split(clause[end:till])[0]))) and not any(_ANY_ACT.fullmatch(w) and not w.endswith(("ment", "ments", "ings", "tion", "tions")) for w in _A_WORD.findall(front)):
        at = 0  # "settings.json dont touch"
    return f"{clause[:at]} {clause[till:]}", clause[at:till]


def free_part(clause: str) -> str:
    """"Fix the header and dont start the deployment" is about a header."""
    for _ in range(4):
        clause, forbidden = split_ban(clause)
        if not forbidden:
            break
    return clause


# --- a place, or something that had been ordered ---------------------------------------------------------------------- #
_ONLY_DEV = r"|\b(?:only dev|dev only)\b"  # "from now on only dev"
_NOT_THERE = re.compile(r"(?<!is )(?<!are )(?<!was )(?<!it's )(?<!still )\b(?:no|not|never|nothing|don't|without|leave|untouched)\b(?: [\w']+){0,5} (?:prod|production)\b" + _ONLY_DEV)
# "dont touch main, just push it": then only a clause that names it can still mean it. "It is not in prod, push it" is no ban
KEEP_OFF = re.compile(r"\b(?:don't|never|nothing|without|leave|untouched|won't)\b(?: [\w']+){0,5} (?:main|master|prod|production)\b|\bno (?:[\w']+ ){1,3}(?:in|on|to|into|at) (?:the )?(?:main|master|prod|production)\b" + _ONLY_DEV)
OF_PROD = re.compile(r"\b(?:prod|production|live|main|master)\b")
SPARED = re.compile(r"\bnot (?:in|on|to|at|into) (?:(?:the|my|our|any|this|that|actual) )*[\w']+(?: (?:pcs?|laptops?|servers?|db|database|branch|repo|system|one)\b)?")  # "only in my pc not in the server"
_ON_IT, _TOUCH = r"\b(?:servers?|vps|coolify|databases?|db|live|prod|production)", r"(?:touch|change|modify|disturb)\b"
_HANDS_OFF = re.compile(rf"\b(?:don't|never) (?:\w+ ){{0,2}}?{_TOUCH}(?: [\w']+){{0,4}}? {_ON_IT}\b|{_ON_IT},? (?:[\w']+ ){{0,3}}?(?:don't|never) {_TOUCH}")
A_RUN = re.compile(r"\b(?:deploy\w*|push\w*|releas\w*|migrat\w*|publish\w*|roll ?out|pipeline)\b")
_CALLED_OFF = re.compile(rf"(?<!don't )(?<!never )(?<!to )\b(?:{_HOLDS_BACK}) (?:(?:the|this|that|my|our|any|all|current|running|dev|staging|prod|production) ){{0,4}}{A_RUN.pattern}")


def hands_off(text: str, kind: str, target: str) -> bool:
    """"Nothing in production", "dont touch the server" (no word against a deploy), "stop the deployment"."""
    return (kind in ("release", "change", "rows", "stop", "delete") and target != "dev" and bool(_NOT_THERE.search(text))
            or kind in ("change", "rows", "stop", "delete") and bool(_HANDS_OFF.search(text)) or kind in ("release", "change", "rows", "push") and bool(_CALLED_OFF.search(text)))


# --- on hold -------------------------------------------------------------------------------------------------------- #
_REFUSES = re.compile(r"^\W*(?:no+\b(?! (?:need to (?:ask|wait|worry|test|check)|problems?|issues?|worries)\b)|nope|nah|none|neither|both (?:no|don't)|don't(?! (?:wait|ask|worry|stop|forget|hesitate|mind|care)\b)|not (?:now|yet)|never(?! mind)|skip|cancel|leave"
                      r"|keep(?! (?:going|on|doing|working)\b)|wait\b)")
NOT_NOW = re.compile(r"\bnot (?:now|yet|today)\b")
_LEAD = r"\W*(?:(?:no+|nah|nope|ok(?:ay)?|hey|bro|please|now|just|and|but|also|oh|sorry|yes|first|i said|i told you|you)\W+)*"
_TAIL = (r"(?:\W+(?:it|this|that|them|these|those|here|there|now|please|bro|all|everything|anything|for|the|an?|some|time|being|moment|min(?:ute)?s?|sec(?:ond)?s?|bit|while|once|first|just|right|away|immediately|then|and|ok(?:ay)?"
         r"|no+|yes|sorry|wait|stop|on|work(?:ing)?|doing|do|as|well|too|again|today|yet|what|you|are|your|i|say|me|said|asked|told|my|word|until|till|tell|check|confirm|ill|i'll|will|am|let|see))*\W*")
_STOPS = re.compile(rf"{_LEAD}(?:stop|wait+|hold(?: on)?|hang on|pause|halt|abort|don't (?:do|touch|change|start|run) anything|do nothing){_TAIL}")
_WAITS = re.compile(rf"{_LEAD}(?:wait+|hold on|hang on)\b(?!\W+(?:\d|and\b|for\b(?! (?:me|my|us|a|some|him|her|them)\b)|(?:until|till)\b(?! (?:i|we|my)\b)))")
_LEAVES = re.compile(rf"{_LEAD}(?:not (?:now|yet|today|right now|at the moment|this time)|leave (?:it|this|that|them)|skip (?:it|this|that)|cancel(?: (?:it|this|that))?|(?:don't(?: (?:do|have to|need to)(?: (?:it|this|that))?)?|no need)(?! (?:\w+ )?(?:wait|stop)\b)|forget (?:it|about it)|never){_TAIL}")
_CLAUSE_ENDS = re.compile(r"[,.;!?\n]+|\b(?:but|because|since|until|till|unless)\b")
_GOES_ON = re.compile(r"\W*(?:(?:ok(?:ay)?|yes+|ya+|yeah|now|please|bro|and|you|can|just|fine|good|all)\W+)*(?:continue|resume|proceed|carry on|go on|go ahead|start again|keep going)\b[^,.;]{0,40}\W*")
SHORT = 60  # words; a longer message can describe how something waits and stops


def refuses(text: str) -> bool:
    return bool(_REFUSES.match(one_spelling(text)))


def halts(text: str) -> str:
    text = one_spelling(text[:2000]).strip()
    if len(text.split()) > SHORT:
        return ""
    if _STOPS.fullmatch(text) or _WAITS.match(text):
        return "now"
    return "that" if text and _LEAVES.fullmatch(text) else ""


def taken_back(text: str, kind: str = "") -> tuple[str, str] | None:
    """The last clause of a short message that says wait. Where something is to be stopped, "stop it" can be the order itself."""
    found, at = None, 0
    for m in [*_CLAUSE_ENDS.finditer(text), None] if len(text.split()) <= SHORT else ():
        clause, end = text[at:m.start() if m else len(text)], m.end() if m else len(text)
        if clause.strip() and (_LEAVES.fullmatch(clause) or _STOPS.fullmatch(clause) and not (kind == "stop" and re.search(r"\b(?:stop|pause|halt|abort)\b", clause))):
            found = text[:at], text[end:]
        at = end
    return found


def goes_on(text: str) -> bool:
    return bool(_GOES_ON.fullmatch(text))


__all__ = ["A_RUN", "KEEP_OFF", "NOT_NOW", "OF_PROD", "SPARED", "ban_at", "banned", "first_free", "free_part", "goes_on", "halts", "hands_off", "keeps_secret", "near", "one_spelling", "refuses", "split_ban", "suggested", "taken_back", "takes_back"]
