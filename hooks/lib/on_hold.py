"""on_hold.py: what he puts on hold, sets for another day, or lets hang on a word of his. For `order_words.py` and `owner_word.py`. What he forbids: `bans.py`.

"Ask me before you deploy", "push it only after my ok" and "deploy it tomorrow" name the act and order nothing for now. Of a hundred orders of his that were turned into such
sentences by lot, 75 still opened a gate (2026-12-23). The older order does not count behind one of them either, but a gate may put its question: that is what he asked for.

    refuses(text)            his answer begins with a no
    halts(text)              "now" for "stop", "wait", "hold on"; "that" for "leave it" and "not now", which can also be his answer to a question about something else
    taken_back(text)         (what stands in front of such a word in the same message, what stands behind it): "deploy it. no wait"
    goes_on(text)            "ok continue": what he had put on hold may go on
    not_yet(clause, m, ..)   the verb at ``m`` waits for his word, for a word of the client, for another day, or for the evening
    puts_off(text)           the same for a "yes" without a verb: "yes, but tomorrow"
    is_away(text)            he goes to sleep, or wants no questions
    GO_ON_ALONE              the same and "whatever is left, do it yourself"
"""
from __future__ import annotations

import re
import time

from lib.bans import one_spelling

_REFUSES = re.compile(r"^\W*(?:no+\b(?! (?:need to (?:ask|wait|worry|test|check)|problems?|issues?|worries)\b)|nope|nah|none|neither|both (?:no|don't)|don't(?! (?:wait|ask|worry|stop|forget|hesitate|mind|care)\b)|not (?:now|yet)|never(?! mind)|skip|cancel|leave"
                      r"|keep(?! (?:going|on|doing|working)\b)|wait\b|nahi+n?\b|nhi\b|mat\b|abhi nahi|ruk\w*)")
_NOT_NOW = re.compile(r"\bnot (?:now|yet|today)\b|\b(?:nahi+n?|nhi|mat)\b")
_LEAD = r"\W*(?:(?:no+|nah|nope|ok(?:ay)?|hey|bro|please|now|just|and|but|also|oh|sorry|yes|first|i said|i told you|you|abhi|bhai|arre?|yaar|haa?n)\W+)*"
_TAIL = (r"(?:\W+(?:it|this|that|them|these|those|here|there|now|please|bro|all|everything|anything|for|the|an?|some|time|being|moment|min(?:ute)?s?|sec(?:ond)?s?|bit|while|once|first|just|right|away|immediately|then|and|ok(?:ay)?"
         r"|no+|yes|sorry|wait|stop|on|work(?:ing)?|doing|do|as|well|too|again|today|yet|what|you|are|your|i|say|me|said|asked|told|my|word|until|till|tell|check|confirm|ill|i'll|will|am|let|see"
         r"|abhi|bhai|yaar|thoda|zara|kar\w*|na|ja\w*|jao|sab))*\W*")
_STOPS = re.compile(rf"{_LEAD}(?:stop|wait+|hold(?: on)?|hang on|pause|halt|abort|don't (?:do|touch|change|start|run) anything|do nothing|ruk\w*|thoda ruk\w*|band kar\w*){_TAIL}")
_WAITS = re.compile(rf"{_LEAD}(?:wait+|hold on|hang on|ruko)\b(?!\W+(?:\d|and\b|for\b(?! (?:me|my|us|a|some|him|her|them)\b)|(?:until|till)\b(?! (?:i|we|my)\b)))")
_LEAVES = re.compile(rf"{_LEAD}(?:not (?:now|yet|today|right now|at the moment|this time|any ?more)|no longer|leave (?:it|this|that|them)|skip (?:it|this|that)|cancel(?: (?:it|this|that))?|(?:don't(?: (?:do|have to|need to)(?: (?:it|this|that))?)?|no need)(?! (?:\w+ )?(?:wait|stop)\b)"
                     rf"|forget (?:it|about it)|never|nahi+n?|nhi|mat|rehne do|chh?odo){_TAIL}")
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
        if clause.strip() and not _CONDITION.search(clause) and (_LEAVES.fullmatch(clause) or _STOPS.fullmatch(clause) and not (kind == "stop" and re.search(r"\b(?:stop|pause|halt|abort)\b", clause))):
            found = text[:at], text[end:]
        at = end
    return found


