"""model_words.py: the words of lib/model_intent: model names as he types them, and parts of the work.

clean(text)                      his typed words as tokens; a model is `@opus`, clause and sentence ends are ` , ` ` . ` ` ? `
around(s, a, b)                  the rest of the sentence on both sides of s[a:b]
part_of(left, right, several)    which part of the work a model is named for, from the words on both sides of it
"""
from __future__ import annotations

import re

from lib import prompt_text

MODELS = ("haiku", "sonnet", "opus", "fable")
G = r"@(?:opus|sonnet|haiku|fable)"

# --- his spelling ------------------------------------------------------------------------------------------------- #
_NOT_MODELS = {"opts", "opes", "opens", "onus", "ops", "oops", "bonus", "fables", "fabled"}
_SPELL = {w: k for k, ws in {
    "only": "onky onyl olny onlt onlyy onlly ony", "use": "ues usee uuse utilize utilise yse uze",
    "using": "suing usign usin uisng usng", "strictly": "striclty strictily stricly strictlly",
    "parallel": "parllel parlllel parellel paralell parrallel parallell parrlel", "agents": "agent subagents subagent agnets agnet",
    "dont": "don't donot dnt", "effort": "efforts efort eforts effor effrot",
    "rest": "remaining others", "project": "repo repository codebase", "workers": "worker helper helpers",
}.items() for w in ws.split()}
# One slip of the finger in these is corrected. The second list holds the real words that are as near.
_KEYS = ("switch", "change", "normal", "default", "automatic", "selection", "maximum", "medium", "remove", "disable")
_NOT_KEYS = frozenset("""stitch swatch charge changed changes changer chance removed remover removes remote disabled disables defaults defaulted normally
 normals selections mediums maximums automatics""".split())


