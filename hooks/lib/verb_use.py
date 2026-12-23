"""verb_use.py: is the verb that stands at one place of a sentence an order to Claude? For `order_words.py`, which knows the verbs, and `live_words.py`.

He types without commas, so one clause can hold a complaint, the name of a feature and an order: "delete user option is not coming in production", "client cannot
delete the old records", "api is stuck restart it". A verb is an order unless

  it is a noun there         "the deploy failed", "on delete it shows an error", "delete order gives 403", "add delete option"
  somebody else is meant     "users delete their account", "when i delete a row", "the client wants to remove them", "it will drop the rows"
  it is what does not work   "i am not able to delete them"
  he asks for a text         "explain how to deploy"

With an object of its own ("restart it", "delete the old rows") it is no noun, whatever stands in front.

    is_order(clause, m)      m: the match of the verb in the clause
    thing(clause, m)         what it works on: "the old rows", up to the place ("from prod") or the next statement
    without_faults(text)     the text without "is not working" and the like, so that "not coming in prod" is no "not in prod"
"""
from __future__ import annotations

import re

_NEAR = 90  # characters in front of a verb that can change what it means; keeps the time linear
_PERSON = (r"(?:users?|clients?|customers?|admins?|administrators?|managers?|employees?|engineers?|supervisors?|owners?|members?|staff|people|persons?|visitors?"
           r"|someone|somebody|anyone|anybody|everyone|everybody|nobody)")
_OBJECT = (r"\s+(?:it|its|them|this|that|these|those|the|all|any|every\w*|both|my|our|your|his|her|their|each|whatever|whichever|whoever|which|only|old|older|unused|extra"
           r"|duplicates?|duplicated?|\d\S*)\b")
_PART = (r"(?:buttons?|options?|page|screen|tab|modal|dialog|pop ?up|icon|link|section|menu|form|toggle|label|feature|function(?:ality)?|endpoint|route|action|confirmation|access|permission"
         r"|request|time|date|count(?:er)?|status|notes|script|logic|flow|policy|mode|header|title)")
_NOT = r"(?:not|never|no longer|isn't|aren't|wasn't|weren't|doesn't|don't|didn't|hasn't|haven't|can't|cannot|can not|won't|couldn't|unable to|stopped)"
FAULT = re.compile(
    r"\b(?:(?:is|are|was|were|does|do|did|has|have|still|also|just|again)\s+){0,3}"
    rf"(?:{_NOT}\s+(?:(?:properly|yet|even|get|getting|being|able to|fully|at all)\s+){{0,2}}(?:work\w*|com(?:e|es|ing)|show\w*|load\w*|open\w*|appear\w*|happen\w*|respond\w*|visible|there|available|updat\w*"
    r"|sav(?:e|ed|ing)|reflect\w*|react\w*|connect\w*|reach\w*|display\w*|found|sync\w*|received?|sen[dt]\w*|going|clickable|correct|right|proper|fixed|render\w*|refresh\w*|start\w*|build\w*|accept\w*|print\w*)"
    r"|(?:fail(?:s|ed|ing)?|crash\w*|broken?|hang(?:s|ing)|stuck|missing|blank|buggy)"
    r"|(?:giv|show|throw|return|gett|hav)(?:es|s|e|ing)? (?:(?:me|us|an?|the|some|same) ){0,2}(?:\w+ )?(?:errors?|[45]\d\d|nothing|exceptions?|undefined|null|bugs?|issues?|problems?)"
    r"|has (?:(?:an?|some|the) )?(?:\w+ )?(?:bugs?|issues?|problems?|errors?))\b"
    r"|\bnothing (?:shows?|comes|happens|loads|works|opens|appears)\b")

_TAKES = re.compile(_OBJECT)
_AFTER_THAT = re.compile(r"\b(?:after|once|when|with|like|for) (?:that|this|it|done|finished|ready|now)\s+$")
_AT_THAT_MOMENT = re.compile(r"\b(?:(?<!now )(?<!later )on|in|of|with|after|before|during|while|by|about|at|without|upon|per)\s+$")  # "after deploy the page is blank"
_NOUN_BEFORE = re.compile(
    r"\b(?:the|an?|our|your|my|his|her|their|each|every|any|some|no|non|new|another|this|that|for|via|from|add|adds|adding|added|make|makes|create"
    r"|build|shows?|showing|hide|give|needs?|wants?|fix|uses?|has|have|keep|put|provide|implement|see|get|like|called|named|says|press|click|tap|hit)\s+$")
