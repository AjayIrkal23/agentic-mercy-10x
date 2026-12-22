"""model_told.py: the sentence rules of lib/model_intent and lib/effort_words: is a named model an instruction to the workers, or a
ban, for which work, and for how long.

`left` and `right` are the words before and after the name in its sentence, as lib/model_words.clean() writes them;
`asked`: the sentence ends in a question mark.
"""
from __future__ import annotations

import re

_FILL = (r"(?:(?:only|just|the|a|an|latest|new|your|my|all|full|multiple|more|max|maximum|around|about|up|to|\d+|parallel|agents|either|any|one|of|both|whichever|between|at"
         r"|models?|workflows?|inline|directly|always|strictly|properly|it|this|them|with|on|in|and|please) ){0,7}")
_VERB = re.compile(
    r" (?:use|using|go (?:with|for|to|on|back to)|goto|stick (?:to|with)|prefer|need|want|take|pick|choose|let|deploy|spin up|(?:put|keep)(?: \w+){0,4} on|keep"
    r"|(?:give|hand|leave|assign)(?: \w+){0,6} to|(?:goes|go|given) to|(?:done|handled|written|built) (?:by|on|with)|(?:this|that|it)(?: one)? needs|mix"
    r"|(?:do|run|rerun|build|make|finish|implement|fix|continue|redo|restart|start)(?: (?:it|this|that|them|everything|all|again))+ (?:on|in|with|by|via|as)|try(?: \w+){0,2} (?:on|in|with)"
    r"|launch (?:it |this |them )?(?:in|on|with)|to be (?:run|ran)(?: again)? (?:on|in|with)"
    r"|(?:switch|change|move)(?: \w+){0,5} to|(?:switch|continue|resume|keep)(?: \w+){0,3} (?:with|on|in|to)"
    rf"|make (?:\w+ ){{1,6}}?(?:it|them|this|are|is|be|all)|(?:make|set) (?:it|them|this|that|everything)) {_FILL}$")
_DO = (r" (?:run|re ?run|do|redo|start|restart|implement|build|finish|design|make|create|plan|audit|review|write|fix|work on|launch"
       r"|spawn|assign|execute|handle|test|verify|check|generate|help) ")
_PREP = re.compile(rf"{_DO}.*?(?:on|in|with|by|via|of) {_FILL}$|^ (?:please )?(?:on|in|with|to use) {_FILL}$")
_SPAWN = re.compile(rf" (?:start|launch|spawn|run|open|assign|have) {_FILL}$")
_MAKE_IT = re.compile(r" (?:make(?: \w+){0,3}|(?:turn|switch) on(?: the)?|enable|activate|stay(?: \w+)? (?:on|with|in)|work (?:\w+ ){0,3}(?:on|with|in)) $")  # orders only beside "@x only"
_SHOULD = re.compile(rf" (?:should|must|can|has to|have to|needs? to) (?:\w+ )?(?:be|run|go|be done|be running)(?: \w+)? {_FILL}$")
_ASK = re.compile(r" (?:ask|tell|get|put) $")  # "ask @x to look at the crash", "put @x on this"
_ASK_TO = re.compile(r"^ (?:agents )?(?:to (?!be |do so )\w+|on (?:this|that|it|them|these|the|all|everything) )")
_FOREVER = re.compile(r" (?:(?:until|till|unless) i |from (?:now|this point|today|here)\b|(?:now|today) onwards? |hereafter |going forward |permanently |forever |every time |keep it like that )")
_REPORT = re.compile(r" (?:yesterday|last (?:week|month|night|year|session))(?: \w+){0,12} $|(?<! i) (?:told|said|says?|saying|heard|suggest(?:s|ed)|recommends?|recommended|notes?|article|blog)(?: \w+){0,6} $"
                     r"|(?:told|tell|ask|asked) (?:(?:the|my|our|his|her|their|all|some) )?(?:team|users?|customers?|clients?|people|friends?|colleagues?|guys|boss|staff|developers?|him|her)(?: \w+){0,6} $")