def _near(a: str, b: str) -> bool:
    """True when one edit (insert, delete, replace, swap of neighbours) turns `a` into `b`."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
    ra, rb = a[i:], b[i:]
    return ra[1:] == rb[1:] or ra[1:] == rb or ra == rb[1:] or (ra[:2] == rb[:2][::-1] and ra[2:] == rb[2:])


def _word(w: str) -> str:
    w = re.sub(r"([a-z])\1{2,}", r"\1", w)  # "onlyyy"
    if w in _SPELL:
        return _SPELL[w]
    if len(w) >= 4 and w not in _NOT_MODELS and w[0] in "oshf":
        for m in MODELS:
            if w[0] == m[0] and (_near(w, m) or _near(w.rstrip("s"), m)):
                return "@" + m
    if len(w) >= 5 and w not in _NOT_KEYS:
        return next((k for k in _KEYS if w[0] == k[0] and _near(w, k)), w)
    return w


# --- what a word stands for in its sentence ----------------------------------------------------------------------- #
_UNIT = (r"(?:(?:day|hour|hr|minute|min|week|month|morning|afternoon|evening|night|weekend)s?|(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow"
         r"|sprint|milestone|phase|(?:while|bit|moment|time being|some ?time)\b)")
_HOW_LONG = r"(?:the|this|a|an|one|two|three|few|some|next|whole|entire|all|rest|of|coming|couple|full|half|my|today|tomorrow|\d+)"
_TIME = re.compile(rf" (?:(?:for|until|till|upto|up to|during|on|over|within)(?: {_HOW_LONG})*|this|(?:the )?(?:whole|entire)|all)(?: {_UNIT})+"
                   r"(?= (?:[.,?@]|$|(?:and|so|but|then|also|i|im|we|my|it|its|you|bro|please|ok|only|now|no|not|dont|use|using|because|as|for|with|on|in|until|till|nothing"
                   r"|agents|everything|all|after|when|if|once|to|the|this|fix|make|do|complete|finish|continue|go)\b))")  # not "for the night shift page"
_SHORT = re.compile(r" (?:while|bit|moment|time being|some ?time)$")
# opus is an audio format, too: "the recordings are in opus", "opus, no mp3"
_FORMAT = re.compile(r" (?:codecs?|mp3|aac|ogg|wav|webm|flac|m4a|bitrates?|kbps|khz|ffmpeg|webrtc) "
                     r"| (?:audio|sound|voice|microphone|intercom|recordings?|speakers?)(?: \w+){0,3} (?:should|must|is|are|be|has|have|to|in|as|into|only|format)(?: (?:be|in|only|to|as|the))* @opus "
                     r"| (?:convert|save|record|encode|compress|transcode|store)\w*(?: \w+){1,6} (?:to|in|as|into) (?:only )?@opus ")


# `xhigh` as he may say it. Without a model beside it "extra effort" is a wish about the work, not a level.
_XHIGH = re.compile(r" (?:(?:x|extra|very) high|xhigh)(?= (?:effort|thinking|reasoning) )")
_BESIDE = re.compile(rf"( {G}(?: (?:agents|only|strictly|always|mode))*)(?: (?:,|with|and|on|at|in|using))*(?: (?:x high|xhigh)(?! (?:effort|thinking|reasoning) )| (?:an? )?extra effort)(?= )")


# What he dictates for his page or his docs is no order: "write in the docs that the agents can run on @x", "the hint should say use high effort"
_DICTATED = re.compile(r"( (?:write|mention|document|explain|add|put|state)(?: [^\s,]+){0,6}? (?:that|saying)(?! (?:you|i|we) )|(?<! you)(?<! i)(?<! we) (?:should|must|will|would) (?:say|read))(?= )"
                       r".*?(?= [,.?](?: |$)| (?:and|then|but) (?:then )?(?:use|run|do|make|fix|start|take|go|put|set|keep) | ?$)")
_QUOTED = re.compile(r"\b(says?|saying|reads?|text|label|title|tooltip|placeholder|caption|heading) ?:[^\n.?!]*")


def _in_context(sentence: str) -> str:
    """One sentence of clean(): a stated time becomes `today` ("for the rest of the week") or `for now` ("for a while"); `workers` are agents
    only beside a model, because his own programs have workers; `@opus` is no model where he writes about sound."""
    sentence = _DICTATED.sub(r"\1", sentence)
    if "@opus" in sentence and _FORMAT.search(sentence):
        sentence = sentence.replace("@opus", "opus")
    sentence = _XHIGH.sub(" xhigh", sentence)
    if "@" in sentence:
        sentence = _BESIDE.sub(r"\1 with xhigh effort", sentence.replace(" workers ", " agents "))
    return _TIME.sub(lambda m: " for now" if _SHORT.search(m[0]) else " today", sentence)


_NOT_A_NAME = re.compile(r"(?<!\S)/[\w:-]+|\b[a-z0-9]*_\w*|\bclaude-[a-z]+-\d[\w.-]*|\b(?:opus|sonnet|haiku|fable)-[a-z]\w*"
                         r"|\b(?!claude)\w+-(?:opus|sonnet|haiku|fable)\b")  # /commands, model ids, "opus-guard", "non-opus"


def clean(text: str) -> str:
    """His typed words, one space between tokens; ` . `, ` ? ` and ` , ` mark sentence and clause ends."""
    text = _QUOTED.sub(r"\1 ", _NOT_A_NAME.sub(" ", prompt_text.own_words(text)))
    text = re.sub(r"\betc\.", "etc", re.sub(r"\bsub[ -]agents?\b", "agents", text))
    out: list[str] = []
    for t in re.findall(r"[a-z0-9']+(?:\.\d+)*|\?|[.!;\n]|[,:&/]", text):
        t = "." if t in "!;\n" else "," if t in ",:&/" else _word(t)
        if t.startswith("@") and out and out[-1] == "claude":
            out.pop()
        if re.fullmatch(r"\d(?:\.\d+)?", t) and out and out[-1].startswith("@"):
            continue  # "opus 5.6"
        if not (t in ".,?" and out and out[-1] in ".?"):
            out.append(t)
    s = (" " + " ".join(out) + " ").replace(" do not ", " dont ")
    return "".join(map(_in_context, re.split(r"(?<= [.?])(?= )", s)))


def around(s: str, a: int, b: int) -> tuple[str, str, bool]:
    """The rest of the sentence before s[a:b] and after it, and whether the sentence asks."""
    start = max(s.rfind(" . ", 0, a), s.rfind(" ? ", 0, a))
    left = s[start + 2 if start >= 0 else 0:a]
    left = left if len(left) < 300 else " ... " + left[-300:].split(" ", 1)[1]
    ends = [e for e in (s.find(" . ", b), s.find(" ? ", b)) if e >= 0]
    end = min(ends) if ends else len(s) - 1
    return left, s[b:end + 1][:300], s[end:end + 3] == " ? "


# --- one form for what he writes in several ----------------------------------------------------------------------- #
_AGENTS = r"(?: agents| models?)?"
_RENEWED = tuple((re.compile(rx), new) for rx, new in (
    (rf" from (?:the )?{G}{_AGENTS}(?= (?:back |over )?(?:to|into) (?:the )?{G})", ""),                       # "from @x to @y"
    (rf" (?:replace|swap|exchange|change|switch|turn) (?:\w+ ){{0,3}}?{G}{_AGENTS} (?:with|by|for|to|into) (?={G})", " use "),
    (rf" (?:instead of|rather than|in place of)(?: \w+)?? {G}{_AGENTS}(?= )", ""),                             # "@y instead of @x"
    (rf" (?:(?:i |we )?(?:dont|do not|never) (?:\w+ ){{0,3}}?anything|nothing|no (?:other )?(?:models?|agents)|none)(?: else)? (?:but|other than|else than|except|besides|than|apart from) (?={G})",
     " use only "),
    (rf" pin (?:(?:this|the|my) )?project (?:to|on|with) (?={G})", " for this project use "),
    (rf" (?:every|all|each)(?: (?:the|my))? agents (?:in|of|for) (?:this|the)(?: whole)? project stays? (?:on|in|with) (?={G})", " for this project use "),
    (rf" make sure (?:that )?(?=(?:only )?{G}{_AGENTS} (?:is|are|does|do|will) )", " use "),
    (rf" ({G}){_AGENTS} (?:should|must|has to|have to) be used(?= )", r" use \1"),
    (rf"(?:^|(?<= [.,])) (?:the|this) project (?:always|only)(?= {G})", " for this project use only")))


def renewed(s: str) -> str:
    """The sentence without the model that he wants replaced, and "nothing but @x" as "only @x"."""
    for rx, new in _RENEWED:
        s = rx.sub(new, s)
    return s


# --- parts of the work, as policy roles --------------------------------------------------------------------------- #
_PARTS = (
    ("plan", r"plan\w*|spec\w*|architect\w*|orchestrat\w*|co ?ordinat\w*|cordinat\w*|brainstorm\w*"),
    ("design", r"design\w*|ui|ux|uiux|creative|mascot|animations?|visuals?|logo"),
    ("impl", r"imp?l?[aeo]?m[a-z]*t[a-z]*|impl|cod(?:e|ing|er)|build\w*|develop\w*|fix\w*|refactor\w*|frontend|backend"),
    ("review", r"review\w*|santa|breaker"), ("audit", r"audit\w*"), ("verify", r"verif\w*|test\w*|qa|checking"),
    ("debug", r"debug\w*"), ("security", r"security|secruity"), ("research", r"research\w*"),
    ("media", r"videos?|voice|films?|media"), ("release", r"deploy\w*|releases?"), ("default", r"docs?|documentation|clean ?up"),
)
_ANY = "|".join(x for _, x in _PARTS)
_PART_RX = re.compile(r"\b(?:" + "|".join(f"(?P<{n}>{rx})" for n, rx in _PARTS) + r")\b")
_REST = r"\b(?:rest|everything else|all other|anything else|other(?! tha?en?)|each step|every step)\b"
_HARD = r"\b(?:(?:very|most|really|super|only) (?:complex|hard|difficult|critical|tough|big|large)|toughest|hardest|complex (?:tasks?|jobs?|work)|hard (?:tasks?|jobs?|work)|if (?:only if )?needed|only if|(?:hard|complex|tough|critical)(?: ones)?(?= [.,]| $)|(?:hard|difficult|critical|important|tricky|complex)(?:est)? (?:parts?|bits?|pieces?|decisions?|things))\b"
_EASY = r"\b(?:easy|simple|small|basic|normal)(?: and \w+)?(?: (?:tasks?|jobs?|work|ones|things)|(?= [.,]| $))"
_TAKES = re.compile(rf"^ (?:agents )?(?:(?:can|should|will|to) )?(?:(?:do|does|handles?|takes?|gets?) )?(?:(?:the|all) )*(?:(?P<hard>{_HARD})|{_EASY}|{_REST})")
_WHEN = re.compile(r"^ (?:only )?(?:when|if|where) (?:\w+ ){0,4}?(?:needed|required|necessary|critical|complex|hard|tough|big|large|important) ")
_LIST = re.compile(r"^((?: (?:the|all|my|this|every|each|any|only|very|properly|end|to|and|in|,|creating|create|think|about|writing|write|doing"
                   rf"|frontend|complex|proper|whole|main|a|an|of|your|\d+|{_ANY}))+)(?: |$)")
_TRAILING = re.compile(rf"((?: (?:the|all|and|part|work|side|checks?|both|,|{_ANY}))+)"
                       r"(?: (?:should|must|can|could|you|to|also|always|go|goes|give|given|be|is|both|on|in|with|by|using|do|done|keep|use|it|this|that|them|everything))* $")
_NEXT = re.compile(rf"^ for (?:(?!and |then |but |, )\S+ ){{1,5}}(?:use|using|in|on|with) {G}")  # "... for the rest use @sonnet": that is about sonnet
_PERSON = re.compile(r"^ (?:implement[eo]rs?|reviewers?|planners?|designers?|coders?|builders?|breakers?|auditors?|testers?|agents) ")


def _roles(span: str) -> list[str]:
    seen: list[str] = []
    for m in _PART_RX.finditer(span):
        if m.lastgroup and m.lastgroup not in seen:
            seen.append(m.lastgroup)
    return seen


def part_of(left: str, right: str, several: bool) -> list[str]:
    """Policy roles, "*" (the rest) or "critical" that this mention is for; [] when it is for the whole task."""
    if _WHEN.match(right):
        return ["critical"]
    if m := _TAKES.match(right):  # "let @opus handle the difficult things and @sonnet the easy ones"
        return ["critical"] if m["hard"] else ["*"]
    does = re.match(r"^ (?:agents )?(?:does|handles|takes|(?:can|should|will|to) (?:do|handle|take)) (.*)$", right) or left.endswith(" let ") and re.match(
        r"^ (?:agents )?(?:do|handle|take) (.*)$", right)
    if does and (parts := _ahead(does.group(1))):
        return parts
    if re.match(r"^ to (?:understand|think|research)(?: ,)? (?:and|or) plan ", right):
        return ["plan"]
    if re.match(r"^ (?:agents )?(?:for|on) (?:all|everything|each)\b(?! other)", right):
        return []
    ahead = re.match(r"^ (?:(?:agents|parallel|models?|max|smartly|only|just|but|properly|multiple|\d+|also|from (?:the )?next step) )*"
                     r"(for|as|to|and|in) (.*)$", right)
    if ahead and ahead.group(1) in ("for", "as") and not _NEXT.match(right) and (parts := _ahead(ahead.group(2))):
        return parts
    if _PERSON.match(right) and (parts := _roles(right.split(" agents ")[0][:20])):
        return parts
    before = re.split(rf" [.?] |({G})", left)
    behind = before[-1]
    if len(before) > 1 and before[-2] and re.match(r"^ (?:agents )?(?:for|to|on|in|and) ", behind):  # "@opus for the plan, and code with ...": the
        behind = " " + " , ".join(behind.split(" , ")[1:]) if " , " in behind else behind              # first clause belongs to the model before it
    at = [m.start() for m in re.finditer(r" for(?=all | )", behind)]
    near = behind[at[-1]:] if at else ""
    if near and len(near.split()) <= 14 and (parts := _span(near)):
        return parts
    if re.search(_REST + r"(?: \w+){0,4} $", behind):
        return ["*"]
    if re.search(_HARD + r"(?: ,)?(?: then)?(?: use)? $", behind):
        return ["critical"]
    if re.search(_HARD, behind) and re.search(r" (?:that|this|it|which)(?: one)?(?: \w+){0,3} (?:to|on|with) $", behind):
        return ["critical"]
    if several or re.search(rf" (?:all|the) (?:the )?(?:{_ANY}) (?:work|part|side|stuff) (?:\w+ ){{0,5}}$", behind):
        if (named := _TRAILING.search(behind)) and (parts := _roles(named.group(1) + " ")):
            return parts
        if ahead and not ahead.group(2).startswith("for "):
            return _ahead(ahead.group(2))
    return []


def _span(near: str) -> list[str]:
    if re.search(_HARD, near):
        return ["critical"]
    if re.search(_REST + "|" + _EASY + r"|^ forall", near):
        return ["*"]
    return _roles(near)


def _ahead(text: str) -> list[str]:
    """The parts at the start of the words that follow `for` / `as` / `to` / `and`."""
    stop = re.search(rf" (?:[.?]|{G}|use|using|then)(?: |$)", " " + text)
    span = (" " + text)[:stop.start() if stop else None] + " "
    if stop and stop.group(0).startswith(" @") and re.search(r" (?:with|by|on|to|in|is) $", span) and (cut := max(span.rfind(" , "), span.rfind(" and "))) > 0:
        span = span[:cut] + " "  # "@opus for the plan and code with @sonnet": the last part is the next model's
    span = span[:90]
    if re.match(r" (?:this|it|the whole|whole) (?!plan|spec|audit|review|design)", span):
        return []
    if re.match(rf" (?:the |all )*(?:{_REST}|{_EASY})", span):
        return ["*"]
    listed = _LIST.match(span)
    parts = _roles(listed.group(1) + " ") if listed else []
    if re.search(_HARD, span[:50]) and not (parts and " very " not in span[:50]):
        return ["critical"]
    return parts
