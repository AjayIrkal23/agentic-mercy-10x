"""model_words.py: the words for lib/model_clauses and lib/model_orders: the lists of those they know, his spelling, model names, and one form for what he writes in several.

clean(text)   his typed words as tokens, in one form; a model is `@opus`, several in one breath are `@opus+@sonnet` ("and") or `@opus|@sonnet` ("or"), ends of
              clauses and sentences are ` , ` ` . ` ` ? `
"""
from __future__ import annotations

import re

from lib import prompt_text

MODELS = ("haiku", "sonnet", "opus", "fable")


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


LEVEL = {"max": "max", "maximum": "max", "highest": "max", "xhigh": "xhigh", "high": "high", "medium": "medium", "low": "low"}
USE = _set("use using run running rerun go goto switch change move shift put bring keep stay stick continue start restart launch spawn spin take pick choose make set turn"
           " want let lets give finish complete do work working try implement build fix redo prefer touch")
ONLY = _set("only strictly always exclusively")
ALL = _set("all every each everything everywhere anything anywhere")
NOT = _set("dont not never no without stop avoid skip")
END = _set("off remove end cancel disable drop clear leave quit exit over enough forget undo lift kill unpin notneeded")
USUAL = _set("normal usual default defaults automatic automatically auto standard regular smart smartly routing")
CHOOSES = _set("choose choosing choice decide decides deciding pick picking select selecting selection yourself itself")
AGAIN = _set("back again return reset revert restore before was were")
BREAK = _set(", and then but so because since plus while")
FILL = _set("ok bro now please just properly directly inline instead also too it its this that them these those the my your you of to be in on with by at for from fully"
            " completely yes yeah hey hi sir man here agents tasks task work job jobs session project prompt chat workflow workflows parallel multiple multi whole entire full"
            " complete models model mode modes more ever any today hereafter level levels effort thinking must should isfine up down as one done me thing way own sessions mix"
            " together both needed fast quick quickly asap early")
WORDS = USE | ONLY | ALL | NOT | END | USUAL | AGAIN | FILL | {"allowed"}
IN_USUAL = WORDS | CHOOSES | _set("how can they were you think best whatever right thanks")  # only in a clause that names no model
AFTER = _set("for on in to the my your this that these those with by at from of as a an")  # what follows them belongs to them
GOVERNS = AFTER - {"this", "these"} | NOT | _set("can could will would should may might must we they he she i you who which how why what when where if did does do is are was were be or :")
STARTS = _set("use using go switch keep run do bring start restart make put please want stop dont no")  # a clause may begin with these although he left the comma out
VERBS = _set("fix find check make add create implement build audit plan think review redesign design write start continue complete finish go change update remove delete test verify research"
             " read look see tell give show deploy run commit push do dont keep move rename refactor improve investigate debug explain compare use put set get bring fill please want hope")
LIMITS = _set("only not except rarely sparingly less sometimes when if where unless maybe mostly mainly for on in to")  # they make the clause before them smaller
REASON = _set("it its i im my they we because")  # "sonnet only i am low on usage", but not "with max effort we can finish it"
CLOSES = _set("bro please ok now man sir")
STATES = _set("is are was were has had keeps costs cost takes took eats ate burns made makes broke fails did does doesnt gave gives wont cant limit usage quota didnt isnt")
TIMES = _set("if when whenever once after unless")
OTHERS = _set("he she they client clients customer customers user users people said says saying told tells tell asked text label title button caption heading tooltip placeholder api"
              " bot chatbot readme docs suppose imagine example :")
ASKS = _set("why who which how what did does is are was were explain compare count translate")