def goes_on(text: str) -> bool:
    return bool(_GOES_ON.fullmatch(text))


# --- he leaves, and the work goes on ----------------------------------------------------------------------------------- #
_NO_QUESTIONS = r"\b(?:don'?t|do not|no need to) (?:ask|wait)\b"
_IS_AWAY = (r"\b(?:i am|i'm|im|i will be|i'll be) (?:not (?:in front|at (?:the|my)|here|near|home|available)|away|out\b(?! of)|off(?:line)?\b|leaving|sleeping|asleep|afk|driving|travel\w*|going (?:home|out|offline|to (?:bed|sleep)))\b"
            r"|\bgo(?:ing)? ?to (?:sleep|bed)\b|\b(?:want|need) to sleep\b|\bgood ?night\b|\bdone by you\b")
_AWAY = re.compile(rf"{_IS_AWAY}|{_NO_QUESTIONS}(?!.*\bask me\b)", re.S)  # "don't ask me. Or yes, ask me within ten minutes": he dictates, and takes it back
GO_ON_ALONE = re.compile(rf"{_IS_AWAY}|{_NO_QUESTIONS}" + r"|\bwhatever (?:has|have|needs?|is|you|it)\b|\b(?:by|on) your ?(?:self|own)\b|\b(?:don'?t|do not) stop\b|\bkeep (?:going|working)\b")


def is_away(text: str) -> bool:
    return bool(_AWAY.search(text[:5000]))


# --- his word first ------------------------------------------------------------------------------------------------- #
_WEEKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_OK = r"(?:ok(?:ay)?|yes|go|word|permission|approval|consent|confirmation|signal|review|reply|answer|sign ?off|green light|decision)"
_APPROVES = (r"(?:ok\w*|approv\w*|ask|say|says|said|tell|tells|told|confirm\w*|agree\w*|allow\w*|check\w*|see|sees|seen|saw|review\w*|test\w*|verif\w*|look\w*|give|gives|given|gave|permit\w*|accept\w*|sign\w*|repl(?:y|ies|ied)|answer\w*|decid\w*"
             r"|finali[sz]\w*|writ\w*|type|send|ping|text|call|return|finish\w*|(?:come|am|get|wake) (?:\w+ )?(?:back|done|ready|free|there|home|online|awake|up))")
