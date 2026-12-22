"""critical_words.py: does the owner ask for work that is hard to undo? find(text) -> kinds, in the order of KINDS.

  production  a change on a live system            deletion  data, accounts, files or services removed for good
  migration   data or a database moved or reshaped payment   money rules           access  login, passwords, roles, permissions

A kind counts when one clause of his own words holds an action and its object ("deploy it to production"). A mention
("the production site is slow"), a question, a negation ("dont deploy to prod"), a feature he describes ("users can
delete a draft") and a look ("make the login page blue") do not count.

The patterns stay strings: `re` compiles one on its first use and keeps it, and most prompts need none of them.
"""
from __future__ import annotations

import re

from lib.prompt_text import clauses, own_words, plain

KINDS = ("production", "migration", "deletion", "payment", "access")

_DO = "do(?! not| i| you| we)"
_CHANGE = ("deploy|push|release|ship|publish|promote|run|start|stop|restart|pause|resume|enable|disable|activate|switch|change|update|upgrade|fix"
           "|apply|merge|move|shift|copy|sync|seed|add|insert|set|setup|configure|create|raise|increase|reduce|scale|delete|remove|drop|clear|roll"
           "|rollback|revert|turn|put|implement|install|replace|migrate|restore|point|send|broadcast|make sure to do|" + _DO)
_BUILD = ("fix|add|change|implement|integrate|calculate|deduct|correct|update|replace|set|create|build|make(?! sure| sense)|handle|enable|disable"
          "|connect|switch|remove|convert|rewrite")
_GRANT = _BUILD + "|allow|block|restrict|grant|give(?! me| you)|revoke|reset|rotate|assign|seed|generate"
_PROD = "(?:prod|production|live (?:server|site|website|db|database|app|system|portal|environment|env|url)|main server)"
_ROWS = ("(?:data|dbs?|databases?|collections?|records?|entries|entry|users?|accounts?|backups?|volumes?|buckets?|servers?|containers?|branch(?:es)?"
         "|history|employees?|sessions?|logs|versions?|zones?|services?)")
_MORE = "(?:tables?|rows?|repos?|repository|orders?|customers?|clients?|projects?|indexes|keys?|resources?|deployments?|apps?|applications?)"
_FILES = "(?:files?|folders?|director(?:y|ies)|videos?|images?|photos?|clips?|documents?|pdfs?)"
_STORES = "(?:db|database|mongo(?:db)?|postgres(?:ql)?|supabase|clickhouse|sql|coolify|vps|contabo|aws|ec2|server)"
_LOGIN = ("(?:log ?in|sign ?in|sign ?up|auth(?:entication|orization)?|passwords?|otp|2fa|mfa|roles?|permissions?|rbac|session tokens?|api keys?"
          "|(?<!users )(?<!can )access(?! (?:it|this|them)\\b)|admin (?:user|account)s?)")
_MONEY = "(?:payments?|billing|invoic(?:e|es|ing)|payouts?|withdrawals?|wallets?|refunds?|salar(?:y|ies)|payroll|subscriptions?|razorpay|stripe)"
_LOOK = ("(?!(?: \\w+){0,2} (?:pages?|screens?|buttons?|cards?|icons?|images?|modals?|dialogs?|sections?|tabs?|ui|ux|design|texts?|labels?|layout"
         "|colou?rs?|menu|popup|title|heading|fonts?|logo|banner|tables?|columns?|badge|screenshots?|names?|forms?|options?|filters?|selection"
         "|fields?|drawer|toggle|docs|documentation)\\b)")

# Parts of the words that a rule cannot do without. They decide in one step whether a prompt needs the rules at all.
_IN_MIGRATION, _IN_REMOVAL = ("migrat", "backfill"), ("delet", "drop", "wipe", "purge", "truncate", "erase", "destroy", "clear")
_IN_STORE = ("db", "database", "mongo", "postgres", "supabase", "clickhouse", "sql", "coolify", "vps", "contabo", "aws", "ec2", "server")
_IN_MONEY = ("pay", "billing", "invoic", "withdrawal", "wallet", "refund", "salar", "subscription", "stripe")
_IN_LOGIN = ("log", "sign", "auth", "password", "otp", "2fa", "mfa", "role", "permission", "rbac", "token", "api key", "access", "admin")