_INFO = re.compile(r"^ (?:(?:and|so|but|ok|bro|hey|also) )*(?:do(?= (?:you|we|they|i) | $)|does|did|how|what|which|who|why|is|are|show me|tell me|check|(?:can|could) you (?:check|tell|show)) "
                   r"| how (?:many|much) |^ (?:\w+ ){0,2}(?:can|could|will|would|should) $")
_SUPPOSE = re.compile(r" if (?:i|we|you)(?: \w+){0,5} $| (?:we|they|he|she|it|users?|app|system|bot) $")
_NOUN = re.compile(r" (?:my|your|our|the|a|after|since|before|when|about) $")  # "after my switch to @x"
_ONCE = re.compile(r"^ (?:(?:and|so|ok|bro|now|then) )*(?:once|when|after|as soon as|if) (?:\S+ ){1,8}?(?:done|finish(?:ed|es)?|ready|completed?|over|through)(?: ,)? ")
_FINE = re.compile(r"^ (?:agents )?(?:(?:is|are) (?:fine|enough|ok|okay|allowed|sufficient|good enough)|will do) ")
_ALWAYS = re.compile(r" (?:always|permanently|whenever|every time|forever) ")
_CLAUSE = re.compile(  # "@x only fix the header" is an order, "@x only was a mistake" is none
    r"^ (?:agents )?(?:(?:for|on|ok|bro|please|always|here|this|now|nothing|until|till|mode only)\b|and @|[,.] |$|only (?!(?:(?:mode|flag) )?(?:is|was|are|were|has|had|does|did|will|would"
    r"|should|can|cant|could|(?:make|work|fail|give|need|look|seem|mean|cost|take|help|show|break|come|go|run|end|stop)s|came|went|gave|broke|made|took|cost)\b))")
_FILLERS = re.compile(r"(?: (?:ok|bro|now|and|but|so|go|yes|then|i said|here))* ")
_ALL = re.compile(r" (?:(?:all|only|strictly|please)|(?:every(?: single)?|all(?: the| my)?) agents(?: \w+){0,3}|(?:everything|every agent|all of them)(?: \w+){0,2}) $")
_STATED = re.compile(r" (?:is|was|are|were|flags?|mode|modes|said|say|says|when|like|old|existing|exist|why|if|started|opened) ")
_ASKED = re.compile(r"(?:^ | [.,?] )(?:(?:and|so|but|ok|bro|hey|also) )*(?:why|who|is|are|was|were|did|does|do you|have you|which|how"
                    r"|what if|should (?:i|we)|can (?:i|we))(?: \w+){0,6} $| if (?:i|we|it|you) $")
_OTHERS = re.compile(r" (?:it|he|she|they|we|i|app|application|system|server|chatbot|assistant|ai|feature|module|website|product|users?)"
                     r"(?: (?:will|would|should|must|can|could|is|are|am|was|were|been|currently|only|to|then|be))+ $"
                     r"| (?:am|is|are|was|were|been|im|supposed to|which|that) $")
_PRODUCT = re.compile(
    r"^ (?:style|poems?|theme|cards?|columns?|logo|badge|label|quota|usage|bill|branch|option|button|price|key|api|sdk|env|token|endpoint|row|story|model (?:id|name)) |^ to the (?:\w+ ){0,2}(?:list|dropdown|table|menu|config\w*|settings) "
    r"|^ (?:(?:agents|models?|as well|also) )*(?:(?:for|as|to) (?:\w+ ){0,3}?(?:analy\w+|extract\w*|ocr|pars\w+|classif\w+|transcri\w+"
    r"|translat\w+|summar\w+|bills?|invoices?|receipts?|chat\w*|embedding\w*|vision|gradin?g?|scoring|decision|users?|customers?|answer\w*"
    r"|pro|plus|main session|api|terra)\b|in (?:the|my|our) (?:\w+ )?(?:chat\w*|bot|api)\b|(?:very |too |, )*(?:rarely|sparingly|less) |(?:as|is) (?:the |a )?(?:fallback|default|backup)\b)")
