"""effort_words.py: what one prompt says about how hard the model should think.

read(s, held) -> "max", "xhigh", "high", "medium", "low", "usual" (the normal levels again) or None. `s` is
lib/model_words.clean(prompt). The newest level counts: "from high to max", "max effort is too slow, go to medium". Switching a
level off means the usual ones. Different levels for different parts of the work are left to the lead.
named(s) -> a level that he names and read() did not take for a setting, or None: the lead is told.

`held`: the level he set before, "usual" when there is none. With one a few words are enough ("too slow, go to medium", "remove
that max thing"). Without one, a level below the highest counts only as a short, plain order ("use high effort for this"): the
products he builds call models with an effort too, and "turn the effort to medium" is then about them.

Questions, reports, his products and efforts of another kind do not count: "the maximum effort of each ticket", "with max effort
we can finish it by friday", "it needs max effort from the drivers". A wrong `max` costs him his weekly limit.
"""
from __future__ import annotations

import re
from itertools import islice

from lib import model_told as told
from lib.model_words import G, around, part_of

_NAMES = {"max": "max maximum maximal full highest", "xhigh": "xhigh", "high": "high higher", "medium": "medium mid moderate",
          "low": "low lowest", "usual": "normal usual default regular standard automatic"}
_LEVEL = {word: level for level, words in _NAMES.items() for word in words.split()}
_L = "(?:" + "|".join(_LEVEL) + ")"
_END = r"(?= (?:now|again|please|only|for|from|until|till|and|but|it|bro|always|mode|here|today) | [.,?] | $)"
_OLD = r" (?:instead of|rather than|in place of) (?:the )?"
_REPLACED = tuple((re.compile(rx), new) for rx, new in (  # the old level goes, the new one stays
    (r" max out (?:(?:the|your|all) )*effort(?= )", " max effort"),
    (rf"{_OLD}{_L} effort(?: ,)?(?: (?:use|take|run|go|to|with|on|do|it))* (?={_L}{_END})", " effort to "),
    (rf"{_OLD}{_L}(?: effort)?(?= )", ""),
    (rf" from (?:the )?{_L}(?: effort)?(?= (?:\w+ ){{0,2}}?(?:to|into) (?:the )?{_L} )", ""),
    (rf" {_L} effort (?:back |down |up |again )*(?:to|into|with|by) (?:the )?(?={_L}(?: effort|{_END}))", " effort to ")))
_MENTION = re.compile(
    rf" (?P<plain>{_L})(?: possible)?(?: thinking| reasoning)? effort(?= )"
    rf"| effort(?: levels?)?(?: (?:back|down|up|again|now))*(?: (?:should|must|has to) be)?(?: (?:to|on|at|in|as|,))?(?: (?:the|back to))* (?P<set>{_L})(?: effort)?{_END}"
    rf"| (?:on|at|to|in|with) (?:the )?(?P<bare>max|maximum|xhigh|high|medium|low)(?: levels?| mode)?(?! effort){_END}"
    r"| use (?P<use>max|maximum|xhigh|high|medium|low)(?= for (?:(?:all|every|the|my) )*agents )")

_DONT = (rf" (?:dont|do not|never|stop|avoid|without|not|{told.NO}|no more|\w+n't)(?: (?:use|using|go|run|running|work|working|think|want|need|set|put|let|you|ever|it"
         r"|them|the|any|on|at|in|with|to|of|for|all|agents|everything|this|that)){0,8}")
_NO = re.compile(rf"{_DONT}(?: {G}(?: agents| models?)? (?:with|at|on|in|using)(?: the)?)? $")
_LESS = re.compile(r" (?:(?:turn|switch|shut) (?:off|down)|disable|remove|cancel|reset|end|drop|undo|revert|clear|kill|leave|quit|exit|reduce|lower|no longer"
                   r"|enough(?: of| with)?|get rid of)(?: (?:the|this|that|my|using|running|with|on|at|in)){0,3} $")
