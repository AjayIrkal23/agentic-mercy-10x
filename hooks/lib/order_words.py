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

from lib.live_words import DATA, LIVE, OF_A_PAGE, WORK, WORK_KINDS, live, operation, work
from lib.prompt_text import clauses
from lib.typed_text import unquoted

_OBJECT = r"(?= (?:up|out|off|down|the|all|every\w*|any|those|these|them|it|old|my|our|this|that|its|cache|logs?|data|db|database|unused|disk|tables?|collections?)\b)"  # not "very clear", "neat and clean"
_NO_NOTE = r"(?! ?(?:notif\w*|messages?|alerts?)\b)"  # "push notifications"
_VERBS = {
    "delete": rf"delet(?:e|es|ed|ing)|remov(?:e|es|ed|ing)|eras(?:e|ed|ing)|purg(?:e|ed|ing)|truncat(?:e|ed|ing)|destroy(?:ed|ing)?|prun(?:e|ed|ing)|retir(?:e|ing)|get rid|clean ?up|wip(?:e|ed|ing)"
              rf"|(?:drop|dropping|clear|clearing|clean|cleaning|reset|resetting|flush|empty){_OBJECT}",
    "stop": r"stop(?:ping)?|shut\w*|kill(?:ed|ing)?|paus(?:e|ed|ing)|disabl(?:e|ed|ing)|(?:turn|switch)\w* (?:\w+ ){0,3}off|(?:take|bring|make|put)\w* (?:\w+ ){0,4}down|downtime|cancel(?:ing)?",
    "release": r"(?:re)?-?deploy(?!ments?\b)\w*|(?:undo|revert)\w* (?:\w+ ){0,3}(?:deploy\w*|release)|releas(?:e|ing)|publish\w*|launch|roll\w* ?(?:back|out)|cut ?over|go(?:ing)? live|(?:make|take|get|bring|put|push|set|keep)\w* (?:\w+ ){0,4}(?:live|online|public)"
               rf"|ship(?:ping)?|push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing)|migrat(?:e|ing)|provision\w*|raise (?:a |the )?(?:pr|pull request)|host(?:ing)? (?:it|this|that|them|everything|the|my)"
               r"|(?:perform|do|run|start|finish|complete|continue)\w* (?:\w+ ){0,4}(?:migrations?|deploy(?:ment)?|release|rollout|cut ?over|upgrade)",
    "restart": r"re-?start(?:ed|ing)?|reboot(?:ed|ing)?|reload(?:ed|ing)?|(?:switch|bring)\w* (?:\w+ ){0,3}(?:back )?(?:on|up|again)|start\w* (?:\w+ ){0,3}(?:back )?(?:up|again)",
    "toggle": r"(?:turn|switch)\w* (?:\w+ ){0,4}(?:on|off)|enable|disable",
    # work on data by its own name; "fix the backfill script" is work on code
    "data": r"(?:backfill|seed|migrate|dedupe)(?= (?:the|all|it|this|that|these|those|them|my|our|every\w*|old|existing|missing|now|again)\b|$)"
            r"|(?:run|execute|apply|start|do|perform|finish|re-?run)\w* (?:\w+ ){0,4}(?:backfill\w*|seed\w*|migrations?|dedup\w*)",
    "money": r"refund|pay|charg\w*|transfer|captur\w*|settl\w*|subscribe|buy|purchase|rent|(?:create|send|issue|cancel|void) (?:\w+ ){0,3}(?:invoices?|subscriptions?|payments?)",
    "send": r"send(?:ing)?|shar(?:e|ing)|publish\w*|(?:e-?)?mail(?:ing)?|post(?:ing)?|repl(?:y|ying)|forward (?:it|this|that|the)|approve|unsubscri\w*",
    # "start the server", "run the app", "spin it up": the verb has to have an app as its object
    "serve": r"(?:start|run|launch|serve|open|boot|spin)\w* (?:\w+ ){0,4}(?:servers?|apps?|dev|frontend|backend|site|website|project"
             r"|localhost|vite|storybook|preview|up)",
    "commit": rf"commit\w*|push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing)|pull request|pr|releas(?:e|ing)|(?:re)?-?deploy\w*|ship|go live|make (?:\w+ ){{0,3}}live",
    # to the branch that is live: "commit it" and "raise a pr" are no word for that
    "push": rf"push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing)|releas(?:e|ing)|ship(?:ping)?|(?:re)?-?deploy(?!ments?\b)\w*|publish\w*|launch|roll\w* ?out|cut ?over|go(?:ing)? live"
            r"|(?:make|take|get|bring|put|set|keep)\w* (?:\w+ ){0,4}(?:live|online|public)|(?:do|run|start|finish|complete)\w* (?:\w+ ){0,4}(?:deploy(?:ment)?|release|rollout|cut ?over)",
    "secret": r"\.?envs?|secrets?|credentials?|passwords?|tokens?|ssh|keys?",
}
_OPENED_BY = {"stop": ("stop", "delete"), "release": ("release", "restart", "stop"), "change": ("release", "restart", "toggle", "delete", "stop"), "rows": ("data", "toggle", "delete")}
_ALONE = frozenset({"release", "data", "toggle", "money", "send", "serve", "commit", "push", "secret"})  # the verb says enough, unless its object is a part of a page
_SURE = re.compile(r"(?:re)?-?deploy|go(?:ing)? live|cut ?over|roll|commit|pull request")  # nothing on a page is meant by these
_CODE = re.compile(r"\b(?:prs?|pull requests?|branch(?:es)?|main|master|dev|prod|production|github|repo|code|changes)\b")  # what is merged when it is no video
_BAN = re.compile(r"\b(?:no|not|never|nothing|don'?t|without|leave|untouched)\b(?: [\w']+){0,5} (?:prod|production)\b|\b(?:only dev|dev only)\b")  # "from now on only dev"
# "dont touch main, just push it": then only a clause that names it can still mean it. "It is not in prod, push it" is no ban
_KEEP_OFF = re.compile(r"\b(?:don'?t|do not|never|nothing|without|leave|untouched|won'?t)\b(?: [\w']+){0,5} (?:main|master|prod|production)\b|\b(?:only dev|dev only)\b")
DEV, PROD = (re.compile(rf"(?<![a-z])(?:{names})(?![a-z])") for names in ("dev|development|staging|sandbox", "prod|production"))
_ALSO_PROD = re.compile(r"\b(?:prod|production|live|main|master|both|all|every\w*|release)\b")  # beside "dev" in one clause
_A_PLACE = re.compile(rf"{DEV.pattern}|{_ALSO_PROD.pattern}")
_ONLY_WHERE = re.compile(r"\W*(?:(?:dev|development|staging|prod|production|main|master|live|on|to|in|the|and|both|now|also|too|as well|pls|please|bro|first|then)\b\W*)+")  # nothing but where, and when
_GOES_OUT = re.compile(r"\b(?:deploy\w*|push\w*|releas\w*|merg\w*|live|prod|production)\b")
_MEANWHILE = re.compile(r"\b(?:while|during) $")  # "missed nothing while merging" is no ban
_LEADS = re.compile(r"\b(?:forward|redirect|route|point)\w*\b")  # "one more thing in coolify: who opens a, forward them to b"
_CARRIES_OUT = re.compile(r"\b(?:release|apply|approve|update|run|fix|correct|set|merge|import|move)\b")
_OUTAGE = re.compile(r"\b(?:down|offline|crash\w*|unreachable|bad gateway|50[234]|not (?:opening|loading|reachable|coming up))\b")
_REPAIR = re.compile(r"\b(?:fix\w*|solve|resolve|restore|repair|bring|asap|urgent\w*|do something)\b")
_NOT = re.compile(r"\b(?:don'?t|do not|doesn'?t|never|without|no need|not to|must not|should ?n[o']t|won'?t|will not|nothing|not)\s+(?:\w+\s+){0,3}$|\bstop\s+$")  # "stop deploying"; "stop the container and delete it" is two orders
_HE_DOES = re.compile(r"\b(?:i|we)(?:'ll| will| can| may| might|(?: am|'m) going to)\s+(?:\w+\s+)?$")  # "I will delete the bucket myself"
_IT_WILL = re.compile(r"\b(?:it|he|she|they|this|that|which|who|app|button|code|system|cron|job|script)(?:'ll| will| would| can| could| may| might| should| must| does| did)\s+(?:\w+\s+)?$")  # "it will delete it"
_CLEANS_UP = re.compile(r"(?:^|\b(?:please|and|then|also|now|to|you|ok|yes|just|do|run|start|finish)(?: the| a)?)\s*$")  # "do the cleanup", not "pause the repo cleanup"
_SHOWN_THERE = re.compile(r"\b(?:from|on|in|of) (?:the |my |our |this |that )?(?:[\w-]+ )?(?:web ?site|site|app|application|portal|platform)\b")  # "from my website remove the banner"
_PASSIVE = re.compile(r"\b(?:be|gets?|is|are|once|when|until|till)\s+(?:\w+\s+){0,3}$")  # "should be deleted", "once it is built and deployed"; "I deleted it" is news and no order
_ALSO_NOUNS = frozenset("deploy release restart push reload reboot rollback cutover launch".split())
_A_NOUN = re.compile(r"\b(?:the|an?|our|your|my|last|latest|next|each|every|this|that) (?:\w+ )?$")  # "the deploy failed"; "do the deploy" is another form of the verb
_EXPLAINS = re.compile(r"\b(?:explain|describe|understand)\b[^.]{0,40}$|\bhow (?:to|does|do|the|it|we|you|i)\b[\w ]{0,30}$")
_IT_DOES = re.compile(r"\b(?:it|he|she|this|that|which|who|app|button|code|system)\s+(?:\w+\s+)?$")
_TOLD = re.compile(r"(?:\b(?:recommend|suggest|advis|propos)\w*|(?<!\bi )(?<!\bwe )\b(?:said|says|told|asked|asks|wrote|writes|mentioned))\b (?:\w+ ){0,4}$")  # "the client asked us to delete .."
_LATER = re.compile(r"\b(?:once|after|when|then|at the end|finally|tonight|later)\b")
_GO = re.compile(r"^\W*(?:yes+|yeah|yep|yup|ya+|ok(?:ay)?|sure|go+|do it|do that|do this|do all|proceed|continue|confirm\w*|approved?|haa?n"
                 r"|carry on|start|both|all)\b")