_A = re.compile(r" (?:the|an?|this|that|our|my|each|every|one|two|\d+) $")  # "in the @x section", "a @x tab", "the @x plan": a thing in his product
_THING = re.compile(r"^ (?:(?!for|on|in|to|and|or|with|agents|by|as|from)\w+ )?(?:sections?|pages?|tabs?|chapters?|screens?|menus?|categor(?:y|ies)|apps?|plans?|tiers?|packages?|stor(?:y|ies)|tales?"
                    r"|books?|cards?|names?|titles?|headings?|fields?|box(?:es)?|icons?|images?|badges?|prices?|pricing|dropdowns?|toggles?|filters?|banners?|slides?|widgets?|subscriptions?) (?!agents )")
_PRODUCT_LEFT = re.compile(r" (?:(?:supports?|accepts?|plays|sells|offers?)(?: only)?|terra|(?:default|fallback) model|model (?:name|id|field|param\w*|config\w*|dropdown)|chatbot|assistant|api|ai|bot)(?: \S+){0,3} $| for (?:the )?(?:analy\w+|extract\w*|ocr|pars\w+|classif\w+"
                           r"|transcri\w+|summar\w+|bills?|invoices?|receipts?|chat\w*|grading|scoring|users?|customers?)(?: \S+){0,3} $"
                           r"| (?:when|if|once|whenever|after) (?:(?:the|a|an|any|every) )?(?:\w+ )?(?:users?|customers?|visitors?|players?)(?: \S+){1,8} $"
                           r"| (?:move|switch|change|upgrade|downgrade|route|send)(?: \S+){0,3} (?:users?|customers?|accounts?|requests?|messages?)(?: \S+){0,3} $")
# "as soon as a proof is there i want the @x to check it", "use @x for this, they wont do it often": most likely his product does that. The lead hears of it
_DATA = r"(?:proofs?|photos?|pictures?|selfies?|documents?|papers?|pdfs?|forms?|passports?|licen[cs]es?|certificates?|bills?|invoices?|receipts?|messages?|e?mails?|entries|entry)\b"
_IN_HIS_APP = re.compile(r"^ (?:agents )?(?:(?:to|should|will|must|can|has to) )?(?:check|verify|validate|read|scan|extract|fill|detect|recogni[sz]e|compare|match|score|grade|decide|approve|reject|reply|answer)\w*"
                         rf" (?:\w+ ){{0,4}}?{_DATA}"
                         r"(?! (?:pages?|screens?|sections?|modules?|apis?|endpoints?|tables?|lists?|components?|code|features?|flows?|tabs?|routes?|services?|logic|bugs?|issues?|views?|uploads?|design)\b)")
_APP_FLOW = re.compile(rf" (?:as soon as|when|whenever|once|if|after) (?:\S+ ){{1,8}}?(?:(?:upload|submit|provid|attach|scan|enter|fill)\w* |(?:giv|send|take|show|add)\w* (?:\S+ ){{0,3}}?{_DATA})")
_THEY = re.compile(r"^ (?:for (?:this|that|it) )?(?:, )?(?:as|because|since) (?:they|he|she|nobody|(?:the )?(?:users?|customers?|clients?|people|drivers?)) (?:won't|wont|dont|do not|will not|will only|only|rarely|hardly) ")
_USES = re.compile(r" (?:use|using|with|by|via|on|in|to)(?: \w+)? $")
REASON = re.compile(r" (?:[.,?]|because|since|its|it is|too|i am|im|my)(?= |$)")  # "remove max its taking hours": he leaves the comma out
API_BATCH = re.compile(r" batch (?:so )?(?:my |the )?apis? ")  # work that his product sends to a model
POLITE = re.compile(r" (?:can|could|will|would) you | please | lets ")
_PROPOSES = re.compile(r" (?:can|could|should|shall) we ")  # "can we do it on @x ?" asks, and the lead may say yes
_DONE = r"(?!needed|related|based)\w{3,}ed|broke|found|made|wrote|said|forgot|lost|left|built|got|gave|went|took"  # "the @x agent broke the header"
TOLD_OF = re.compile(r"^ (?:(?:will(?! do )|would|is(?! (?:fine|enough|ok|allowed) )|was|did|does|has|had|can|cant|might|keeps?|costs?|messes|says?|" + _DONE + ")"
                     r"|agents (?:(?:is|are)(?! (?:fine|enough|ok|allowed) )|was|were|did|had|have|keep|kept|cost|" + _DONE + ")) ")