_LESS_AFTER = re.compile(r"^ (?:mode )?(?:off|over|is (?:off|over|enough|not (?:needed|required))|not (?:needed|required)|isn't (?:needed|required)|no longer|anymore"
                         r"|(?:only )?(?:when|if|unless|after) i (?:say|ask|tell|want)) ")
_DOWN = re.compile(r" (?:lower|reduce|decrease|less|cut|drop)(?: \w+){0,2} effort (?!to )| effort(?: \w+){0,2} (?:down|lower|less) (?!to )| think less "
                   r"| dont think (?:(?:so|too|that|very) )?(?:much|hard|long|deep\w*) ")
# the effort of people
_WHO = (r"(?:we|they|he|she|people|every(?:one|body)|guys|team|staff|crew|workers|clients?|customers?|users?|employees?|drivers?|guards?|vendors?|friends?"
        r"|(?:the|our|my|their|his|her) (?!agents )\w+)")
_PEOPLE_BEFORE = re.compile(rf" {_WHO} (?:\w+ ){{0,4}}?(?:put|putting|give|gives|giving|gave|spend|spent|(?:has to|have to|must|should|will|would|can) (?:\w+ )?(?:make|show))(?: \w+){{0,3}} $"
                            r"| (?:waste|wasting|spend|spending|invest)(?: \w+){0,3} $")
_PEOPLE_AFTER = re.compile(rf"^ (?:(?:{_WHO}|i) (?:can|could|will|would|should|may|might|must|had|did|managed|finished|were|was|made|gave|took) "
                           r"|(?:(?:is|was|are|will be) )?(?:\w+ )?(?:from|by|of) (?!(?:(?:the|all|my|your|every) )*(?:(?:agents|now|here|today|this|next|default|you)\b|@)))")
# With a level in force a few words are enough. A clause counts when it holds nothing but these: "remove max", not "remove the max limit".
_ENDS = frozenset("off remove stop end cancel disable drop undo kill clear leave quit exit over enough no more without".split())
_BESIDE = frozenset("ok okay bro now please so and but the that this my your of it its thing mode level stuff setting we i you can lets is turn switch anymore any back then again just".split())
_FINE = frozenset("enough fine ok okay good use using go now run take back speed thinking will do".split())
_FEW = _BESIDE - {"it", "its", "this", "that", "thing", "stuff", "turn", "switch", "any"} | _FINE | {"to", "with", "on", "at", "in", "effort", "agents", "for", "everything", "all"}
_NOT_THAT_ONE = re.compile(rf"(?<=\w) (?:no need (?:of|for)|no more|not|no|instead of|rather than)(?: the)? {_L}(?= |$)")  # "high is fine, no need of max"
# an effort of another kind: hours in a plan, a column in his app, or what he put in himself
_OTHER_KIND = re.compile(r" (?:shows?|displays?|sum|adds?|calculate|compare|sort|filter|print|list|enter|type|select|track|log|estimate|column|field|slider|label|chart|graph)(?: \w+){0,6} $"
                         r"| (?:had|took|takes|spent|was|were|did|already|used|ran|(?:have|has)(?! to\b))(?: \w+){0,6} $")
_OTHER_KIND_AFTER = re.compile(r"^ (?:of (?:each|every|the|an?|all|one)|per|columns?|fields?|labels?|badges?|values?|buttons?|options?|sliders?|rows?|points?|estimates?|tickets?"
                               r"|in the (?:\w+ )?(?:table|report|list|chart|board|page|settings|config\w*|dropdown|menu)) ")