# --- his spelling ------------------------------------------------------------------------------------------------- #
_NOT_MODELS = {"opts", "opes", "opens", "onus", "ops", "oops", "bonus", "fables", "fabled"}
_SPELL = {w: k for k, ws in {
    "only": "onky onyl olny onlt onlyy onlly ony", "use": "ues usee uuse utilize utilise yse uze",
    "using": "suing usign usin uisng usng", "strictly": "striclty strictily stricly strictlly", "should": "shoud shuld shoukd",
    "parallel": "parllel parlllel parellel paralell parrallel parallell parrlel", "agents": "agent subagents subagent agnets agnet",
    "dont": "don't donot dnt", "effort": "efforts efort eforts effor effrot", "project": "repo repository codebase",
    "ok": "okay oke", "so": "soo", "you": "u", "your": "ur", "yourself": "urself",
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


# --- one form for what he writes in several ------------------------------------------------------------------------- #
_G = r"@(?:opus|sonnet|haiku|fable)"
_L = r"(?:max|maximum|highest|xhigh|high|medium|low)"
_COUNT = r"(?:the|this|a|an|one|two|three|few|some|next|whole|entire|all|rest|of|coming|couple|full|half|my|\d+)"
_SHORT = r"(?:hours?|hrs?|minutes?|mins?|day|morning|afternoon|evening|night|today|tonight|tomorrow(?: morning)?)"
_LONG = r"(?:weeks?|months?|days|sprint|milestone|phase|weekend|(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
_FOR = r"(?:for|until|till|upto|up to|during|over|within)"
_THEN = (r"(?= (?:[.,?@]|$|(?:and|so|but|then|also|i|im|we|my|it|its|you|bro|please|ok|only|now|no|not|dont|use|using|because|as|for|with|on|in|until|till|nothing|agents"
         r"|everything|all|after|when|if|once|to|the|this|fix|make|do|complete|finish|continue|go|max|low|high|medium|effort)\b))")  # not "for the night shift page"
_WHO = r"(?: agents| models?)?"
# opus is an audio format, too
_SOUND = re.compile(r" (?:codecs?|mp3|aac|ogg|wav|webm|flac|m4a|bitrates?|kbps|khz|ffmpeg|webrtc|audio|sound|microphone|intercom|recordings?|speakers?) ")
_SAME = tuple((re.compile(rx), new) for rx, new in (
    (r" (?:x|extra|very) high(?= )| extra(?= effort )", " xhigh"),
    (r" (?:full|maximal|complete)(?= effort )", " max"),
    (r" (?:remove|clear|delete|drop|lift) (?:(?:the|this|my) )?(?:(?:model|project) )?pin(?= )", " unpin"),
    (r" make sure(?: (?:that|to|you|u|and))*(?= )| as well(?= )", " also"),
    (r" (?:from (?:now|today|here|this point)(?: on(?:wards?)?)?|now onwards|here ?after|going forward|permanently|forever"
     r"|(?:until|till|unless) i (?:say|tell|change|ask|want)(?: (?:it|so|you|stop|no|otherwise|something else))*)(?= )", " hereafter"),
    (rf"(?: {_FOR}(?: {_COUNT})* {_SHORT}| (?:this|the whole|all) (?:day|morning|afternoon|evening|night)| tonight| today)+{_THEN}", " today"),
    (rf" (?:{_FOR}(?: {_COUNT})*|(?:this|the)(?: whole| entire)?) {_LONG}{_THEN}", " hereafter"),
    (r" for (?:a while|a bit|the moment|the time being|some ?time)(?= )", " now"),
    (r" (?:so )?(?:now )?(?:what|all) (?:you|we|i) (?:\w+ ){1,5}?is(?= )", " ,"),                       # "what you have to do is"
    (r" what i (?:said|told)(?: you)?(?= )", " thing"),
    (r" (?:you |we )?dont (?:have|need) to(?: (?:use|run|be))?(?= )", " notneeded"),
    (r" i (?:dont|do not|never) (?:want|need|like) (?:you|u) to(?= )", " dont"),
    (r"(^|[.,?]| (?:bro|ok|so|and|then)) (?:can|could|will|would) (?:you|u) (?=(?:use|run|do|switch|go|start|make|put|turn|stop) )", r"\1 please "),
    (rf" effort [:=,] (?={_L} )", " effort "),
    (r" i (?:dont|do not|never) (?:want|need|like)(?: to(?: use| see)?)?(?= )", " no"),
    (r" i (?:want|need|said|say|prefer|would like)(?: you)?(?: to)?(?: that)?(?= )", " want"),
    (r" (?:has|have|need|needs) to(?= )", " must"),
    (r" (?:is|are)(?: (?:now|any ?more))? not (?:needed|required|necessary)(?: any ?more)?(?= )| no longer (?:needed|required|necessary)(?= )", " notneeded"),
    (r" (?:is|are)(?: (?:also|now|again|back))* (?:ok|fine|enough|allowed|good enough|sufficient)(?= )", " isfine"),
    (r" you (?:can|may|could)(?: also| now)?(?= (?:stop|leave|remove|go|end|drop|turn|switch|shut|choose|decide|pick) )", ""),
    (r" (?:turn|switch|shut) (?:off|down)(?= )| get rid of(?= )", " off"),
    (r" no need (?:of|for|to use|to run)(?= )| no longer(?= )| no more(?= )", " no"),
    (r" (?:the )?models? (?:and|or|,) (?:the )?effort(?: both)?(?= )", " models+effort"),
    (rf" from (?:the )?(?:{_G}|{_L}){_WHO}(?= (?:back |over )?(?:to|into) (?:the )?(?:{_G}|{_L}))", ""),    # "from @x to @y"
    (rf" (?:replace|swap|exchange|change|switch|turn) (?:\w+ ){{0,3}}?{_G}{_WHO} (?:with|by|for|to|into) (?={_G})", " use "),
    (rf" (?:instead of|rather than|in place of) (?:the )?(?:{_G}|{_L}(?: effort)?){_WHO}(?= )", ""),        # "@y instead of @x"
    (rf"( {_G}(?: (?!not )\w+){{0,3}})(?: ,)?(?: and| but)? not (?:on |in |with )?{_G}{_WHO}(?= (?:[.,?]|and|but|bro|please|ok|now) | $)", r"\1"),  # "@y not @x"
    (rf" (?:(?:dont|do not|never) (?:use |want |need )?anything|nothing|no (?:other )?(?:models?|agents)|none)(?: else)? (?:but|other than|else than|except|besides|than|apart from) (?={_G})",
     " use only "),
    (r"(?: ,)?(?: and)? nothing else(?= )", ""),
    (rf" pin (?:(?:this|the|my) )?project (?:to|on|with) (?={_G})", " for this project use "),
    (rf" ({_G}){_WHO} (?:should|must) be used(?= )", r" use \1"),
    (rf"( {_G})(?: ,)? and (?={_G})", r"\1+"),
    (rf"( {_G})(?: ,)? or (?={_G})", r"\1|"),
    (rf"(?<! not)(?<! no)(?<! dont use)( {_G}) , (?=@[a-z+|@]+ (?:[.,?]|$|and |only |smartly |both |together ))", r"\1+"),  # but "not @x, @y"
))

_NOT_A_NAME = re.compile(r"(?<!\S)/[\w:-]+|\b[a-z0-9]*_\w*|\bclaude-[a-z]+-\d[\w.-]*|\b(?:opus|sonnet|haiku|fable)-[a-z]\w*"
                         r"|\b(?!claude)\w+-(?:opus|sonnet|haiku|fable)\b")  # /commands, model ids, "opus-guard", "non-opus"


def clean(text: str) -> str:
    """His typed words, one space between tokens. A colon stays a token: what follows it may be a text for his page."""
    text = _NOT_A_NAME.sub(" ", prompt_text.plain(prompt_text.own_words(text)))
    text = re.sub(r"\betc\.", "etc", re.sub(r"\bsub[ -]agents?\b", "agents", text))
    out: list[str] = []
    for t in re.findall(r"[a-z0-9']+(?:\.\d+)*|\?|[.!;\n]|[,&/:]", text):
        t = "." if t in "!;\n" else "," if t in ",&/" else t if t == ":" else _word(t)
        if t.startswith("@") and out and out[-1] == "claude":
            out.pop()
        if re.fullmatch(r"\d(?:\.\d+)?", t) and out and out[-1].startswith("@"):
            continue  # "opus 5.6"
        if not (t in ".,?" and out and out[-1] in ".?"):
            out.append(t)
    s = (" " + " ".join(out) + " ").replace(" do not ", " dont ").replace(" ok ? ", " . ")
    s = "".join(x.replace("@opus", "opus") if "@opus" in x and _SOUND.search(x) else x for x in re.split(r"(?<= [.?])(?= )", s))
    for rx, new in _SAME:
        s = rx.sub(new, s)
    return re.sub(r" {2,}", " ", s)


__all__ = ["MODELS", "clean"]