_YES = re.compile(r"^\W*(?:yes+|yeah|yep|yup|ya+|sure|confirm\w*|approved?|haa?n|do (?:it|that|this|all|both))\b")
# what may stand in a go-ahead beside filling words: "ok go with option 2", "go ahead with the deletion"
_PLAN = re.compile(r"\b(?:carry|on|deletion|removal|clean ?up|restart|deploy\w*|release|rollout|migration|backfill|changes?|fix(?:es)?|plan|proposal|recommend\w*|suggest\w*|options?|steps?|phases?|points?|\d+)\b")
_REFUSES = re.compile(r"^\W*(?:no+\b|nope|nah|don'?t|do not|not (?:now|yet)|never|skip|cancel|leave|keep|wait\b)")
_DO_SO = re.compile(r"\b(?:do|implement|apply|finish) (?:it|this|that|thus|so|all|them)(?: like (?:that|this))?(?: (?:please|now|bro|properly|fast|then|also))*\W*$|\bdo (?:it|this) like (?:that|this)\b")  # below a proposal he pasted
_FILLING = re.compile(r"\b(?:yes+|ya+|yeah|yep|ok(?:ay)?|sure|please|bro|now|and|then|also|just|go|ahead|do|can|could|you|i|want|need|to|it|its|them|that|this|those|these|all|everything|both|of|fully|completely|properly"
                      r"|shall|may|me|ready|recommend|would|permanently|if|needed|from|there|here|too|once|again|first|for|me|the|a|rest|lets?|will|should|be|done|start|with|every|single|one|thing|things|up|out|off|asap|fast"
                      r"|proceed|continue|approved?|perfect|fine|great|good|nice|correct|agreed?)\b")