_WORKER = re.compile(r"^ (?:(?:parallel|only|also|as well|max|\d+) )*agents ")
_KNOWN = re.compile(r" (?:the|this|that|these|those|your|which|what|last|previous|other) $")  # "the @x agents take too long": they are there already

# "@x only": an order, or the name of the mode in a sentence about it ("the test for @x only fails", "show @x only in the header")
_ONLY = re.compile(r"^ (?:mode )?(?:only|strictly)(?: mode)?(?= (?:for|in|on|from|till|until|unless|now|please|again|ok|and|bro|agents|strictly|always|everywhere|here|today"
                   r"|end|to|with|no|not|use|so|because|as|also|then|max|\d+|parallel|models?|properly|every|when|once|it|this|everything|i|we|dont|my|the|at|if) | [.,?] | $)")
_NAME_OF = re.compile(r" (?:shows?|displays?|print|prints|reads?|writes?|called|named|titled|like|how|where|that|toggle|button|option|setting|checkbox|test|rule|pattern|phrase|bug)(?: \w+){0,3} $")
_SWITCH_ON = re.compile(r" (?:(?:turn|switch) on|enable|activate|put(?: \w+){1,3} (?:in|on|to|into)|go (?:in|into|to|on)|(?:switch|change|move|set)(?: \w+){0,3} (?:to|into|in)|back (?:to|in|into)"
                        r"|use|(?:keep|stay|run|start)(?: \w+){0,3} (?:in|on))(?: (?:the|my|that|full|strict))* $")
_ONLY_MODE = re.compile(r"^ (?:only(?: mode)?|mode(?: only)?)(?= (?:now|again|please|bro|for|from|till|until|and|always|ok) | [.,?] | $)")

_ONLY_L = re.compile(r" (?:every(?: single)?|all(?: the| my)?) agents (?:(?:is|are|should|must|has|to|be|on|in|with|run|runs|go|goes) )*$| (?:only|strictly|exclusively|always|nothing but)(?: (?:use|using|run|on|in|with|the|for this))* $"
                     r"| (?:they|it|agents|them|these) (?:are |is |should be |must be )?all $| all agents (?:\w+ ){0,3}$"
                     r"| (?:need|want|make it|make them|make sure \w+ are) all $|(?:^| ,| and| now) all $| everything (?:(?:should|must|has|to|be|run|runs|goes|go) )*(?:on|in|with) $| from now(?: \w+){0,12} $")
_ONLY_R = re.compile(r"^ (?:(?:agents|models?|inline|mode) )*(?:(?:only|strictly|exclusively|always|everywhere)\b(?! (?:if|when|one|for (?!this|the|now|all)))"
                     r"|from now\b|for (?:everything|all)(?: agents| of them)?(?= [.,?]| *$)|mode(?: on)? *$)")
# "@x (only) today", "today use @x": a stated time is a standing mode. "Finish this today with @x" states when the work is due.
_TODAY_R = re.compile(r"^ (?:(?:agents|only|models?|please|bro|for|all|every|everything|the|my) )*today ")
_TODAY_L = re.compile(r"(?:^| (?:,|and|so|but|ok|bro)) (?:(?:only|just|for) )*today (?:(?:only|just|please|lets?|we|i|use|using|go|run|work|on|with|want|need|to|keep|it|everything|all|agents) )*$")
PROJ = r"(?:this|the)(?: whole| entire)? project\b"
_WE_USE = r"(?:always|please|only|just|i|we|want|need|use|using|work|working|take|run|go|with|keep|it|on|in|everything|all|agents|should|must|be|has to|have to|are|the|every|each|my)"
_PROJ_L = re.compile(rf" (?:for|in) {PROJ}(?: ,)?(?: {_WE_USE})* $")
_PROJ_IS = re.compile(rf" {PROJ} (?:\w+ )?(?:runs?|goes|works?|stays?|(?:should|must|has to) (?:be|run|stay))(?: (?:on|in|with))? $")
_PROJ_ALWAYS = re.compile(rf" (?:(?:for|in|on) {PROJ}|(?:work|working|are|come) (?:in|on) (?:this|the) (?:folder|project)\b).*? (?:always|permanently|every time|forever|@)|"
                          rf" (?:always|permanently|whenever|every time|forever) .*?{PROJ}")