_THIS = re.compile(r"(?:^| )(?:for|on|in) (?:this|these|the (?:whole|entire|complete|full)) ")  # "for this review", "for the whole audit": the running task
_THE_ONE = re.compile(r"^ (?:the|a|an|its|his|her|their) $")  # "the maximum effort a driver has to make"
_THAT_ONE_MAKES = re.compile(r"^ (?:that |which )?(?:(?:the|a|an|my|our|each|every|any) (?!agents )\w+|he|she|they|people|users?|customers?) (?:has|have|had|needs?|makes?|must|can|could|should|will|would|puts?|takes?) ")
_THEIRS = re.compile(r"^(?: (?:and|but|so|because|when|if|the|a|my|our))* (?:(?:he|she|they|users?|customers?|clients?|app|page|system|team|driver|employees?) |(?:it|this|that) (?:is|was|runs?|feels?|seems?|gets?) "
                     r"|(?!agents |it |this |that )\w+ (?:uses|runs|answers|works|calls|sends|takes|gets|does|thinks) )")
_THEM = r"(?:it|them|that|this|all|everything|every|one|agents|the|of|back|down|again|effort|over|now|running|things|please|and|ok|too|slow|just|then)"
_VERB = r"(?:go|goto|switch|change|set|make|put|use|run|rerun|start|restart|redo|keep|bring|turn|move|stay|do|launch|continue|let|lets|be|think|work)"
_PUT = re.compile(rf"(?:^| {_VERB})(?: {_THEM})* $")
_CROWD = re.compile(r" (?:agents|everything|all|them|every one|think) ")
_FOR_ALL = re.compile(r"^ (?:for|on|in|across) (?:(?:all|the|every|each|my|your|of) )*(?:agents|everything) ")
_ORDER = re.compile(rf"(?:^| {_VERB})(?: (?:{_THEM}|with|on|at|in))* $")
_PLAIN_ORDER = re.compile(rf"(?:^| (?:{_VERB}|using|finish|with|on|at))(?: (?:{_THEM}|with|on|at|in))* $")


# a level beside a model: "use @x with max effort for this project", "@x for this project and xhigh effort"
_AT = rf"(?:with|at|on|in|using) (?:the )?{_L}(?: possible)?(?: thinking| reasoning)? effort(?= )"
_NOT_AT = re.compile(rf"({_DONT}) {G}(?: agents| models?)? {_AT}")  # "dont use @x with max effort" is not against @x
_ASIDE = re.compile(rf"(?: ,)? {_AT}|(?: ,)?(?: and)? (?:the )?{_L}(?: thinking| reasoning)? effort(?= (?:[.,?]|$|(?:for|in|on) {told.PROJ}))")
_MODEL = re.compile(rf" ({G})(?: (?:agents|only|strictly|always|mode|models?|now|(?:for|in) (?:{told.PROJ}|everything|all(?: agents)?|this(?: task)?)))*"
                    r"(?: (?:,|with|and|at|on|in|using))+(?: the)? $")


def aside(s: str) -> str:
    """The sentence for the rules about models, without an effort that stands beside one."""
    return _ASIDE.sub("", _NOT_AT.sub(r"\1 that", s)) if "@" in s else s


def _with_model(left: str, right: str, asked: bool) -> bool:
    """The level stands beside a model that he orders."""
    m = _MODEL.search(left)
    return bool(m and told.told(left[:m.start() + 1], left[m.end(1):] + right.lstrip(), asked))


def _for_a_part(left: str, right: str) -> bool:
    """"max effort for the reviews": the lead can put it on that agent, and the rest of the session does not cost more."""
    return part_of(left, right, False) not in ([], ["*"]) and not _THIS.search(f"{left}.{right}")


def _less(left: str, right: str, level: str, set_to: bool) -> bool:
    """He does not want this level, or no more of it. "Dont stop max effort" wants it."""
    if told.KEEP.search(left):
        return False
    order = _PLAIN_ORDER.search(left.removesuffix("to "))  # "dont go down to @"
    return bool(_NO.search(left) or told.not_all(left, right) or order and told.NEGATED.search(left[:order.start()]) or not set_to and _LESS.search(left)
                or _LESS_AFTER.match(right) and (level == "max" or not right.startswith(" is enough ")))


