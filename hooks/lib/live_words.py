"""live_words.py: what a sentence of his is about: something that runs or keeps data, or only a part of a page. For `order_words.py`, which knows the verbs.

    live(near, whole)               the words near a verb name something that runs or keeps data
    kept(what, near, whole)         the object of "delete" is such a thing, by its own words, or by the place it is taken from
    running(what, near, before)     the object of "restart" is a program on a server
    works(clause, kind, about)      the verbs of any work on that: "change the env on the server"
    operation(clause)               a whole system is moved: releases, settings, rows and stopping the old one in one order. A deletion stays a word of its own
    about(text, kind)               the same without a list of verbs, for a text that Claude had offered and that he sends back with "do this"
"""
from __future__ import annotations

import re
from typing import Iterator

WORK_KINDS = ("release", "change", "rows")  # any work on a server opens these

# What runs or keeps data, whatever else a sentence says; then words that also name parts of a page or of the code.
_KEEPS = (r"db|databases?|collections?|volumes?|servers?|containers?|backups?|deployments?|envs?|env(?:ironment)? var\w*|dns|buckets?|coolify|cloudflare|cdn|contabo|vps|ec2|aws"
          r"|cron\w*|proxy|traefik|nginx|firewall|ufw|ssl|docker|pm2|mongo\w*|postgres\w*|redis|v?cpus?|cores|swap")
_PLACES, _CODE_HOST = "prod|production|staging", r"github|repos?|repositor(?:y|ies)|branch(?:es)?"
ANOTHER_PC = r"(?!(?:my|this|the|your|an?|own|local|full|whole|same|personal|laptop|on|in|to|from|of|for|with|and|or|related|typing) )[\w']{2,20} (?:pcs?|laptops?)"  # "push it to anna's pc too", not "my pc"
LIVE = re.compile(rf"\b(?:{_KEEPS}|{_PLACES}|{_CODE_HOST}|{ANOTHER_PC})\b")
_A_THING = re.compile(rf"\b(?:{_KEEPS}|{_CODE_HOST})\b|\b(?:{_PLACES})\W*$")  # "the production banner" is a banner
_DATABASES = r"db|databases?|mongo\w*|postgres\w*|redis|supabase|clickhouse|mysql"
_STORE = re.compile(rf"\b(?:{_KEEPS}|{_DATABASES}|s3|r2|minio)\b")
_NOT_ONLY_CODE = re.compile(rf"{_STORE.pattern}|\b(?:{_PLACES}|{ANOTHER_PC}|disk|(?:\d+ ?)?[gmt]b)\b")
_IN_A_STORE, _IN_A_DATABASE = (re.compile(rf"\b(?:from|in|on|at|of|inside)\s+(?:[\w-]+\s+){{0,3}}?(?:{names})") for names in (_STORE.pattern, rf"\b(?:{_DATABASES})\b"))
# "add a licence file to the repo" is work on files, "make the repo private" is a setting there
_AT_THE_HOST = re.compile(r"\b(?:private|public|visibility|secrets?|variables?|webhooks?|protect\w*|collaborators?|access|permissions?|rules?|settings?|archive|transfer|renam\w*|deploy keys?"
                          r"|(?:creat\w*|make) (?:(?:an?|the|one|new|git|github|single|separate|empty) ){0,5}repo(?:sitory)?)\b")
_HOLDS = r"data|tables?|rows?|records?|entry|entries|logs?|hosts?|domains?|storage|infra(?:structure)?|process(?:es)?|workers?|jobs?|bots?|instances?|machines?|users?|accounts?|tenants?|compan(?:y|ies)"
_CODE_TOO = r"files?|folders?|images?|variables?|settings?|services?|apps?|application|environments?|sites?|website|platforms?|portals?|systems?|ports?|secrets?"
_MAYBE = re.compile(rf"\b(?:{_HOLDS}|{_CODE_TOO})\b")
_HOLDS = re.compile(rf"\b(?:{_HOLDS})\b")
_RUNS = re.compile(rf"\b(?:{_KEEPS}|apis?|back ?end|front ?end|apps?|application|services?|workers?|queues?|jobs?|bots?|process(?:es)?|schedulers?|gateways?|clusters?|pods?|stacks?|instances?|sites?|website|system|platforms?|portals?|prod|production|staging|live)\b")
_RUNS_ELSEWHERE = re.compile(  # what he also restarts all day, on his own desk or in a page
    r"\b(?:pc|laptop|computer|phone|mobile|emulator|simulator|devices?|sessions?|(?:sub ?)?agents?|claude|terminal|ide|editor|browser|chrome|metro|expo|timer|animations?|videos?|audio|music|game|carousel|counter|downloads?|uploads?|tests?"
    r"|builds?|workflows?|tasks?|audits?|reviews?|scans?|research|chats?|conversation|(?:mcp|language|typescript|dev|vite) servers?|whatever|whichever|wifi|router|printer|cameras?)\b")