_PROPOSES = re.compile(r"\?|\b(?:shall|should|may|can) i\b|\b(?:do you )?want me to\b|\bok(?:ay)? to\b|\bsay (?:the word|yes|go|push|deploy)\b|\bwait\w* (?:for|on)\b|\byour (?:ok|word|go|yes|approval)\b|\bi(?: \w+)? recommend\b|\bmy recommendation\b|^\W*recommend(?:ed|ation)?\b|\bi(?:'d| would)\b|\bready to\b"
                       r"|\bnext(?: step)?s?:|\bneeds? you")
_OTHERS_SAY = re.compile(r"(?:\b(?:recommends|suggests|advises|proposes|says|asks|wants|writes|tells|mentions)|\b(?:he|she|they|client|customer|manager|boss|team|support|\w+s) (?:\w+ ){0,2}"
                         r"(?:recommend|suggest|advise|propose|say|said|told|asked|want|wrote|mentioned|plan)(?:ed)?)\b[^?]{0,80}$")  # "they recommend to delete .."


def _found(name: str, text: str):
    return re.finditer(rf"\b(?:{_VERBS[name]})(?![\w-])", text)


def _ordered(clause: str, m: re.Match) -> bool:
    """The verb at ``m`` is an order to Claude: nobody tells what happened, what the program does or what he will do himself."""
    before, word = clause[:m.start()], m.group()
    if word.endswith("ed"):
        return bool(_PASSIVE.search(before))
    noun = word in _ALSO_NOUNS and _A_NOUN.search(before) and not re.match(r" (?:it|them|this|everything)\b", clause[m.end():])  # "with the video push it to github"
    if _EXPLAINS.search(before) or noun or word == "cleanup" and not _CLEANS_UP.search(before):
        return False
    return not (_HE_DOES.search(before) or _IT_WILL.search(before) or word.endswith("es") and _IT_DOES.search(before))