_PEOPLE = r"(?:(?:the |my |our )?(?:client|customer|boss|manager|owner|team|lead|partner|ceo|cto)|he|she|they)"
_THEY_APPROVE = r"(?:ok\w*|approv\w*|says?|said|confirm\w*|agree\w*|allow\w*|accept\w*|sign\w*|review\w*|repl(?:ies|ied)|check\w*|test\w*|verif\w*|decid\w*|finali[sz]\w*|pays?|paid)"
WITHOUT_ME = re.compile(r"[^.;!?\n]{0,60}?\bwithout (?:my \w+|asking(?: me)?|telling me|informing me|me|approval|permission)\b")
_CONDITION = re.compile(
    rf"(?P<then>(?:\b(?:and|then|and then) )?)\bwait(?:ing)? (?:for|until|till|on) (?:me|my \w+|us|i|we|{_PEOPLE})\b"
    rf"|\b(?:after|once|when|whenever|if|until|till|unless|as soon as) (?:(?:i|we)(?: have|'ve| had| am| will| also| first| only)* (?:\w+ )?{_APPROVES}|{_PEOPLE}(?: has| have| had| will)* (?:\w+ )?{_THEY_APPROVE})\b"
    rf"|\b(?:after|once|until|till|unless|with|on|upon|needs?|for|get) my (?:\w+ )?{_OK}\b|\b(?:not|never|nothing|nobody|don't|no)\b{WITHOUT_ME.pattern}"
    r"|\b(?:take|get|need|needs|wait for|after|with|without|has|have) (?:(?:the|an?|my) )?(?:permission|approval|confirmation|consent|ok) (?:from|of) (?:me|us|my side)\b|\b(?:take|get|needs?|has|have) my (?:permission|approval|ok|consent)\b"
    r"|\b(?:ask|check with|confirm with|verify with|consult|inform|show|tell) (?:me|us)(?: \w+){0,2}?(?: (?:first|before|and then|then))+\b|\b(?:ask|check|confirm|verify) (?:it |this |that )?(?:with )?(?:me|us)(?: once| again)?\W*$"
    r"|\bremind me (?:to|about)\b|\b(?:mujh ?se|mujhe|mere ?se) (?:pu?o?o?ch\w*|bat\w*|dikh\w*|confirm)\b(?: (?:kar\w*|lo|le))*"
    r"|\b(?:i|we)(?:'ll| will| would| shall)?(?: \w+ly)? (?:tell|inform|let|say|ping|text|message|call|confirm|decide)\b(?: you)?(?: know)?(?: (?:when|once|if|before|whether|first|later)\b|\W*$)"
    rf"|\blet (?:me|him|her|them|{_PEOPLE}) (?:\w+ ){{1,4}}?(?:first|before|and then|then)\b|\b(?:after|once|when|until|till|unless) [^.;!?\n]{{0,40}}?\bby (?:me|the client|my side)\b|\bnot (?:before|until|till|earlier than) (?:i|we|my|tomorrow|next|{_WEEKDAY}|\d+|the (?:weekend|evening|night|meeting|demo|\d+)|{_PEOPLE})\b"
    r"|\bafter my (?!changes?\b|edits?\b|fix\w*\b|updates?\b|commits?\b|code\b|last\b|prs?\b|branch\b|tests?\b)\w+")  # "after my exam"
_AN_ACT = re.compile(r"\b(?:(?:re)?-?deploy|push|commit|merg|releas|publish|ship|go live|restart|reboot|delet|remov|drop|purg|wip|stop|kill|migrat|switch)\w*")
_NO_NEED = re.compile(r"\b(?:don't|never|no need|not|no longer)\s+(?:(?:to|have to|need to|ever|even)\s+)?$")
NEAR, REACH = 12, 200  # words between an act and its condition; characters that are looked at on each side, which keeps the time linear


def _hangs_on_a_word(sentence: str, at: int, end: int) -> bool:
    cut = max(0, at - REACH)
    sentence, at, end = sentence[cut:end + REACH], at - cut, end - cut
    for m in _CONDITION.finditer(sentence):
        if _NO_NEED.search(sentence[:m.start()]):  # "dont wait for me, deploy it"
            continue
        if m.end() <= at and len(sentence[m.end():at].split()) <= NEAR // 2:  # "once i have approved it, deploy it"
            return True
        between = sentence[end:m.start()].split() if end <= m.start() else ["then"]
        if len(between) <= NEAR and "then" not in between and not m["then"] and not _AN_ACT.search(sentence, m.end()):
            return True  # not "push it to dev and wait for my ok", nor "deploy to dev, then prod once i have tested it"
    return False


# --- another day ---------------------------------------------------------------------------------------------------- #
_DAY = re.compile(rf"\b(?:tomorrow|tomm?orr?ow|tmrw|tmr|day after|next (?:week|month|year|sprint|time|{_WEEKDAY})|(?:on|this|coming) {_WEEKDAY}|{_WEEKDAY}(?=\W*$)|(?:this|the|on|over the) weekend|(?:an|some )?other day|some day|kal|baad me(?:in)?|later(?: on)?"
                  r"|after (?:[\w']+ ){0,3}?(?:holidays?|weekend|demo|meeting|presentation|vacation|festival|diwali|christmas|new year|call|lunch|dinner|break)|in (?:a few|some|two|three|\d+) (?:days|weeks|hours))\b")