_A_PROGRAM, _IN_PROD = re.compile(r"\W*(?:the )?[a-z][a-z0-9.]*[-_][\w.-]*\W*"), re.compile(rf"\b(?:on|in) (?:the )?(?:{_PLACES})\b")
OF_A_PAGE = re.compile(
    r"\b(?:buttons?|pages?|screens?|modals?|dialogs?|pop ?ups?|tabs?|sections?|columns?|headers?|footers?|navbars?|nav|sidebars?|cards?|icons?|labels?|ui|ux|designs?|components?|css|colou?rs?"
    r"|styles?|fields?|forms?|filters?|menus?|toasts?|badges?|tooltips?|animations?|spac(?:es?|ing)|padding|margins?|borders?|shadows?|code|console logs?|imports?|functions?|comments?|skills?|hooks?|agents?"
    r"|drop ?downs?|scroll\w*|fonts?|layouts?|widgets?|charts?|graphs?|features?|options?|steps?|titles?|placeholders?|checkbox\w*|toggles?|sliders?|links?|notifications?|limits?|typescript|chats?)\b")
_A_DATABASE = re.compile(r"\b(?:(?:the |our |my )?(?:prod|production|live|staging) )?(?:db|databases?|collections?|mongo\w*|postgres\w*|redis)\b(?! (?:containers?|servers?|memory|limits?|config\w*|settings?|env\w*|ports?|volumes?)\b)")
_ENTRIES = (r"(?:users?|accounts?|entry|entries|rows?|records?|roles?|counts?|totals?|prices?|values?|orders?|invoices?|products?|customers?|employees?|compan(?:y|ies)|data"
            r"|messages?|templates?|names?|quantit(?:y|ies)|stock|amounts?|rates?|pass(?:es)?)")
_IN_LIVE_DATA = re.compile(rf"\b{_ENTRIES}\b(?=.{{0,120}}\b(?:prod|production|(?:in|on|from) live|live (?:data|db|database|system|app))\b)|\b(?:prod|production|(?:in|on|from) live|live (?:data|db|database|system|app))\b(?=.{{0,120}}\b{_ENTRIES}\b)")
DATA = re.compile(r"\b(?:data|db|databases?|collections?|tables?|rows?|records?|entry|entries|mongo\w*|postgres\w*|redis|seed|backfill|migrat\w*|duplicates?|insert|import)\b")

_FOR_HIM = r" (?:me|us)\b(?! (?:(?:the|an?|full|root|super|my) )*(?:access|permissions?|admins?|rights?|roles?|owners?)\b)"  # "give me the url of the server", not "give me access to it"
_A_TEXT = r" (?:(?:an?|the|one|short|small|detailed|proper) )*(?:plans?|scripts?|reports?|lists?|notes?|docs?|documents?|drafts?|summary)\b"  # "make a list of what runs in production"
WORK = re.compile(
    rf"\b(?:forward|redirect|route|split|pin|limit|pause|resume|reserve|allocate|set|set ?up|(?:send|make|giv(?:e|ing)|creat(?:e|ed|ing))(?!{_FOR_HIM}|{_A_TEXT})|add|assign|(?:updat|upgrad|chang|mov|migrat|configur|rotat|enabl|renam)(?:e|ed|ing)|(?:fix|adjust|connect|install)(?:ed|ing)?"
    r"|modify|edit|sync(?:ing)?|correct(?= (?:it|them|the|this|that|these|those|all|my|our|every\w*)\b)|host|put|upload|copy|apply|point|map|renew|restore|import|insert|seed|backfill|switch|increase|reduce|tune|finish|complete"
    r"|(?:open|close|allow|block|expose|whitelist) (?:\w+ ){0,3}(?:ports?|ips?|firewall|access)|do (?:it|this|that|the same|same))\b"
    r"|^\W*(?=.*\b(?:as well|also|too)\b)(?:(?:and|also|then|please|the|same|yes|ok|now)\s+)*(?:in|on|for|at|prod|production)\b")  # "and on the server as well"
