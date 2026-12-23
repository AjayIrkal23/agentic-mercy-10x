"""verb_use.py: is the verb that stands at one place of a sentence an order to Claude? For `order_words.py`, which knows the verbs, and `live_words.py`.

He types without commas, so one clause can hold a complaint, the name of a feature and an order: "delete user option is not coming in production", "client cannot
delete the old records", "api is stuck restart it". A verb is an order unless

  it is a noun there         "the deploy failed", "on delete it shows an error", "delete order gives 403", "add delete option"
  somebody else is meant     "users delete their account", "when i delete a row", "the client wants to remove them", "it will drop the rows"
  it is what does not work   "i am not able to delete them"
  he asks for a text         "explain how to deploy"
  he doubts or complains     "i dont think we should deploy", "who told you to push", "ask me before you deploy"
  another word governs it    "it takes ten minutes to deploy", "my team will deploy"

With an object of its own ("restart it", "delete the old rows") it is no noun, whatever stands in front.

    is_order(clause, m)      m: the match of the verb in the clause
    doubted(clause, m)       the last two kinds: "no", "ask" or "maybe"; else ""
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
_I_WILL = re.compile(r"\b(?:ill|(?:i|we)(?:'ll| will| can| may| might|(?: am|'m) going to))\s+(?:\w+\s+(?:and\s+)?)?$")  # "I will delete the bucket myself", "i will check and change it", "wait ill do it"
_ONCE = re.compile(r"\b(?:i|we|you|he|she|they)\s+(?:(?:was|were)\s+(?:\w+\s+)?(?:going|planning|about|thinking|supposed)|(?:had\s+)?planned|(?:had\s+)?wanted|used)\s+(?:to|of|on)\s+(?:\w+\s+)?$")  # "we were going to deploy it"
_LAST_TIME = re.compile(r"(?!.*\b(?:which|from|of|since|that(?= (?:\w+ed|was|is|we|i|you|it|broke)\b))\b.*\blast time\b)[^,.;]{0,60}?\blast time\b")  # "you push it last time and it broke"
_SURE_TO = re.compile(r"\bmake sure (?:(?:to|that|you|u|we)\s+)*$")
_THEY_WANT = re.compile(rf"\b(?:he|she|they|{_PERSON})\s+(?:\w+\s+)?(?:want|need|like|love|try|tri|have|has|is|are|ask)\w*\s+(?:\w+\s+){{0,2}}(?:to|for)\s+(?:\w+\s+)?$"
                        rf"|\b(?:want|allow|force|let)\w*\s+(?:the\s+|every\s+|all\s+)?(?:{_PERSON}|him|her|them|me)\s+(?:to\s+)?(?:\w+\s+)?$|\bwait(?:ing)?\s+for\s+(?:\w+\s+){{1,4}}to\s+$")  # "wait for dev to deploy"
_ABLE = re.compile(  # "the option to delete", "not able to delete", "used to delete"
    r"\b(?:able|unable|ability|options?|buttons?|access|permissions?|rights?|ways?|features?|trying|tries|tried|fail\w*|refus\w*|used|supposed|wants|how|where|whether|icon|link|popup)\s+(?:(?:for|the|an?)\s+(?:\w+\s+)?)?to\s+(?:\w+\s+)?$"
    r"|\b(?:can ?not|can't|could ?not|couldn't|unable|won't|not (?:able|allowed|possible)|impossible)\s+(?:(?:even|also|just|now|to|me|him|them|us)\s+){0,3}$"
    r"|\b(?:has|needs|supposed|meant|tends|used) to\s+(?:\w+\s+)?$")  # "the setting has to change those values"
_PASSIVE = re.compile(r"\b(?:be|gets?|is|are|once|when|until|till)\s+(?:\w+\s+){0,3}$")  # "should be deleted", "once it is built and deployed"; "I deleted it" is news and no order
_MAY_BE = re.compile(r"\b(?:may|might)\s+(?:\w+\s+)?be\s+(?:\w+\s+){0,2}$")  # "say when it may be deployed"; "tests are fine, it can be deployed" is a go
_GOES_ON_WITH = re.compile(r"\b(?:start|continue|keep|begin|resume|finish|complete|try|proceed|go (?:ahead|on))\b[^.;]{0,40}$|\b(?:do|perform) (?:the |a )?(?:\w+ (?:and )?)?$")  # "start deploying it", "do the merging and deploying"
_TO_BE = re.compile(r"^(?P<front>.*)\bto be\s+(?:\w+\s+){0,2}$")
_IS_TO_BE = re.compile(r"\b(?:is|are|has|have|needs?|got|ought|supposed)\s+$|\b(?:want|like|make sure)\b")
_OF_WHAT = re.compile(r"\b(?:what|which|who|how many)\b")
_LOOKS_AT = re.compile(r"\b(?:show|list|give|send|tell|check|mark|find|explain|see|count|print|write|collect|review|read|open|look|know|copy|export|back ?up|keep|of|with|about|for|from)\b")
ACTS = re.compile(r"(?:un|re)?-?(?:commit|push|deploy|merg|releas|publish|ship|start|boot|load|delet|remov|eras|purg|truncat|destroy|prun|drop|clear|clean|wip|reset|flush|stop|shut|kill|paus|disabl|enabl|migrat|seed|backfill"
                  r"|send|mail|post|pay|refund|transfer|charg|roll|launch|host|run|touch|chang|modif|edit|updat|upgrad|mov|renam|install|set|add|creat|print|show|expos|import|copy|copi|upload|sync|appl|configur|restor|rotat|swap"
                  r"|increas|reduc|scal|connect|disconnect|redirect|forward|point|insert|fix|rais)\w*")
AN_ACT = re.compile(rf"(?<!\bthe )(?<!\bmy )(?<!\byour )(?<!\bour )(?<!\ball )(?<!\bthese )(?<!\bany )(?<!\bnew )(?<!\bold )(?<!\ba )\b{ACTS.pattern}")  # not "the changes"
_JOINED = re.compile(r"\s+(?:(?:it|them|this|that)\s+)?|\s+(?:[\w']+\s+){0,6}?(?:and|or|nor|then)\s+(?:(?:then|also|please|now|just)\s+)*")  # "commit push and deploy", "commit the changes and push"
_MYSELF = re.compile(rf"(?:(?! (?:i|we|but|so|because) | and (?!{ACTS.pattern}))[^,.;]){{0,80}}? (?:myself|ourselves)\b")  # "i do the push myself", not "deploy it i tested it myself"
_LEFT_TO_ME = re.compile(rf"\b(?:leave|keep) (?:(?:the|that|this|all)\s+)*(?:{ACTS.pattern}\s+(?:(?!then\b|but\b)[\w']+\s+){{0,8}}?)(?:to|for) me\b")  # "leave the deploy to me"
_SOMEBODY = r"(?:(?:that|if|whether|about|of|we|you|u|i|it|this|is|are|its|it's|really|even|also|now|already|just|ever)\s+)*"
_DOUBTS = re.compile(  # "i dont think we should deploy", "it is not a good idea to push", "ask me before you deploy", "nobody told you to push", "maybe deploy it"
    rf"\b(?:(?:don't|not|never)\s+(?:\w+\s+)?(?:think|feel|believe|sure|certain|convinced)|doubt|unsure|wonder(?:ing)?|thinking)\s+{_SOMEBODY}(?:should|can|could|need to|must|have to|shall|want to|would|to)\s+{_SOMEBODY}$"
    r"|\b(?:not|isn't|never|bad|too|no|hardly)\s+(?:\w+\s+){0,2}?(?:good|right|safe|ok|okay|wise|smart|nice|ready|idea|time|early|late|risky|dangerous|soon|reason|point|use|sense)\s+(?:\w+\s+){0,2}?(?:to|in|for|of)\s+(?:(?:even|just|really|now)\s+)*$"
    r"|\b(?:who|nobody|no one|noone|did i|have i|i never|i didn't|i did not|never)\s+(?:\w+\s+){0,2}?(?:told|asked|tell|ask|said|say|allowed|order(?:ed)?|request(?:ed)?)\s+(?:(?:you|u|to|that|it|anything|about|for)\s+)*$"
    r"|\b(?:cancel|drop|forget|scrap|stop|hold|skip)\s+(?:(?:the|that|this|our|my|about)\s+)*(?:plans?|idea)\s+(?:to|of|for)\s+$|\b(?:scrap|abandon|call off|put off|leave out|forget about)\s+(?:(?:the|that|this|our|my)\s+)*$"
    r"|\b(?:hurry|rush|risky|dangerous|unsafe|scared|afraid)\s+to\s+$|\b(?:stop|quit)\s+(?:trying|attempting|asking(?: me)?)\s+to\s+$"
    r"|\b(?:(?:wait|hold off|hold on)\s+(?:with|on)|hold|postpone|delay|changed my mind (?:about|on))\s+(?:(?:the|that|this|our|my)\s+)*$"
    r"|\b(?:rather|better)\s+not\s+$|\b(?:mistake|wrong|stupid|against|not needed|not necessary|not required)\s+(?:for you\s+)?to\s+$"
    r"|(?P<ask>\b(?:ask|tell|inform|show|check|confirm|remind|call|ping|text|message|let me|permission|approval|okay?)\b[^.;]{0,60}?\bbefore\s+(?:(?:you|we|i|u|it|actually|ever|even|really)\s+)*$|\b(?:maybe|perhaps|possibly)\s+(?:(?:you|we|i|it|should|can|could)\s+)*$"
    r"|\bi(?:'ll| will| would)\s+(?:tell|ask|inform|call|ping)\s+(?:you|u)\s+(?:(?:when|once|if|you|can|about|the)\s+)*(?:to\s+)?$)"
    r"|(?P<maybe>\b(?:before|unless|whether)\s+(?:(?:you|we|i|u|they|he|she|it|actually|ever|even|really)\s+)*$|\b(?:without|regarding|no)\s+(?:(?:the|any|real|actual)\s+)?$"
    r"|\b(?:if|when|whenever|while|after|once|because|since|how|why)\s+(?:you|u)\s+(?:(?:actually|ever|even|really|just|then|also)\s+)*$"  # "take a backup before you deploy" says how, and so does "when you deploy, use the new key"
    r"|\b(?:you|u)\s+(?:always|usually|often|sometimes|already|never|keep|kept)\s+$|\blast time (?:you|u|we|i|they)\s+(?:\w+\s+){0,2}$"
    r"|\b(?:prepare|discuss|consider|think about|talk about|describe|simulate)\s+(?:(?:the|a|this|that|our)\s+)*$)")
# "To deploy" is an order behind "i want", "make sure" and "use the script", not behind "it takes ten minutes", "a plan" or "when". In 6,879 prompts his orders had only these in front
_TO = r"\bto\s+(?:(?:just|even|really|also|now|then|first|please|fully|properly|directly|only)\s+)*$"
_BEFORE_TO = re.compile(rf"(?P<front>(?:\S+\s+){{0,7}}){_TO}")
_ORDERS_TO = re.compile(r"\b(?:i?n?want|wants|wanna|need|needs|have|has|got|like|love|try|sure|forg[eo]t|remember|told|tell|asked|ask|said|say|ahead|proceed|continue|start|begin|time|ready|please|u+se|using|run|go|log ?in|connect|open|ssh|execute|call|follow|trigger|switch"
                        r"|let|get)\b|\b(?:is|are|and|or|then|also)\s+$")
_OPEN = re.compile(r"\b(?:when|how|where|whether|what|which|if|not|for (?:you|u))\s+$")
_THING_TO = re.compile(rf"\b(?:an?|the|no|any|one|your|my|our)\s+(?:(?!(?:to|asks?|asked|told|tells?|wants?|wanted|said|says|needs|ha[sd]|have|lets?)\b)[\w'-]+\s+){{1,3}}{_TO}")  # "make a plan to deploy", "the one to push"
_BY_MEANS_OF = re.compile(r"\b(?:use|using|with|via|through|run|call|open|trigger|follow|execute|start|ask|want|need|tell|get|go|log ?in|connect|ssh|join|on|in|into|to|from|at)\s+$")  # "use the script to deploy it"
_THEY_WILL = re.compile(  # "my team will deploy it", "we had to deploy", "can the app deploy", not "you can deploy", "now can deploy"
    r"(?:^|\s)(?!(?:you|u|and|then|now|so|but|please|just|also|ok|okay|yes|fine|good|done|ready)\s)[\w'.-]+(?:'ll|\s+(?:will|would|can|could|may|might|shall))\s+(?:(?:also|now|just|then|only|not|automatically|be able to)\s+)*$"
    r"|\b[\w'.-]+\s+(?:did|does|had to)\s+(?:\w+\s+)?$|^\W*(?:(?:and|so|but|ok|okay|also|bro|hey)\s+)*(?:can|could|will|would|should|have|has|does|did)\s+(?!(?:you|u|we|i)\b)(?:[\w'-]+\s+){1,3}$")
_YOU_DID = re.compile(r"[^,.;]{0,60}?\balready\b")  # "you deployed it already"
_EXPLAINS = re.compile(r"\b(?:explain|describe|understand)\b[^.]{0,40}$|\bhow (?:to|does|do|the|it|we|you|i)\b[\w ]{0,30}$"
                       r"|\b(?:give|tell|show|send|write|what|which)\b[^.;]{0,30}\b(?:steps?|commands?|process|procedure|instructions?|guide)\s+(?:to|for)\s+$")  # "give me the command to deploy", not "run the command to deploy"
_IT_DOES = re.compile(r"\b(?:it|he|she|this|that|which|who|app|button|code|system)\s+(?:\w+\s+)?$")
_CLEANS_UP = re.compile(r"(?:^|\b(?:please|and|then|also|now|to|you|ok|yes|just|do|run|start|finish)(?: the| a)?)\s*$")  # "do the cleanup", not "pause the repo cleanup"
_NOUNS_TOO = frozenset("deploy release restart push reload reboot rollback cutover launch".split())
ONLY_NOUNS = frozenset({"pr", "pull request", "downtime"})
_A_NOUN = re.compile(r"\b(?:the|an?|our|your|my|last|latest|next|each|every|this|that|todays?|yesterdays?|tonights?|\w+'s) (?:(?!(?:app|site|server|repo|project|branch|page|one|time|task)\b)\w+ )?$")  # "todays release", not "in this repo push"
_THE_LAST = re.compile(r"\b(?:the|your|my|our) (?:last|latest|previous|next|first) $")  # "after the last commit the page is blank"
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
    if _NOUN_AFTER.match(rest) or _AT_THAT_MOMENT.search(before) or word in _NOUNS_TOO | {"commit", "merge"} and _THE_LAST.search(before):
        return True
    if word == "seed" and rest.startswith(" data") and re.search(r"\b(?:all|with|of|proper|real|dummy|sample|test) $", before):  # "a demo with all seed data"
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


def _fronts(before: str) -> list[str]:
    """What stands in front of each act that is joined to a verb: "before you [commit it and] push", not "after you [fix the header] commit and push"."""
    fronts, end = [], len(before)
    for act in [*AN_ACT.finditer(before)][:-5:-1]:  # the last four
        if not _JOINED.fullmatch(before, act.end(), end):
            break
        end = act.start()
        fronts.append(before[:end])
    return fronts


def _set_by_another(front: str) -> bool:
    """The words right in front of a verb make it no order: somebody else will do it, or "to" belongs to something that is no wish."""
    to, thing = _BEFORE_TO.search(front), _THING_TO.search(front)
    if thing and not _BY_MEANS_OF.search(front[:thing.start()]) or _THEY_WILL.search(front):
        return True
    return bool(to and to["front"].strip()) and (not _ORDERS_TO.search(to["front"]) or bool(_OPEN.search(to["front"])))


def doubted(clause: str, m: re.Match) -> str:
    """"no": he is against it ("i dont think we should deploy") or never wanted it ("who told you to push"). "ask": it hangs on something ("ask me before you deploy"). "maybe": the
    sentence says neither ("take a backup before you deploy")."""
    before = clause[max(0, m.start() - _NEAR):m.start()]
    fronts = [_SURE_TO.sub("", front) for front in (before, *_fronts(before))]
    hit = next(filter(None, map(_DOUBTS.search, fronts)), None)
    if not hit and any(x.start() < len(before) < x.end() for x in _LEFT_TO_ME.finditer(before + clause[m.start():m.end() + _NEAR])):
        return "no"
    if not hit:
        return "maybe" if any(map(_set_by_another, fronts)) or fronts[0].endswith(("you ", "u ")) and _YOU_DID.match(clause, m.end()) else ""
    return "ask" if hit["ask"] else "maybe" if hit["maybe"] else "no"


def _describes(before: str, rest: str) -> bool:
    """"Show me the users to be deleted" says which users. "The old rows are to be deleted" and "old rows to be deleted" are orders."""
    to_be = _TO_BE.search(before)
    if not to_be or _OF_WHAT.search(to_be["front"]):
        return bool(to_be)
    return not _IS_TO_BE.search(to_be["front"]) and bool(_LOOKS_AT.search(to_be["front"]) or _NOUN_AFTER.match(rest))


def is_order(clause: str, m: re.Match, agreed: bool = False) -> bool:
    """``agreed``: he says "do it" behind what somebody wants: "the client wants to delete the old rows, do it"."""
    before, word, rest = clause[max(0, m.start() - _NEAR):m.start()], m.group(), clause[m.end():m.end() + _NEAR]
    others = (_ABLE, _ONCE, _THEY_MAY, _I_WILL, _I_SAY_WHAT_I_DO, _EXPLAINS, *(() if agreed else (_THEY_WANT,)))
    if any(p.search(front) for front in _fronts(before) for p in others) or doubted(clause, m) or _LAST_TIME.match(rest) or _MYSELF.match(rest):
        return False
    if word.split()[0].endswith("ing") and not _GOES_ON_WITH.search(before):  # "i am deploying it right away", "pods are restarting again and again"
        return bool(re.match(r"\s+(?:please\s+)?do (?:it|this)\b", rest))  # "now the merging do it"
    if word.endswith("ed") and word != "seed":
        return bool(_PASSIVE.search(before)) and not _MAY_BE.search(before) and not _describes(before, rest)
    if _EXPLAINS.search(before) or word == "cleanup" and not _CLEANS_UP.search(before) or word.endswith("es") and _IT_DOES.search(before):
        return False
    if word != "cleanup" and word not in ONLY_NOUNS and _noun(before, word, rest):
        return False
    theirs = _THEY_DO.search(before)
    return not (theirs and not theirs["of"] or any(p.search(before) for p in (_I_SAY_WHAT_I_DO, _I_WILL, _ONCE, _THEY_MAY, _ABLE, *(() if agreed else (_THEY_WANT,)))))


def thing(clause: str, m: re.Match) -> str:
    rest = clause[m.end():m.end() + 200]
    begins = _LEADS.match(rest).end()
    ends = _ENDS.search(rest, max(0, begins - 1))
    return rest[:ends.start() if ends else None]


__all__ = ["ACTS", "AN_ACT", "FAULT", "ONLY_NOUNS", "doubted", "is_order", "thing", "without_faults"]