_NOUN_AFTER = re.compile(  # the verb is the subject of what follows, or the first word of a name
    rf"\s+(?:is|are|was|were|has|had|does|did|isn't|aren't|wasn't|doesn't|didn't|hasn't|not|never|no longer|still|gives?|gave|giving|shows?|showed|showing|takes|took|taking|fail\w*|works?|worked|working|happen\w*"
    rf"|should|shall|will|would|can|cannot|can't|could|must|needs?|returns?|throws?|says?|said|comes?|came|coming|breaks?|broke|stuck|errors?|issues?|problems?|{_PART})(?![\w-])")
_NAME_AND_FAULT = re.compile(r"\s+(?!(?:it|they|this|that|he|she|there|because|as|and)\b)[\w-]+(?:\s+(?!(?:it|they|this|that|he|she|there|because|as|and)\b)[\w-]+){0,2}?\s+(?=(?P<fault>\S.*))", re.S)
_NAME_OF_A_PART = re.compile(rf"(?:\s+(?!(?:it|them|the|this|that|from|in|on|and|to)\b)[\w-]+){{1,2}}\s+{_PART}(?![\w-])")
_ADVERB = r"(?:(?:also|then|again|just|now|only|always|never|really|manually|directly|click|clicked|press|pressed|tap|tr(?:y|ies|ied) to)\s+){0,2}"
_I_SAY_WHAT_I_DO = re.compile(rf"\b(?:i|we|he|she|they)\s+{_ADVERB}$")
_THEY_DO = re.compile(rf"(?:\b(?P<of>for|of|from|in|on|with|at|to|by)\s+)?(?:\b(?:the|an?|our|my|this|that|these|those|every|each|any|some|all|other|old|new|same|one|\d+)\s+){{0,3}}\b{_PERSON}\s+{_ADVERB}$")
_WILL = r"(?:will|would|can|could|may|might|should|must|shall|does|did|cannot|can't|couldn't|won't|doesn't|didn't)"
_THEY_MAY = re.compile(rf"\b(?:he|she|they|it|this|that|which|who|{_PERSON}|app|button|code|system|cron|job|script|page|option|feature)(?:'ll|'d|\s+{_WILL})\s+(?:\w+\s+){{0,2}}$")
_I_WILL = re.compile(r"\b(?:i|we)(?:'ll| will| can| may| might|(?: am|'m) going to)\s+(?:\w+\s+(?:and\s+)?)?$")  # "I will delete the bucket myself", "i will check and change it"
_THEY_WANT = re.compile(rf"\b(?:he|she|they|{_PERSON})\s+(?:\w+\s+)?(?:want|need|like|love|try|tri|have|has|is|are)\w*\s+(?:\w+\s+){{0,2}}(?:to|for)\s+(?:\w+\s+)?$"
                        rf"|\b(?:want|allow|force|let)\w*\s+(?:the\s+|every\s+|all\s+)?(?:{_PERSON}|him|her|them|me)\s+(?:to\s+)?(?:\w+\s+)?$|\bwait(?:ing)?\s+for\s+(?:\w+\s+){{1,4}}to\s+$")  # "wait for dev to deploy"
_ABLE = re.compile(  # "the option to delete", "not able to delete", "used to delete"
    r"\b(?:able|unable|ability|options?|buttons?|access|permissions?|rights?|ways?|features?|trying|tries|tried|fail\w*|refus\w*|used|supposed|wants|how|where|whether|icon|link|popup)\s+(?:(?:for|the|an?)\s+(?:\w+\s+)?)?to\s+(?:\w+\s+)?$"
    r"|\b(?:can ?not|can't|could ?not|couldn't|unable|won't|not (?:able|allowed|possible)|impossible)\s+(?:(?:even|also|just|now|to|me|him|them|us)\s+){0,3}$"
    r"|\b(?:has|needs|supposed|meant|tends|used) to\s+(?:\w+\s+)?$")  # "the setting has to change those values"