_PROJ_R = re.compile(rf"^ (?:(?:only|always|strictly|agents|models?) )*(?:for (?:(?:the|all|my|every) )*agents )?(?:for|in|on|across) {PROJ}")

# --- what he does not want ------------------------------------------------------------------------------------------ #
NO = r"no(?! (?:use|run|start|switch|go|take|pick|choose|put|let|give) (?!of |for ))"  # "no use @x" is "no, use @x": he leaves the comma out
_NEG = re.compile(rf" (?:dont|do not|never|avoid|skip|exclude|forbid|ban|without|not|{NO}|no need (?:for|to|of)|no more|stop(?= (?:using|running|going))|\w+n't)"
                  r"(?: (?:use|using|go|going|goto|to|on|in|of|for|the|any|even|just|only|run|running|switch|want|need|see|start|pick|choose|waste|spend|burn|touch|take|give|put|let|ever)){0,5} $")
_NOT = r" (?:dont|do not|never|not to|(?:should|must) not|shouldn't|mustn't)(?: (?:ever|you|just|now|yet|please|even|again|want|to|dare)){0,4}"
NEGATED = re.compile(_NOT + r"\s*$")  # right before a verb it turns the order around: "dont change it to @x"
KEEP = re.compile(_NOT + r" (?:stop|end|avoid|skip|exclude|forbid|ban|leave(?! (?:it|this|that|them) to)|exit|quit|drop|kill|lift|undo|remove|disable|clear|reset|delete|cancel|get rid of"  # "dont stop using @x"
                  r"|forget|reduce|lower|decrease|cut|(?:turn|switch|shut) (?:off|down))(?: \w+){0,3} $")
_NOT_THERE = re.compile(r" (?:dont|do not|\w+n't) (?:see|find|know|have|get)(?: \w+){0,2} $| why (?:\w+ ){0,3}$| why (?:dont|didn't|not)(?: \w+){0,4} $")
_IF_NOT = re.compile(r" if (?:i|we|you|they|it) (?:\w+ )?(?:dont|do not|never|not) ")
_BANNED = re.compile(r"^ (?:agents )?(?:(?:is|are) (?:now )?(?:banned|forbidden|not allowed|off limits|out)|(?:(?:should|must|may) (?:not|never)|shouldn't|mustn't)"
                     r" (?:be used|(?:do|touch) (?:this|it|that|anything|any of (?:this|it|that)))) ")
_BAN_WORD = re.compile(r" (?:dont|do not|not to|never|avoid|skip|exclude|forbid|ban|without|no|stop|banned|forbidden|off limits|not allowed|\w+n't) ")
# "dont run everything on @x", "not only @x", "dont use @x for everything", "you dont have to use @x": some of it is fine
_NOT_ALL = re.compile(r" (?:dont|do not|never|not|no need|\w+n't)(?: (?:use|using|run|running|start|spawn|launch|put|do|make|set|send|give|keep|have|need|want|you|ever|to|it|them|the|go|with|on|in)){0,5}"
                      r" (?:everything|all|always|only|just|every(?: single)?(?: \w+)?|each \w+)(?: \w+){0,3} $"
                      r"| (?:(?:dont|do not|not|no longer|\w+n't) (?:have|need) to|no need to) (?:\w+ ){0,4}$| (?:stop|no more|end|quit)(?: using| running)? (?:only|just|always) $")
