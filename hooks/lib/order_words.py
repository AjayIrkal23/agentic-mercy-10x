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

from lib.bans import A_RUN, KEEP_OFF, NOT_NOW, OF_PROD, SPARED, ban_at, first_free, free_part, hands_off, keeps_secret, near, one_spelling, refuses, suggested, taken_back, takes_back
from lib.live_words import ANOTHER_PC, DATA, LIVE, OF_A_PAGE, WORK_KINDS, kept, live, operation, running, works
from lib.prompt_text import clauses
from lib.typed_text import unquoted
from lib.verb_use import ONLY_NOUNS, is_order, thing, without_faults

_OBJECT = r"(?= (?:up|out|off|down|the|all|every\w*|any|those|these|them|it|old|my|our|this|that|its|cache|logs?|data|db|database|unused|disk|tables?|collections?)\b)"  # not "very clear", "neat and clean"
_NO_NOTE = r"(?! ?(?:notif\w*|messages?|alerts?)\b)"  # "push notifications"
_VERBS = {
    "delete": rf"delet(?:e|es|ed|ing)|remov(?:e|es|ed|ing)|eras(?:e|ed|ing)|purg(?:e|ed|ing)|truncat(?:e|ed|ing)|destroy(?:ed|ing)?|prun(?:e|ed|ing)|retir(?:e|ing)|get rid|clean ?up|wip(?:e|ed|ing)"
              rf"|(?:drop|dropping|clear|clearing|clean|cleaning|reset|resetting|flush|empty){_OBJECT}",
    "stop": r"stop(?:ping)?|shut\w*|kill(?:ed|ing)?|paus(?:e|ed|ing)|disabl(?:e|ed|ing)|(?:turn|switch)\w* (?:\w+ ){0,3}off|(?:take|bring|make|put)\w* (?:\w+ ){0,4}down|downtime|cancel(?:ing)?",
    # "commit and push" and "push to main" are words for git; "push it to prod" is a deploy. "Migrate to react 19" is work on the code
    "release": r"(?:re)?-?deploy(?!ments?\b)\w*|(?:undo|revert)\w* (?:\w+ ){0,3}(?:deploy\w*|release)|releas(?:e|ing)|publish\w*|launch|roll\w* ?(?:back|out)|cut ?over|go(?:ing)? live|(?:make|take|get|bring|put|push|set|keep)\w* (?:\w+ ){0,4}(?:live|online|public)"
               rf"|ship(?:ping)?|(?:push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing))(?= (?:[\w']+ ){{0,8}}(?:dev|development|staging|prod|production|live|servers?|coolify|vercel|netlify|cloudflare|vps|{ANOTHER_PC})\b)"
               r"|migrat(?:e|ing)(?=\W*$| (?:it|now|and|also|please|properly|fast|everything|all|the (?:db|database|data|schema)|(?:in|on|to) (?:prod|production|the (?:new )?server|coolify|supabase))\b)|provision\w*|host(?:ing)? (?:it|this|that|them|everything|the|my)"
               r"|(?:perform|do|run|start|finish|complete|continue)\w* (?:\w+ ){0,4}(?:migrations?|deploy(?:ment)?|release|rollout|cut ?over|upgrade)",
    "restart": r"re-?start(?:ed|ing)?|reboot(?:ed|ing)?|reload(?:ed|ing)?|(?:switch|bring)\w* (?:\w+ ){0,3}(?:back )?(?:on|up|again)|start\w* (?:\w+ ){0,3}(?:back )?(?:up|again)",
    "toggle": r"(?:turn|switch)\w* (?:\w+ ){0,4}(?:on|off)|enable|disable",
    # work on data by its own name; "fix the backfill script" is work on code
    "data": r"(?:backfill|seed|migrate(?! (?:(?:the|my|our|this|whole|entire) )*(?:apps?|site|website|project|repo|code\w*|front ?end|back ?end|ui|build|library|packages?)\b)|dedupe)(?= (?:the|all|it|this|that|these|those|them|my|our|every\w*|old|existing|missing|now|again|in|on)\b|$)"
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
_OPENED_BY = {"stop": ("stop", "delete"), "release": ("release", "restart", "stop"), "change": ("release", "toggle", "delete", "stop"), "rows": ("data", "toggle", "delete")}
# "restart the worker" and "delete the old container" are no word for the firewall, and none for the rows of a database
_ONLY_WITH = {("change", "delete"): re.compile(r"\b(?:envs?|variables?|ports?|firewall|ufw|domains?|dns|ssl|certificates?|proxy|nginx|traefik|cron\w*|rules?|limits?|settings?|config\w*|secrets?|keys?|access|webhooks?)\b"),
              ("rows", "delete"): re.compile(rf"{DATA.pattern}|\b(?:users?|accounts?|tenants?|compan(?:y|ies)|orders?|invoices?|products?|logs?|backups?|dumps?|restore)\b")}
_ONLY_WITH |= {("change", "stop"): _ONLY_WITH["change", "delete"], ("rows", "toggle"): _ONLY_WITH["rows", "delete"]}
_ALONE = frozenset({"release", "data", "money", "send", "serve", "commit", "push", "secret"})  # the verb says enough, unless its object is a part of a page
_SURE = re.compile(r"(?:re)?-?deploy|go(?:ing)? live|cut ?over|roll|commit|pull request")  # nothing on a page is meant by these
_CODE = re.compile(r"\b(?:prs?|pull requests?|branch(?:es)?|main|master|dev|prod|production|github|repo|code|changes)\b")  # what is merged when it is no video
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
_NOT_YET = re.compile(r"\b(?:(?:is|are|was|were|has|have|it's)\s+(?:(?:still|also|even)\s+)?not|isn't|aren't|wasn't|hasn't|haven't)\s+(?:(?:yet|been|even)\s+){0,2}$")  # "it is not deployed yet" is news
_SHOWN_THERE = re.compile(r"\b(?:from|on|in|of) (?:the |my |our |this |that )?(?:[\w-]+ )?(?:web ?site|site|app|application|portal|platform)\b")  # "on my website is a banner remove it"
_SOMETHING_ELSE = re.compile(r"\s+(?!(?:exist|runn|remain)ing\b)\w{2,}ing\b")  # "stop loading all rows at once", "stop going live"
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


def _found(name: str, text: str):
    return re.finditer(rf"\b(?:{_VERBS[name]})(?![\w-])", text)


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
            return not (name == "stop" and _SOMETHING_ELSE.match(rest)) and running(what, near, context.lower())
        if what and not answer:
            return kept(what, near, clause)
        return live(_SHOWN_THERE.sub(" ", near) if name == "delete" else near, clause) or live(context.lower()) and (answer or not _left(_COUNTED.sub(" ", clause[:m.start()] + rest)))
    if m.group().startswith("merg"):
        return _bare(clause, m) or bool(_CODE.search(clause))
    return bool(_SURE.match(m.group())) or not OF_A_PAGE.search(rest) or bool(LIVE.search(rest))


def _stops_only_work(clause: str, m: re.Match, kind: str, ban: str) -> bool:
    """"Dont stop when i sleep" forbids nothing, and "stop it" or "stop the deployment" is no word for a deploy."""
    what = thing(clause, m)
    return bool(ban) and (not what.strip() or bool(_SOMETHING_ELSE.match(clause, m.end()))) or kind != "stop" and not _left(A_RUN.sub(" ", f"{' '.join(m.group().split()[1:-1])} {what}"))


def reads(own: str, kind: str, context: str = "", answer: bool = False, target: str = "", given: bool = False) -> str:
    """'yes', 'no' or '' for his own words in one message. ``context`` is what Claude had written before it: it can say what "them" are, never give the order.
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
    for clause, question in clauses(re.sub(r"\s[+&]\s", ", ", own)):
        clause = clause[:3000]  # nobody types a longer one, but a log without marks may be one
        wish = " should " in clause and _LEADS.search(clause)  # "if someone opens a, it should forward them to b"
        if question and not wish or target == "prod" and (keep_off or DEV.search(clause)) and not _ALSO_PROD.search(clause):
            continue
        for name in _OPENED_BY.get(kind, (kind,)):
            only = _ONLY_WITH.get((kind, name))
            if only and not only.search(clause) and not only.search(context.lower()):
                continue
            for m in _found(name, clause):
                before, ban = near(clause, m), ban_at(clause, m, anywhere=name == "secret" or m.group() in ONLY_NOUNS)
                if _MEANWHILE.search(before) or m.group().endswith("ed") and _NOT_YET.search(before) or name == "stop" and _stops_only_work(clause, m, kind, ban):
                    continue
                if ban == "no":  # "dont push to main" is no word against dev, and "close the chat and dont start it again" none against a server
                    of_prod = target == "dev" and OF_PROD.search(clause) and not DEV.search(clause)
                    if not of_prod and (name in (kind, "release") or name in ("restart", "data") and _opens(clause, name, m, context, answer)):
                        verdict = "no"
                    ordered -= {name} if takes_back(clause, m) and not of_prod else set()
                if not ban and (name == "secret" or is_order(clause, m, agreed)) and _opens(clause, name, m, context, answer) and (
                        given or agreed or not _TOLD.search(before)):  # "the client asked to delete the old rows, do it"
                    ordered.add(name)
        whole = kind in (*WORK_KINDS, "stop") and operation(clause)
        if whole and not (ban := ban_at(clause, whole)) and (
                whole.group() == "downtime" or is_order(clause, whole) and not _TOLD.search(near(clause, whole))):  # "I have asked the clients for 30 min of downtime"
            return "yes"
        verdict = verdict or ("no" if whole and ban == "no" else "")
        about = own[:2000] if _LEADS.search(clause) or kind == "rows" and not _left(_VERB_AND_IT.sub(" ", clause, count=1)) else clause  # "some entries are missing in production, add them"
        named = {m.start() for m in works(clause, kind, SPARED.sub(" ", free_part(about)))}  # the thing that runs stands in what is not forbidden
        for m in works(clause, kind, about):
            ban = ban_at(clause, m)
            if not ban and m.start() in named and (wish or is_order(clause, m)) and not _TOLD.search(near(clause, m)):
                return "yes"
            if ban == "no" and kind != "release" and LIVE.search(clause[max(0, m.start() - 60):m.end() + 60]):  # "dont change the env on the server" is no word against a deploy
                verdict = verdict or "no"
    if ordered:
        return "no" if kind == "secret" and keeps_secret(own) else "yes"
    if kind in ("release", "change") and not verdict and not given and len(own.split()) <= 50 and _OUTAGE.search(own) and first_free(_REPAIR, own) and not OF_A_PAGE.search(own):
        return "yes"  # "the site is down, fix it fast"
    if kind == "rows" and answer and not verdict and DATA.search(context.lower()) and any(first_free(_CARRIES_OUT, c) and not q for c, q in clauses(own)):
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
    for sentence in re.split(r"(?<=[?!\n])|(?<=\.)(?=\s)", one_spelling(unquoted(text))):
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
                only = _ONLY_WITH.get((kind, name))
                for m in _found(name, sentence) if not only or only.search(before + sentence) else ():
                    if not ban_at(sentence, m) and (asks_for_it or not _OTHERS_SAY.search(sentence[:m.start()])) and _opens(sentence, name, m, before, False):
                        return True
            verb = next((m for m in works(sentence, kind, before + sentence) if not ban_at(sentence, m)), None) if not OF_A_PAGE.search(sentence) else None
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
    return not NOT_NOW.search(first) and (bool(_YES.match(own)) or bool(_GO.match(own)) and not _left(_PLAN.sub(" ", first)))


def says_do_so(own: str) -> bool:
    """ "do this", "implement it" at the end: he hands over a text that says what to do."""
    return bool(first_free(_DO_SO, one_spelling(own)))


def waits(own: str) -> bool:
    """The order says itself that other work comes first."""
    return bool(_LATER.search(own))


__all__ = ["DEV", "PROD", "asks_him", "reads", "offers", "goes_ahead", "refuses", "says_do_so", "waits"]
