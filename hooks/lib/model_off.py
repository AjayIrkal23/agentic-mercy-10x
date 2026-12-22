"""model_off.py: the words that bring the usual way back, for lib/model_intent: models chosen automatically, the usual effort.

ended(s)          "turn off opus only", "forget the sonnet only rule": the match, or None
own_choice(s)     "use smart routing", "you decide opus or sonnet": the match, or None
usual_again(s)    "back to normal", "reset the models", "effort as before": Again(models, effort, sure)

`s` is lib/model_words.clean(prompt), where a model is `@opus`. `sure`: he names the models, or says nothing but "back to normal". Without that
it ends what he set in the session, but not the pin of a project: "everything back to default" may be about his product after all.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from lib import model_told as said
from lib.model_words import G, around

_END = (r"(?: (?:turn|switch|shut) (?:off|down)|stop|end|leave|exit|quit|drop|kill|lift|undo|remove|disable|clear|reset|delete|cancel|forget(?: about)?"
        r"|no more|get rid of|enough(?: of| with)?)")
_MODE = r"(?:only|mode|rules?|flags?|overrid\w+|pin|restrict\w+|forcing|lock|thing)"
_NOT_HIS_FILE = (rf"(?! (?:{_MODE}|(?:from|in|of|inside) (?:the |my |this |our )?(?:\w+ ){{0,2}}(?:files?|config\w*|code|settings|packages?|docs?|readme|hooks?|scripts?"
                 r"|page|menu|list)|when|if|works?) )")
_OFF = re.compile(
    rf"{_END}(?: (?!use |using |run )\w+){{0,3}} (?:{G}|models?)(?: {_MODE}\b)+{_NOT_HIS_FILE}"
    rf"|{G} only (?:etc )?(?:(?:flags?|mode)(?: \w+){{0,4}}|\w+)? ?(?:remove|turn off|disable|clear) "
    rf"|{G}(?: agents)? off(?= [.,?] | $| (?:now|please|bro) )| unpin (?:this |the |my )?project(?= )|{_END} (?:(?:the|this|my) )?(?:(?:model|project) )?pin (?:of|from|for|on|in) (?:this|the|my) project(?= )"
    rf"|{G}(?: (?:only|mode|flag|rule|thing))+ (?:is )?(?:now )?(?:off|over|finished|(?:not|no longer) (?:needed|required|necessary))(?= [.,?] | $| (?:now|please|bro|any ?more|for) )")

_PICK = r"(?:(?:decid|choos)(?:e|ing)|(?:pick|select)(?:ing)?)"
_ALONE = r"(?: (?:by (?:itself|yourself|your ?self)|itself|yourself|on (?:its|your) own|automatically))"
_NAMES = rf"(?: between)?(?: the)? {G}(?:(?: ,| or| and)+ {G})+"
_YOUR_CHOICE = re.compile(  # always about models or the routing, so that a default choice in his app is something else
    r" (?:(?:back to|use|using|go (?:to|with|on|for)|switch to|take|run (?:on|with)|turn on|enable|let it be)(?: (?:the|your|my))? (?:smart|normal|automatic|auto|default|usual)"
    r" (?:models?(?: (?:routing|selection|choice|mode))?|routing|(?:selection|choice) (?:of|for) (?:the )?models?)(?= (?:again|now|please|for|and|bro|ok|to) | [.,?] | $)"
    rf"|(?:you|hook|yourself)(?: \w+){{0,4}}? {_PICK}(?: (?:the|which|your|own))* models?"
    rf"|{_PICK}{_ALONE}?(?: (?:the|which|your|own))* models? (?:yourself|by yourself|by itself|on your own|on its own|automatically|again|smartly|as you)"
    rf"|{_PICK}{_ALONE}(?: (?:the|which|your|own))* models?|(?:you|let|leave)(?: \w+){{0,5}}? {_PICK}{_ALONE}?{_NAMES}{_ALONE}?|{_PICK}{_NAMES}{_ALONE}"
    r"|(?:pick|choose|select|use|take) (?:the |a )?(?:best|right|suitable|appropriate|correct|fitting) models? (?:for (?:each|every|the|that) (?:\w+ )?(?:agents|tasks?|jobs?|work|steps?|parts?)|as|by|depending|accordingly)"
    r"|models? (?:as per|according to) (?:the |my |your |our )?(?:\S+ )?(?:workflow|policy|rules?|setup|routing)|mix (?:the |my |your )?models?"
    r"|(?:any|whatever|whichever) models? (?:you|fits?|is|that)|let it be auto(?:matic)?"
    r"|(?:go|back to) auto(?:matic)?(?= (?:now|again|please|bro|ok|for|and) | [.,] | $))(?= )")  # not "auto mode": that is about permissions

# --- the usual way again, whatever the order of the words --------------------------------------------------------------------- #
_USUAL = frozenset("normal default defaults usual automatic automatically smart standard regular original".split())
_UNDO, _EARLIER = frozenset("reset revert restore".split()), frozenset("before earlier previous previously".split())
_AGAIN = _UNDO | _EARLIER | {"back", "again", "return"}
_MODELS = frozenset("model models agents".split())  # his products have models as well (detection, 3D), so "model" alone is no proof
_ROUTING = frozenset("routing selection choice choosing choose pick picking select selecting decide deciding".split())
_OF_MODELS = _MODELS | _ROUTING
_OF_EFFORT = frozenset("effort efforts thinking".split())
_LIMIT = frozenset("limit limits usage weekly credits tokens".split())
_SMALL = frozenset("""ok okay yes no bro now please and so but lets let us you can could go going get switch change turn set put make bring take keep use using do doing run
 running work working it its the a my your our this that them then also just mode thanks continue proceed to of for from on in with at by as like how way ways same here i
 want need was were be been they everything all things both only think will should today own project""".split())
_KNOWN = _USUAL | _AGAIN | _OF_MODELS | _OF_EFFORT | _SMALL
_THAT_THING = re.compile(r" (?:make|turn|change|put|bring|set|revert|reset|restore|take|get|switch|keep) (?:it|this|that|them|things) ")
_NO_ORDER = re.compile(r" (?:if|when|did|do|does|why|that|which|what) $")


class Again(NamedTuple):
    models: bool = False
    effort: bool = False
    sure: bool = False


def ended(s: str) -> re.Match | None:
    """The words that end a mode, but not "dont turn off opus only"."""
    return next((m for m in _OFF.finditer(s) if not said.NEGATED.search(s[max(0, m.start() - 40):m.start()])), None)


def own_choice(s: str) -> re.Match | None:
    """He leaves the choice of the model to the routing or to the lead."""
    for m in _YOUR_CHOICE.finditer(s):
        left, right, asked = around(s, m.start() + 1, m.end())
        if not asked and not _NO_ORDER.search(left) and not said.product(left, right) and not said.banned(left, right):
            return m
    return None


def _says(words: list[str]) -> Again | None:
    """What one clause brings back. It has to consist of the words above, so "everything is back to normal" (a report) says nothing."""
    has = set(words)
    if len(words) > 18 or any(w not in _KNOWN and w[0] != "@" for w in words):
        return None
    names, effort = has & _MODELS, bool(has & _OF_EFFORT)
    sure = any(w[0] == "@" for w in words) or "routing" in has or bool(names and has & _ROUTING)
    about = bool(names) or sure
    if not about and not effort and (_THAT_THING.search(f" {' '.join(words)} ") or "project" in has and not has & {"normal", "usual", "everything"}):
        return None  # "make it back to normal": something on his page; "go back to the default project"
    if has & _USUAL:
        back = has & _AGAIN or "everything" in has or (about or effort) and has & {"way", "mode"}
        sure = sure or "project" in has and bool(has & {"normal", "usual"})  # "back to normal in this project"
    else:  # "models as before", "reset the effort"; "run the agents again" and "reset the model" may be work
        back = has & _UNDO and (sure or effort) or (has & _EARLIER or "back" in has and has & {"how", "way", "own"}) and (sure or effort or "models" in has)
    return Again(about or not effort, effort or not about, sure or "agents" in has and bool(has & _USUAL)) if back else None


def usual_again(s: str) -> Again:
    """What this prompt brings back. Words that name neither models nor effort count only where the prompt has not turned to something else:
    "the header is too big. back to normal" is about the header."""
    clauses: list[tuple[list[str], bool]] = []
    for sentence in re.split(r"(?<= [.?])(?= )", s):
        asked = sentence.endswith(" ?") and not said.POLITE.search(sentence)
        clauses += [(c.split(), asked) for c in said.REASON.split(sentence) if c.split()]
    ours = [all(w in _KNOWN for w in c) or any(w[0] == "@" or w in _LIMIT | _OF_MODELS | _OF_EFFORT for w in c) for c, _ in clauses]
    for i, (words, asked) in enumerate(clauses):
        cut = next((k for k, w in enumerate(words) if k and w in ("and", "but", "with")), len(words))
        got = None if asked else _says(words) or _says(words[:cut])
        if got and (got.sure or not got.models):
            return got
        plain = got and "back to normal" in " ".join(words)
        if got and (all(ours) or plain and all(ours[:i])):
            return got._replace(sure=bool(plain) and sum(len(c) for c, _ in clauses) <= 8)
    return Again()


__all__ = ["Again", "ended", "own_choice", "usual_again"]