_PASSIVE = re.compile(r"\b(?:be|gets?|is|are|once|when|until|till)\s+(?:\w+\s+){0,3}$")  # "should be deleted", "once it is built and deployed"; "I deleted it" is news and no order
_MAY_BE = re.compile(r"\b(?:may|might)\s+(?:\w+\s+)?be\s+(?:\w+\s+){0,2}$")  # "say when it may be deployed"; "tests are fine, it can be deployed" is a go
_EXPLAINS = re.compile(r"\b(?:explain|describe|understand)\b[^.]{0,40}$|\bhow (?:to|does|do|the|it|we|you|i)\b[\w ]{0,30}$")
_IT_DOES = re.compile(r"\b(?:it|he|she|this|that|which|who|app|button|code|system)\s+(?:\w+\s+)?$")
_CLEANS_UP = re.compile(r"(?:^|\b(?:please|and|then|also|now|to|you|ok|yes|just|do|run|start|finish)(?: the| a)?)\s*$")  # "do the cleanup", not "pause the repo cleanup"
_NOUNS_TOO = frozenset("deploy release restart push reload reboot rollback cutover launch".split())
ONLY_NOUNS = frozenset({"pr", "pull request", "downtime"})
_A_NOUN = re.compile(r"\b(?:the|an?|our|your|my|last|latest|next|each|every|this|that|todays?|yesterdays?|tonights?|\w+'s) (?:(?!(?:app|site|server|repo|project|branch|page|one|time|task)\b)\w+ )?$")  # "todays release", not "in this repo push"
_SENDS_OUT = re.compile(r"(?:re)?-?deploy|push|releas|publish|ship|merg|migrat|launch|roll")  # a page can be deployed
_DO_IT = re.compile(r"\b(?:do|make|start|run|finish|perform|continue|need) (?:the|a|an) (?:\w+ )?$")  # "do the deploy" is another form of the verb
_STARTS_AGAIN = re.compile(r"re-?start|reboot|reload")
_RUNS = re.compile(r"(?:the |my |our |dev |prod |old )*(?:apis?|back ?end|front ?end|servers?|workers?|queues?|containers?|apps?|services?|database|db|nginx|bots?|schedulers?|proxy|gateway|stack|site)\b")
_ENDS = re.compile(r"\s(?:from|on|in|of|at|inside|into|within|under|for|with|which|that|who|whose|and(?! (?:(?:the|all|its|their|old) )?(?:data|records?|rows?|entries|logs?|volumes?|images?)\b)|or|after|before|once|when|if|because|since|as|until|till|is|are|was|were|not|it|there|now|pls|please|also|so|to(?! \d)|than|by|via"
                   r"|without|unless|except|gives?|shows?)\b")
_LEADS = re.compile(r"\s*(?:(?:it|them|this|that|these|those|the|all|any|both|each|every|some|most|my|our|your|of)\b\s*)*")


_TELLS_NOT_TO = re.compile(r"(?:^|[,;.:!?\n]|\b(?:please|pls|and|but|so|just|also|then|ok|okay|bro|now|no|yes|said|say|to|or|wait|stop|hold on|hey|sorry|first|today)|\b(?:sure|ensure|told|tell|said|asked|better|hope|careful)(?: that)?(?: (?:you|u|we))?"
                           r"|(?:^|\b(?:you|u|we) )(?:must|should|shall|will))\s*$")


def without_faults(text: str) -> str:
    """"Dont update production" and "you must not show it" are orders and no faults, unlike "the pages dont update"."""
    return FAULT.sub(lambda m: m.group() if m.group().startswith(("don't ", "never ", "not ")) and _TELLS_NOT_TO.search(text[max(0, m.start() - 24):m.start()]) else " ", text)


def _noun(before: str, word: str, rest: str) -> bool:
    if _NOUN_AFTER.match(rest) or _AT_THAT_MOMENT.search(before):
        return True
    if _TAKES.match(rest):
        return False
    if _NAME_OF_A_PART.match(rest) and not _SENDS_OUT.match(word):
        return True
    named = _NAME_AND_FAULT.match(rest)
    if named and FAULT.match(named["fault"]) and not (_STARTS_AGAIN.match(word) and _RUNS.match(rest.lstrip())):  # "restart api not responding" is an order
        return True
    if _AFTER_THAT.search(before):
        return False
    if word in _NOUNS_TOO:
        return bool(_A_NOUN.search(before)) and not _DO_IT.search(before) or bool(_NOUN_BEFORE.search(before)) and not _DO_IT.search(before)
    return bool(_NOUN_BEFORE.search(before))


def is_order(clause: str, m: re.Match, agreed: bool = False) -> bool:
    """``agreed``: he says "do it" behind what somebody wants: "the client wants to delete the old rows, do it"."""
    before, word, rest = clause[max(0, m.start() - _NEAR):m.start()], m.group(), clause[m.end():m.end() + _NEAR]
    if word.endswith("ed"):
        return bool(_PASSIVE.search(before)) and not _MAY_BE.search(before)
    if _EXPLAINS.search(before) or word == "cleanup" and not _CLEANS_UP.search(before) or word.endswith("es") and _IT_DOES.search(before):
        return False
    if word != "cleanup" and word not in ONLY_NOUNS and _noun(before, word, rest):
        return False
    theirs = _THEY_DO.search(before)
    return not (theirs and not theirs["of"] or any(p.search(before) for p in (_I_SAY_WHAT_I_DO, _I_WILL, _THEY_MAY, _ABLE, *(() if agreed else (_THEY_WANT,)))))


def thing(clause: str, m: re.Match) -> str:
    rest = clause[m.end():m.end() + 200]
    begins = _LEADS.match(rest).end()
    ends = _ENDS.search(rest, max(0, begins - 1))
    return rest[:ends.start() if ends else None]


__all__ = ["FAULT", "ONLY_NOUNS", "is_order", "thing", "without_faults"]