_NOT_ALL_R = re.compile(r"^ (?:agents )?(?:only|always|everywhere|all the time|every time|for (?:everything|all|every \w+|each \w+)) ")
_NOT_NEEDED = re.compile(r"^ (?:agents )?(?:is|are) (?:not (?:needed|required|necessary) (?:any ?more|now)|no longer (?:needed|required|necessary)) ")
_EVER = re.compile(r" (?:never|again|anymore|any more|ever|permanently|always|forever|from (?:now|today|here)) ")
_EVERYWHERE = re.compile(r" (?:for (?:anything|the (?:whole )?session)|anywhere|at all|at any cost) ")
# "for the readme", "on this page"; not "for everything", "in parallel", "on max", "for the time being"
_WHOLE = (r"(?:(?:all|any\w*|every\w*|each|now|today|agents|my agents|(?:this|the) (?:whole|entire|complete|full|rest|agents|project|session)|max\w*|x?high|medium|low|full)\b"
          r"|(?:(?:the|a|some|next|this|these|\d+) )*(?:time being|moment|while|minutes?|hours?|days?|weeks?|months?|morning|evening|night|weekend)\b)")
_ONE = rf"(?:(?:for|on) (?!{_WHOLE})|in (?=the |this |that |my |our )(?!{_WHOLE}))"
_FOR_ONE = re.compile(rf"^ (?:agents )?(?:only )?{_ONE}\w")
_LESS_OF_IT = re.compile(rf"^ (?:agents )?(?:only|(?:, )?(?:but )?not) (?!(?:for|on|in) (?:this|these|that) ){_ONE}")  # "@x only for the readme", "@x but not for small things"
_FOR_ONE_L = re.compile(rf"(?:^| (?:,|but|and|then|except)) (?:\w+ )?{_ONE}(?:\w+ ){{1,5}}?(?:, )?"
                        r"(?:(?:i|we|you|please|only|just|now|want|need|use|using|take|run|go|with|on|in|to|dont|do|not|no|never|avoid|can|should|must|have) )*$")
_THIS_WORK = re.compile(r" (?:for|on|in|with) (?:this|it|that|them|these|those)(?= (?:(?:one|task|time|round|work|job|run|please|bro|now|and|only|too|use|go|i|then|but|so|also|end|dont|with)\b|[.,?]|$))")


def told(left: str, right: str, asked: bool) -> bool:
    """Whether one mention tells the worker which model to use. `left` and `right` are the rest of its sentence."""
    sentence = left + right
    if product(left, right) or not_all(left, right) or _THEY.match(right) or not _USES.search(left) and (_IN_HIS_APP.match(right) or _APP_FLOW.search(left)):
        return False
    left = re.sub(r" what (\w+ ){1,5}(?:do|di|did|want|need) is ", " , ", _ONCE.sub(" , ", left))  # "what you have to do is use ..."
    polite = POLITE.search(left) and not re.search(r" (?:why|who|how) ", left)
    if asked and not polite:
        return False
    if m := _VERB.search(left) or (_ONLY_MODE.match(right) and _SWITCH_ON.search(left)):
        head = left[:m.start() + 1]
        return not (_ASKED.search(head) or _OTHERS.search(head) or _REPORT.search(head) or _NOUN.search(head) or (_SUPPOSE.search(head) and not m.group(0).startswith((" need", " want"))))
    if left.endswith(" please "):
        return True
    if _REPORT.search(left):
        return False
    if (_FOREVER.search(sentence) or _PROJ_L.search(left)) and not _OTHERS.search(left.removesuffix(" is ") + " "):
        return True
    clause = " " + left.rsplit(" , ", 1)[-1].lstrip()
    if TOLD_OF.match(right) or _INFO.search(clause):
        return False
    if _FINE.match(right) or _ASK.search(clause) and _ASK_TO.match(right):
        return True
    alone = _FILLERS.fullmatch(clause) and (_CLAUSE.match(right) or _ONLY.match(right))
    if alone and " i said " in clause or not _INFO.search(left) and (alone or _WORKER.match(right) and not (_STATED.search(clause) or _KNOWN.search(clause))):
        return not _OTHERS.search(clause)
    if _STATED.search(left) and not _SHOULD.search(left):
        return False
    if _SHOULD.search(left) or _PREP.search(left) or (_SPAWN.search(left) and _WORKER.search(right)):
        return not _OTHERS.search(left)
    if _ALL.search(left) or _ONLY.match(right):
        return not (_STATED.search(f"{clause}@{right.split(' , ')[0]} ") or _NAME_OF.search(left))
    return False