def _left(text: str) -> str:
    """What a sentence holds beside filling words."""
    return _FILLING.sub("", text).strip(" '.,?!:\n-")


def _bare(sentence: str, m: re.Match) -> bool:
    """The verb at ``m`` has no object of its own here: "delete them", "restart it?". What it means stands in front."""
    return not _left(sentence[:m.start()] + " " + sentence[m.end():])


def _opens(clause: str, name: str, m: re.Match, context: str, answer: bool) -> bool:
    rest, bare = clause[m.end():], _bare(clause, m)
    if name not in _ALONE:
        return live(_SHOWN_THERE.sub(" ", clause) if name == "delete" else clause) or (bare or answer) and live(context.lower())
    if m.group().startswith("merg"):
        return bare or bool(_CODE.search(clause))
    if re.match(r"\s*(?:button|page|screen|tab|modal|dialog|pop ?up|icon|link|section|menu|form|option|toggle|label|message|log)s?\b", rest):
        return False  # "the deploy button is missing"
    return bool(_SURE.match(m.group())) or not OF_A_PAGE.search(rest) or bool(LIVE.search(rest))


def reads(own: str, kind: str, context: str = "", answer: bool = False, target: str = "", given: bool = False) -> str:
    """'yes', 'no' or '' for his own words in one message. ``context`` is what Claude had written before it: it can say what "them" are, never give the order.
    ``target``: "dev" or "prod" when the call names one of them. "Only dev" forbids what does not say that it is dev, and "deploy to dev" opens no production.
    ``given``: somebody else's text, and he said "do this" about it."""
    keep_off = target == "prod" and _KEEP_OFF.search(own)
    verdict = "no" if keep_off or kind in (*WORK_KINDS, "stop", "delete") and _BAN.search(own) and target != "dev" else ""
    for clause, question in clauses(re.sub(r"\s[+&]\s", ", ", own)):
        clause = clause[:3000]  # nobody types a longer one, but a log without marks may be one
        wish = " should " in clause and _LEADS.search(clause)  # "if someone opens a, it should forward them to b"
        if question and not wish or target == "prod" and (keep_off or DEV.search(clause)) and not _ALSO_PROD.search(clause):
            continue
        for name in _OPENED_BY.get(kind, (kind,)):
            for m in _found(name, clause):
                if _MEANWHILE.search(clause[:m.start()]):
                    continue
                if _NOT.search(clause[:m.start()]):
                    verdict = verdict or ("no" if name in (kind, "release") else "")
                elif _ordered(clause, m) and _opens(clause, name, m, context, answer) and (
                        given or not _TOLD.search(clause[:m.start()]) or _DO_SO.search(own)):  # "the client asked to delete the old rows, do it"
                    return "yes"
        whole = kind in (*WORK_KINDS, "stop") and operation(clause)
        if whole and not any(p.search(clause[:whole.start()]) for p in (_NOT, _HE_DOES, _EXPLAINS)) and (
                whole.group() == "downtime" or not _TOLD.search(clause[:whole.start()])):  # "I have asked the clients for 30 min of downtime"
            return "yes"
        any_work = work(clause, kind, own if _LEADS.search(clause) else clause)
        if any_work and not any(p.search(clause[:any_work.start()]) for p in (_NOT, _HE_DOES, _TOLD)):
            return "yes"
    if kind in ("release", "change") and not verdict and not given and len(own.split()) <= 50 and _OUTAGE.search(own) and _REPAIR.search(own) and not OF_A_PAGE.search(own):
        return "yes"  # "the site is down, fix it fast"
    if kind == "rows" and answer and not verdict and DATA.search(context.lower()) and any(_CARRIES_OUT.search(c) and not q for c, q in clauses(own)):
        return "yes"  # "Release the held-back records?" - "release the 18 now"
    if kind in ("release", "push") and not verdict and _ONLY_WHERE.fullmatch(own) and _GOES_OUT.search(context.lower()) and (
            _ALSO_PROD if target == "prod" else _A_PLACE).search(own):
        return "yes"  # "Say "prod" if you want it there too." - "prod"
    return verdict