# kind, parts of which one must occur, the action, how many words may stand between, the object
_RULES = tuple((kind, parts, rf"\b(?P<a>{action})\b" + (rf"(?=(?: \S+){{0,{gap}}}? {obj}\b)" if obj else ""))  # a lookahead: matches may overlap
               for kind, parts, action, gap, obj in (
    ("production", ("prod", "live", "server"), _CHANGE, 14, rf"(?<!from )(?<!from the )(?<!from our )(?<!from my ){_PROD}"),
    ("production", ("live", "cut", "release"), r"go live|cut ?over|release (?:it|this|now|all|both|(?:(?:an?|the|new|next|latest) ){0,3}(?:apk|app|version"
                                               r"|update))(?!.*\b(?:dev|staging|test|local)\b)", 0, ""),
    ("migration", _IN_MIGRATION, "migrate(?! guide)|backfill(?! logic)", 0, ""),
    ("migration", _IN_MIGRATION, f"run|apply|{_DO}|execute|start|perform|finish|write|create|push|enable|complete", 5, "(?:migrations?|backfills?)"),
    ("migration", _IN_STORE, "move|shift|transfer|convert|switch", 8, rf"{_STORES}(?: \S+){{0,8}}? (?:to|into)"),
    ("deletion", _IN_REMOVAL, "delete|drop|wipe|purge|truncate|erase|destroy|(?<!it is )(?<!everything is )(?<!this is )(?<!that is )(?<!are )(?<!am )(?<!be )clear",
     5, rf"(?:{_ROWS}|{_MORE})\b{_LOOK}"),
    ("deletion", _IN_REMOVAL, "delete|wipe|purge|erase|destroy", 4, rf"(?:it|them|those|these|all|everything|{_FILES})\b{_LOOK}"),
    ("deletion", ("remove", "clean"), "remove|clean ?up", 5, rf"{_ROWS}\b{_LOOK}"),
    ("deletion", ("remove",), "remove", 6, rf"from (?:the |my )?{_STORES}"),
    ("deletion", ("clear all", "cleanup all", "clean up all", "remove all"), "(?:clear|clean ?up|remove) all", 3, _FILES),
    ("payment", _IN_MONEY, _BUILD, 7, rf"{_MONEY}\b{_LOOK}"),
    ("access", _IN_LOGIN, _GRANT, 6, rf"{_LOGIN}(?!\w){_LOOK}"),
    ("access", ("password", "role"), "add|create", 14, rf"(?:passwords?|roles?)\b{_LOOK}"),
))
_PARTS = tuple(dict.fromkeys(part for _, parts, _ in _RULES for part in parts))
_FRONT = rf"\b(?:on|in|for) (?:the |our |my )?{_PROD} (?:\S+ ){{0,6}}?(?P<a>{_CHANGE})\b"  # "on prod just restart the worker"
# a fault told in one sentence and ordered away in the next: "it takes the old login, please fix it"
_FIX_IT = r"\bfix (?:it|this|that|them|these)\b"
_FAULT = {"payment": rf"\b{_MONEY}\b", "access": r"\b(?:log ?in|sign ?in|password|otp|permission|access)\b"}
_LOOKS_BAD = r"\b(?:looks?|ui|design|css|icons?|colou?rs?|fonts?|layout|pages?|sizes?|spacing)\b"
_NOT_A_VERB = (r"\b(?:the|an?|this|that|last|latest|every|each|my|your|our|no|any|of|auto|which|second"
               r"|another|same|existing|old|current|new) $")
_NEGATED = (r"\b(?:\w+n't|do not|not|never|without|no need (?:to|for)|avoid|stop|instead of|rather than) (?:\S+ ){0,3}$"
            r"|\b(?:before|until|after|when(?:ever)?|once) (?:(?:i|you|we|they|it) )?$")
_FEATURE = (r"\b(?:it|they|he|she|who|that|which|users?|customers?|clients?|admins?|servers?|people|persons?|anyone|someone|app|system|i|if|when"
            r"|while|we) (?:(?:can|could|should|will|would|must|may|might|also|tries to|try to|wants? to|has to|have to|to|be able to|only"
            r"|directly|just) ){0,3}$")
_ORDER = (r"\b(?:i want(?: you)? to|you (?:can|should|will|must|have to|need to)|we (?:have to|need to|can|should|will)|let's|lets|let us)"
          r" (?:\S+ )?$")


def _asked_for(clause: str, start: int) -> bool:
    left = clause[max(0, start - 80):start]
    if re.search(_NOT_A_VERB, left) or re.search(_NEGATED, left):
        return False
    return bool(re.search(_ORDER, left)) or not re.search(_FEATURE, left)


def find(text: str) -> list[str]:
    return find_in(plain(own_words(text)))


def find_in(text: str) -> list[str]:
    """The same for text that is already plain(own_words(...))."""
    if not any(part in text for part in _PARTS):
        return []
    hits = set()
    if (m := re.search(_FIX_IT, text)) and (near := text[max(0, m.start() - 300):m.start()]) and not re.search(_LOOKS_BAD, near):
        hits |= {kind for kind, rx in _FAULT.items() if re.search(rx, near)}
    for clause, question in clauses(text):
        if question:
            continue
        clause = re.sub(r"[()\s]+", " ", clause).strip()
        for kind, parts, rx in _RULES:
            if kind not in hits and any(part in clause for part in parts) and any(_asked_for(clause, m.start("a")) for m in re.finditer(rx, clause)):
                hits.add(kind)
        m = re.search(_FRONT, clause) if "production" not in hits and "prod" in clause else None
        if m and not re.search(_NEGATED, clause[max(0, m.start("a") - 80):m.start("a")]):
            hits.add("production")
    return [k for k in KINDS if k in hits]