def product(left: str, right: str) -> bool:
    """He writes about a model that his own product calls, or about a thing of that name."""
    return bool(_PRODUCT.search(right) or _PRODUCT_LEFT.search(left) or _A.search(left) and _THING.match(right))


def others(clause: str) -> bool:
    """Somebody or something else is meant: "the app should ..."."""
    return bool(_OTHERS.search(clause))


def fine(right: str) -> bool:
    """"... @x is ok for that"."""
    return bool(_FINE.match(right))


def not_all(left: str, right: str) -> bool:
    """It need not be this model, or not for everything, so he wants the automatic choice: neither a ban nor "only"."""
    return bool(_NOT_ALL.search(left) or _NOT_NEEDED.match(right) or (_NEG.search(left) or _refused(left)) and _NOT_ALL_R.match(right))


def _refused(left: str) -> re.Match | None:
    """The order that a negation turns around: "dont change it to @x", "never build the page with @x"."""
    m = re.search(_NOT, left) and (_VERB.search(left) or _SPAWN.search(left) or _PREP.search(left) or _MAKE_IT.search(left))
    return m if m and NEGATED.search(left[:m.start()]) else None


def banned(left: str, right: str) -> bool:
    """He does not want this model. "Why dont you use @x", "i dont see @x" and "dont stop using @x" say something else."""
    no = _NEG.search(left) and not _NOT_THERE.search(left) or _refused(left)
    return bool(no and not KEEP.search(left) or _BANNED.match(right)) and not not_all(left, right)


def ban(left: str, right: str, asked: bool) -> str | None:
    """How far a ban, or a "not for everything", goes: "now", "never" (never, again, from now on), "thing" (he named what it is for) or
    "never thing". None when it is a question, a report, about his product or only "not"."""
    refused = _refused(left)
    if asked or product(left, right) or _REPORT.search(left) or _OTHERS.search(left) and not refused or _IF_NOT.search(left) or not (
            _BAN_WORD.search(left) or _BANNED.match(right) or left == " not " or not_all(left, right)):
        return None
    page = refused and refused.re is _PREP and not _NEG.search(left)  # "dont build the page with @x" is about the page
    ever, thing = _EVER.search(left + right), not _EVERYWHERE.search(left + right) and (tied(left, right) or page)
    return f"{'never' if ever else ''} {'thing' if thing else ''}".strip() or "now"


def tied(left: str, right: str) -> bool:
    """He named the thing that the model is for ("for the readme"), not the work as a whole ("for this", "for everything")."""
    return bool(_FOR_ONE.match(_THIS_WORK.sub("", right)) or _FOR_ONE_L.search(_THIS_WORK.sub("", left)))


def also(left: str, right: str, asked: bool) -> bool:
    """A mention with a part of the work but no verb of its own: "... and opus for the review"."""
    return not (asked or product(left, right) or TOLD_OF.search(right) or _STATED.search(left[-30:]))


def unclear(left: str, right: str, asked: bool) -> bool:
    """Neither an instruction by these rules nor plainly a question, a report or his product."""
    return not (asked and not _PROPOSES.search(left) or product(left, right) or TOLD_OF.search(right) or _INFO.search(left) or _REPORT.search(left) or _NOT_THERE.search(left)
                or not_all(left, right))


def scope_of(left: str, right: str, part: bool) -> str:
    """"project", "only", "turn", or "lead" for "@x only for the readme": here "only" makes it less, and only the lead can tell which agent that is."""
    whole = f"{left}@{right}"
    if _PROJ_R.search(right) or _PROJ_L.search(left) or (_ALWAYS.search(whole) and _PROJ_ALWAYS.search(whole)) or (_PROJ_IS.search(left) and (_FOREVER.search(whole) or _ALWAYS.search(whole))):
        return "project"
    if part or _FOREVER.search(whole) or _TODAY_R.match(right) or _TODAY_L.search(left):
        return "turn" if part else "only"
    if _LESS_OF_IT.match(right):
        return "lead"
    return "only" if not tied(left, right) and (_ONLY_L.search(left) or _ONLY_R.search(right)) else "turn"