_LOOKS = re.compile(r"\b(?:colou?rs?|css|fonts?|icons?|layouts?|designs?|cards?|buttons?|padding|margins?|spacing|borders?|shadows?|animations?|ui|ux|responsive|look(?:s|ing)? (?:\w+ )?(?:better|good|nice|clean\w*|bad|ugly|like))\b")  # "the color of the server card"
# "use that server for the tests too", "put the server name in the header": a server that only helps, or that a page shows
_HELPS_OR_SHOWN = re.compile(
    r"\b(?:run|start|use|launch|execut|speed)\w* (?:[\w']+ ){0,6}?(?:tests?|builds?|checks?|ci|suites?|lint\w*)\b(?! (?:data|db|database|servers?|env\w*|users?|accounts?|records?)\b)"
    r"|\bfor (?:[\w']+ ){0,3}(?:tests?|testing|builds?|building|checks?|ci)\b"
    r"|\b(?:servers?|containers?|databases?|deployments?|backups?|branch(?:es)?|repos?) (?:names?|status\w*|states?|counts?|lists?|details?|info|labels?|health|uptime)\b"
    r"|\b(?:in|on|to|into|at|inside|of) (?:[\w']+ ){0,3}(?:headers?|footers?|nav\w*|sidebars?|pages?|screens?|modals?|dialogs?|tabs?|cards?|drop ?downs?|menus?|panels?|dashboards?|tooltips?)\b"
    r"|\b(?:add|make|create|build|design|show|display|give)\w* (?:[\w']+ ){0,3}(?:pages?|screens?|sections?|cards?|tabs?|buttons?|modals?|dialogs?|views?|widgets?|charts?|panels?|dashboards?|columns?|filters?|toggles?|labels?)\b")
_NEVER_SHOWN = re.compile(r"\b(?:coolify|cloudflare|contabo|aws|ec2|vps|nginx|traefik|dns|prod|production)\b")  # "in the coolify dashboard set the limit"

# a server that is a part of the code: "set up an express server", "add the mcp server", "move the filter to the server"
_OF_THE_CODE = re.compile(
    r"\b(?:mcp|express|fastify|flask|django|mock|stub|fake|local|localhost|websocket|socket|ws|graphql|language|vite|next(?:\.?js)?|typescript) servers?\b"
    r"|\bserver[- ]?(?:side|(?:components?|actions?|code|functions?|logic|render\w*|types?|folders?|package|routes?|props|tests?|modules?))\b"
    r"|\b(?:client|frontend|front end|browser|logic|validations?|calculations?|filter\w*|pagination|sorting|formatting|parsing|components?|helpers?)\b(?=.*\bservers?\b)")
_SERVER = re.compile(r"\bservers?\b")

_SYSTEM = r"(?:servers?|vps|hosts?|hosting|coolify|machine|instance|infra(?:structure)?|setup|cloud|account)\b"
_MOVES = r"\b(?:mov|migrat|shift|transfer|switch)(?:e|ing|ring)?\b (?:[\w']+ ){0,14}?"
_OPERATION = re.compile(
    rf"{_MOVES}(?:vps\b|hosting\b|coolify\b|contabo\b|infra(?:structure)?\b(?![- ]?ai)|(?:from|to|into) (?:the |my |our |this |that )?(?:old|new|other|another|second) {_SYSTEM})"
    rf"|\b(?:do(?:ing)?|make(?!{_A_TEXT})|(?:run|start|finish|complete|continue|perform)\w*) (?:[\w']+ ){{0,6}}?(?:migration|cut ?over|switch ?over)\b(?! (?:scripts?|files?|code|plan|docs?|tests?|pages?)\b)"
    r"|\bcut ?over to\b|\bset(?:ting)? ?up (?:[\w']+ ){0,4}(?:(?:new|other|second) (?:\w+ )?servers?|vps|coolify)\b|(?<!no )(?<!zero )(?<!any )(?<!less )(?<!without )(?<!avoid )(?<!minimal )\bdowntime\b")
# "move all the things from the old to the new": of a whole system, not "move the functions from the old file to the new one"
_FROM_OLD_TO_NEW = re.compile(rf"{_MOVES}(?:from|to|into) (?:the |my |our )?(?:old|new)(?: ones?)?(?= to\b|\W*$)")
_WHOLE = re.compile(r"\b(?:everything|all|whole|complete|entire|production|prod|data|db|databases?|apps?|sites?|services?)\b")
_FILES = re.compile(r"\b(?:files?|folders?|functions?|logic|tables?|lists?|styles?|texts?|names?)\b")


