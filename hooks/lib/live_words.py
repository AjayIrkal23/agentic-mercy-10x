"""live_words.py: what a sentence of his is about: something that runs or keeps data, or only a part of a page. For `order_words.py`, which knows the verbs.

    live(clause)                    it names something that runs or keeps data
    work(clause, kind, about)       the verb of any work on that: "change the env on the server"
    operation(clause)               a whole system is moved: releases, settings, rows and stopping the old one in one order. A deletion stays a word of its own
    about(text, kind)               the same without a list of verbs, for a text that Claude had offered and that he sends back with "do this"
"""
from __future__ import annotations

import re

WORK_KINDS = ("release", "change", "rows")  # any work on a server opens these

# What runs or keeps data, whatever else a sentence says; then words that also name parts of a page or of the code.
LIVE = re.compile(
    r"\b(?:db|databases?|collections?|volumes?|servers?|prod|production|staging|containers?|backups?|deployments?|envs?|env(?:ironment)? var\w*|dns|buckets?|coolify|cloudflare|cdn|contabo|vps|ec2|aws"
    r"|cron\w*|proxy|traefik|nginx|firewall|ufw|ssl|docker|pm2|mongo\w*|postgres\w*|redis|github|repos?|repositor(?:y|ies)|branch(?:es)?|v?cpus?|cores|swap)\b")
_MAYBE = re.compile(
    r"\b(?:data|tables?|hosts?|rows?|records?|entry|entries|files?|folders?|logs?|apps?|application|services?|environments?|domains?|storage|infra(?:structure)?|sites?|website|variables?"
    r"|secrets?|settings?|ports?|process(?:es)?|workers?|jobs?|bots?|instances?|machines?|users?|accounts?|images?|tenants?|compan(?:y|ies)|platforms?|portals?|systems?)\b")
OF_A_PAGE = re.compile(
    r"\b(?:buttons?|pages?|screens?|modals?|dialogs?|pop ?ups?|tabs?|sections?|columns?|headers?|footers?|navbars?|nav|sidebars?|cards?|icons?|labels?|ui|ux|designs?|components?|css|colou?rs?"
    r"|styles?|fields?|forms?|filters?|menus?|toasts?|badges?|tooltips?|animations?|spac(?:es?|ing)|padding|margins?|borders?|shadows?|code|imports?|functions?|comments?|skills?|hooks?|agents?"
    r"|drop ?downs?|scroll\w*|fonts?|layouts?|widgets?|charts?|graphs?|features?|options?|steps?|titles?|placeholders?|checkbox\w*|toggles?|sliders?|links?|notifications?|limits?|typescript|chats?)\b")
DATA = re.compile(r"\b(?:data|db|databases?|collections?|tables?|rows?|records?|entry|entries|mongo\w*|postgres\w*|redis|seed|backfill|migrat\w*|duplicates?|insert|import)\b")

WORK = re.compile(
    r"\b(?:forward|redirect|route|split|pin|limit|pause|resume|reserve|allocate|set|set ?up|send|make|add|giv(?:e|ing)|assign|updat\w*|upgrad\w*|chang\w*|fix\w*|correct(?!ly)|adjust\w*|mov\w*|migrat\w*"
    r"|creat\w*|configur\w*|rotat\w*|enabl\w*|connect\w*|renam\w*|host|put|upload|copy|install\w*|apply|point|map|renew|restore|import|insert|seed|backfill|switch|increase|reduce|tune|finish|complete"
    r"|(?:open|close|allow|block|expose|whitelist) (?:\w+ ){0,3}(?:ports?|ips?|firewall|access)|do (?:it|this|that|the same|same))\b"
    r"|^\W*(?=.*\b(?:as well|also|too)\b)(?:(?:and|also|then|please|the|same|yes|ok|now)\s+)*(?:in|on|for|at|prod|production)\b")  # "and on the server as well"
_LOOKS = re.compile(r"\b(?:colou?rs?|css|fonts?|icons?|layouts?|designs?|cards?|buttons?|padding|margins?|spacing|borders?|shadows?|animations?|ui|ux|responsive)\b")  # "the color of the server card"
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
    r"|\b(?:do|make|run|start|finish|complete|continue|perform)\w* (?:[\w']+ ){0,6}?(?:migration|cut ?over|switch ?over)\b(?! (?:scripts?|files?|code|plan|docs?|tests?|pages?)\b)"
    r"|\bcut ?over to\b|\bset(?:ting)? ?up (?:[\w']+ ){0,4}(?:(?:new|other|second) (?:\w+ )?servers?|vps|coolify)\b|(?<!no )(?<!zero )(?<!any )(?<!less )(?<!without )(?<!avoid )(?<!minimal )\bdowntime\b")
# "move all the things from the old to the new": of a whole system, not "move the functions from the old file to the new one"
_FROM_OLD_TO_NEW = re.compile(rf"{_MOVES}(?:from|to|into) (?:the |my |our )?(?:old|new)(?: ones?)?(?= to\b|\W*$)")
_WHOLE = re.compile(r"\b(?:everything|all|whole|complete|entire|production|prod|data|db|databases?|apps?|sites?|services?)\b")
_FILES = re.compile(r"\b(?:files?|folders?|functions?|logic|tables?|lists?|styles?|texts?|names?)\b")


def _outside(clause: str) -> str:
    """The clause without a "server" that is a part of the code."""
    return _SERVER.sub(" ", clause) if _OF_THE_CODE.search(clause) and not _NEVER_SHOWN.search(clause) else clause


def live(clause: str) -> bool:
    clause = _outside(clause)
    return bool(LIVE.search(clause)) or bool(_MAYBE.search(clause)) and not OF_A_PAGE.search(clause)


def work(clause: str, kind: str, about: str) -> re.Match | None:
    """``about`` holds the clause and what may name its object."""
    if _LOOKS.search(clause) or _HELPS_OR_SHOWN.search(clause) and not _NEVER_SHOWN.search(clause):
        return None
    about = _outside(about)
    return kind in WORK_KINDS and LIVE.search(about) and (kind != "rows" or DATA.search(about)) and WORK.search(clause) or None


def operation(clause: str) -> re.Match | None:
    if _LOOKS.search(clause):
        return None
    moved = _FROM_OLD_TO_NEW.search(clause) if _WHOLE.search(clause) and not OF_A_PAGE.search(clause) and not _FILES.search(clause) else None
    return moved or _OPERATION.search(clause)


def about(text: str, kind: str) -> bool:
    return kind in WORK_KINDS and bool(LIVE.search(text.lower())) and (kind != "rows" or bool(DATA.search(text.lower())))


__all__ = ["WORK_KINDS", "LIVE", "OF_A_PAGE", "DATA", "WORK", "live", "work", "operation", "about"]