def asks_him(text: str) -> bool:
    """The end of a text of Claude asks him for something: a question, "say push", "waiting for your ok"."""
    return bool(_PROPOSES.search(unquoted(text[-1500:]).lower()))


def offers(text: str, kind: str, target: str = "") -> bool:
    """This text of Claude offers that kind of change: "The worker container hangs. Restart it?" The sentence that offers has to name the act; only for "it" does
    the sentence before say what it is about. So "yes" to one question opens nothing that stands beside it, nor what Claude only quotes, and "Deploy to dev?" no production."""
    before = ""
    for sentence in re.split(r"(?<=[?!\n])|(?<=\.)(?=\s)", unquoted(text).lower()):
        if not sentence.strip():
            continue
        if _PROPOSES.search(sentence):
            asks_for_it = not _left(_PROPOSES.sub(" ", sentence))
            if asks_for_it:
                sentence, before = before, ""  # "I can delete the old images to free 20 GB. Should I?"
            if target == "prod" and DEV.search(sentence) and not _ALSO_PROD.search(sentence):
                before = sentence
                continue
            for name in _OPENED_BY.get(kind, (kind,)):
                for m in _found(name, sentence):
                    if not _NOT.search(sentence[:m.start()]) and (asks_for_it or not _OTHERS_SAY.search(sentence[:m.start()])) and _opens(sentence, name, m, before, False):
                        return True
            verb = WORK.search(sentence)
            if verb and not OF_A_PAGE.search(sentence) and (asks_for_it or not _OTHERS_SAY.search(sentence[:verb.start()])) and (
                    work(sentence, kind, before + sentence if _bare(sentence, verb) else sentence)):
                return True
        before = sentence
    return False


def goes_ahead(own: str, only: bool = False) -> bool:
    """ "yes", "ok do it", "go ahead with the deletion". The "ok" in "ok look at this mail" is none: behind a weak word the first clause holds nothing else.
    ``only``: his whole message holds nothing else."""
    if only:
        return bool(_GO.match(own)) and not _left(own)
    first = re.split(r"[,;.!?\n]|\b(?:and|but|then|also|so)\b", re.sub(r"^\W+", "", own), maxsplit=1)[0]
    return bool(_YES.match(own)) or bool(_GO.match(own)) and not _left(_PLAN.sub(" ", first))


def refuses(own: str) -> bool:
    return bool(_REFUSES.match(own))


def says_do_so(own: str) -> bool:
    """ "do this", "implement it" at the end: he hands over a text that says what to do."""
    return bool(_DO_SO.search(own))


def waits(own: str) -> bool:
    """The order says itself that other work comes first."""
    return bool(_LATER.search(own))


__all__ = ["DEV", "PROD", "asks_him", "reads", "offers", "goes_ahead", "refuses", "says_do_so", "waits"]