def _outside(clause: str) -> str:
    """The clause without a "server" that is a part of the code."""
    return _SERVER.sub(" ", clause) if _OF_THE_CODE.search(clause) and not _NEVER_SHOWN.search(clause) else clause


def live(near: str, whole: str = "") -> bool:
    """He dictates half a page without a full stop. What speaks for something live has to stand ``near`` the verb, a word about a page counts anywhere in the ``whole`` clause."""
    near = _outside(near)
    return bool(LIVE.search(near)) or bool(_MAYBE.search(near)) and not OF_A_PAGE.search(whole or near)


def _last(rx: re.Pattern, text: str) -> int:
    return max((m.end() for m in rx.finditer(text)), default=0)


def kept(what: str, near: str, whole: str) -> bool:
    """"The old rows" hold data. "The delete button from prod" is a part of a page, "the readme from the repo" and "the banner from production" are files and texts, and
    only "from the server" or "in the db" says that a thing nobody can name is data."""
    place, what = _outside(near.replace(what, " ", 1)), _outside(what)  # "remove supabase from the config": the thing is no place
    named = _last(_A_THING, what)
    if _last(OF_A_PAGE, what) >= max(1, named, _last(_MAYBE, what)):
        return False
    if named:
        return True
    of_a_page = bool(OF_A_PAGE.search(whole))
    if _HOLDS.search(what):
        return bool(_NOT_ONLY_CODE.search(place)) or not of_a_page
    return not of_a_page and bool(_NOT_ONLY_CODE.search(near) if _MAYBE.search(what) else _IN_A_STORE.search(place))


def running(what: str, near: str, before: str) -> bool:
    """``what`` is empty for "restart it": then the words near it say it ("the api is stuck restart it"), or what Claude had written ``before``."""
    if _RUNS_ELSEWHERE.search(what) or _last(OF_A_PAGE, what) > _last(_RUNS, what):
        return False
    return bool(_RUNS.search(_outside(what)) or not what and not _RUNS_ELSEWHERE.search(near) and (_RUNS.search(_outside(near)) or _RUNS.search(_outside(before)) and not OF_A_PAGE.search(near)))


def named_there(what: str, near: str) -> bool:
    """"Restart sms-relay on the server": the name of a program that is in no list, and the machine it runs on."""
    return bool(_A_PROGRAM.fullmatch(what) and not _RUNS_ELSEWHERE.search(what) and (_IN_A_STORE.search(near) or _IN_PROD.search(near)) and not OF_A_PAGE.search(near))


def works(clause: str, kind: str, about: str) -> Iterator[re.Match]:
    """``about`` holds the clause and what may name its object."""
    if kind not in WORK_KINDS or _LOOKS.search(clause) or _HELPS_OR_SHOWN.search(clause) and not _NEVER_SHOWN.search(clause):
        return
    about = _outside(about)
    if kind == "rows":  # "these 5 users have the wrong role in production, correct it"
        if LIVE.search(about) and DATA.search(about) or (_IN_A_DATABASE.search(about) or _IN_LIVE_DATA.search(about)) and not OF_A_PAGE.search(about):
            yield from WORK.finditer(clause)
        return
    if _A_DATABASE.search(about) and not LIVE.search(_A_DATABASE.sub(" ", about)) or _IN_LIVE_DATA.search(clause) and not _STORE.search(about):
        return  # "fix it in the live db", "update the 5 users in production" are words for rows, not for a deploy
    if LIVE.search(about) and (_NOT_ONLY_CODE.search(about) or _AT_THE_HOST.search(about)):
        yield from WORK.finditer(clause)


def operation(clause: str) -> re.Match | None:
    if _LOOKS.search(clause):
        return None
    moved = _FROM_OLD_TO_NEW.search(clause) if _WHOLE.search(clause) and not OF_A_PAGE.search(clause) and not _FILES.search(clause) else None
    return moved or _OPERATION.search(clause)


def about(text: str, kind: str) -> bool:
    return kind in WORK_KINDS and bool(LIVE.search(text.lower())) and (kind != "rows" or bool(DATA.search(text.lower())))


__all__ = ["WORK_KINDS", "ANOTHER_PC", "LIVE", "OF_A_PAGE", "DATA", "live", "kept", "named_there", "running", "works", "operation", "about"]