def _few_words(s: str, held: str) -> str | None:
    """What a short clause says about the level that he set before."""
    for clause in told.REASON.split(s):
        has = set((_NOT_THAT_ONE.sub(" ", clause) or clause).split())
        levels = {_LEVEL[w] for w in has if w in _LEVEL}
        rest = {w for w in has if w not in _LEVEL}
        if levels == {held}:
            refuses = has & {"not", "dont", "never"}
            unneeded = refuses and rest & {"need", "needed", "want", "required", "necessary"}
            if (unneeded or rest & _ENDS and not refuses) and rest <= _BESIDE | _ENDS | {"not", "dont", "need", "needed", "want", "required", "necessary"}:
                return "usual"
        elif len(levels) == 1 and rest & _FINE and rest <= _FEW and not ("usual" in levels and "back" in has):  # that is lib/model_off.usual_again
            return levels.pop()
    return None


def named(s: str) -> str | None:
    for m in islice(_MENTION.finditer(s), 21):
        left, right, asked = around(s, m.start() + 1, m.end())
        if (m["plain"] or m["set"]) and not (asked or _OTHER_KIND.search(left) or _OTHER_KIND_AFTER.match(right) or _PEOPLE_BEFORE.search(left)
                                             or _PEOPLE_AFTER.match(right) or not told.unclear(left, right, False)):
            return _LEVEL[m["plain"] or m["set"]]
    return None


def read(s: str, held: str = "usual") -> str | None:
    if told.API_BATCH.search(s) and " agents " not in s:
        return None
    for rx, new in _REPLACED:
        s = rx.sub(new, s)
    holding = held != "usual"
    found: list[tuple[str, bool]] = []  # (level, for one part of the work)
    mentions = list(islice(_MENTION.finditer(s), 21))
    if len(mentions) > 20:
        return None  # a table or a log, not something he typed
    for m in mentions:
        level = _LEVEL[m["plain"] or m["set"] or m["bare"] or m["use"]]
        left, right, asked = around(s, m.start() + 1, m.end())
        few = len(left.split()) + len(right.split()) <= 10  # a short sentence, whatever stands around it
        clause = (" " + re.split(r" (?:,|so) ", left)[-1].lstrip()).removesuffix("to ")  # "go to @"
        less = _less(left, right, level, bool(m["set"]))
        if _OTHER_KIND.search(left) or _OTHER_KIND_AFTER.match(right) or asked and not told.POLITE.search(left) or not less and not told.unclear(left, right, False):
            continue
        if _PEOPLE_BEFORE.search(left) or _PEOPLE_AFTER.match(right):
            continue
        if _THE_ONE.match(clause) and _THAT_ONE_MAKES.match(right) or less and level in ("usual", "low", "medium") and level != held:
            continue  # "dont go down to medium" keeps what he set
        if m["bare"] and not (_PUT.search(clause) and (" effort " in s or holding and few or " agents " in clause or level == "max" and _CROWD.search(clause))):
            continue
        if _for_a_part(left, right):
            return None
        if less:
            found.append(("usual", False))
        elif not (told.others(clause) or _THEIRS.match(clause)) and (
                level in ("max", "usual") or holding and (few or _ORDER.search(clause)) or few and (_CROWD.search(clause) or _PLAIN_ORDER.search(clause) and not m["set"])
                or _FOR_ALL.match(right) or _with_model(left, right, asked)):
            found.append((level, told.tied("", right)))
    if len({level for level, _ in found}) > 1 and any(part for _, part in found):
        return None
    if found or not holding:
        return found[-1][0] if found else None
    down = _DOWN.search(s)
    return "usual" if down and not told.NEGATED.search(s[max(0, down.start() - 40):down.start()]) else _few_words(s, held)


__all__ = ["named", "read"]