_LINK = re.compile(r"(?:\b(?:but|and|only|just|maybe)\s*)+$")
_OWN_STATEMENT = re.compile(r"\b(?:every|daily|each|so|because|as(?! well)|that(?= (?:he|she|they|i|we|it|you|the|client|customer)\b)|which|who|before|by|until|till|and|then|but|or|he|she|they|i|we|is|are|has|have|now|today|if|when|client|customer)\b")
_NEXT_ACT = re.compile(rf"\b(?:and|or|then) (?={_AN_ACT.pattern})")
_IN_FRONT = re.compile(r"\W*(?:(?:ok|and|but|so|then|also|please|maybe|we|you|i|can|will|do it|not today|not now)\W+)*")
_ITS_VERB = re.compile(r"\W*(?:(?:morning|evening|night|afternoon|subah|shaam|raat|ko|we|you|u|i|can|will|should|please|only|then|also|and|lets|let us|first|do|the|to|just)\b\W*)*"
                       rf"(?:{_AN_ACT.pattern}(?: (?:it|this|that|them|everything|the \w+))? (?:and|or|then) )*")  # "tomorrow we [commit and deploy it]", not "tomorrow is the demo deploy it"
_TODAY = re.compile(r"(?<!not )\b(?:today|right now|now)\b")
_LATER_TODAY = re.compile(r"\b(?:to ?night|this evening|in the (?:evening|night)|(?:at|after) (?P<hour>\d{1,2})(?:[:.]\d\d)? ?(?P<half>am|pm))\b")


def _hour() -> int:
    return time.localtime().tm_hour


def _still_ahead(m: re.Match) -> bool:
    """He works at night, and "tonight" said then is now. By day it waits until six. "At 10 pm" waits, unless it was in the last six hours."""
    return 5 <= _hour() < 18 if not m["hour"] else 0 < (int(m["hour"]) % 12 + 12 * (m["half"] == "pm") - _hour()) % 24 <= 18


WAITS_FOR = rf"(?:{_DAY.pattern}|{_CONDITION.pattern})"


def another_day(clause: str, m: re.Match) -> bool:
    at, end = m.span()
    front, behind = (0, at if at <= REACH else 0), (end, end + REACH)  # in front of the act only as the first word of its clause
    days = [] if _TODAY.search(clause, max(0, at - REACH), end + REACH) else [day for part in (front, behind) for day in _DAY.finditer(clause, *part)]
    for day in (*days, *(hour for part in (front, behind) for hour in _LATER_TODAY.finditer(clause, *part) if _still_ahead(hour))):
        between = _LINK.sub("", _NEXT_ACT.sub(" ", clause[end:day.start()])) if day.start() >= end else ""
        if day.start() >= end and len(between.split()) <= NEAR and not _OWN_STATEMENT.search(between):  # not "deploy it so that he can see it tomorrow"
            return True
        if day.end() <= at and _IN_FRONT.fullmatch(clause[:day.start()] + " ") and _ITS_VERB.fullmatch(clause, day.end(), at):
            return True
    return False


def not_yet(clause: str, m: re.Match, sentence: str, begins: int) -> bool:
    """``begins``: where the clause stands in its sentence. "Wait for my yes, then deploy" are two clauses."""
    return another_day(clause, m) or _hangs_on_a_word(sentence, begins + m.start(), begins + m.end())


_HEAD = re.compile(r"[,;.!?\n](?!\s*but\b)|\b(?:and|then|also|so)\b")


def puts_off(text: str) -> bool:
    """"Yes, but tomorrow", "ok once i have checked it": no yes for now. "Yes i will test it later" is one."""
    head = _HEAD.split(re.sub(r"^\W+", "", text), maxsplit=1)[0]
    return bool(_NOT_NOW.search(head)) or any(not _OWN_STATEMENT.search(_LINK.sub("", head[:m.start()])) for rx in (_DAY, _CONDITION) for m in rx.finditer(head))


__all__ = ["GO_ON_ALONE", "WAITS_FOR", "WITHOUT_ME", "another_day", "goes_on", "halts", "is_away", "not_yet", "puts_off", "refuses", "taken_back"]
