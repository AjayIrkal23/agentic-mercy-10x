"""prompt_text.py: which words of a prompt are the owner's own, in normal spelling.

is_machine_text(text)  a notification, a hand-back, another session or a plugin wrote it, not a person
fix_spelling(text)     his stable misspellings, whole words only ("parllel", "frotnend", "delte")
own_words(text)        what he typed (`typed_text.py`: no paste, mail, chat or log) in lower case, spelling fixed, without quotes, code,
                       paths and links, and without Claude's own lines and questions that he pastes back with an answer behind
                       them (the answer stays). Punctuation and line breaks stay
plain(own)             own_words without his emphasis ("properly", "end to end", "very")
clauses(own)           the clauses, each with True when it is part of a question
moves(text)            does it go on with the running task, add to it, or start a new one

Prompts can hold a pasted log of megabytes, so no pattern here restarts inside a long run of characters.
"""
from __future__ import annotations

import re
from functools import lru_cache

from lib.typed_text import typed

_MACHINE = ("<task-notification>", "<local-command-", "<bash-", "[Request interrupted", "<teammate-message", "<webhook-payload",
            "<cross-session-message", "<agent-message from=", "[Subagent hand-back]", "Another Claude session sent a message",
            "The mercy plugin sent a message", "Session restored automatically after a", "Background task stopped by the user",
            "Your claude.ai usage limit has reset. Continue",
            "mercy auto-resume:", "He pressed a button of mercy:")  # what the mod sends reaches a hook without the frame "The mercy plugin ..."
_REMINDER = re.compile(r"\A(?:\s*<system-reminder\b[^>]*>)+")
# A hand-back marker that opens a line or follows a closing tag near the start; a person quoting it mid-line stays a person.
_MARKER = re.compile(r"(?:\A|\n|>)\s*(?:\[Subagent hand-back\]|<agent-message from=|Another Claude session sent a message)")


def is_machine_text(text: str) -> bool:
    head = (text or "").lstrip()[:4000]
    if head.startswith(_MACHINE):
        return True
    body = _REMINDER.sub("", head, count=1).lstrip()
    return body.startswith(_MACHINE) or bool(_MARKER.search(body[:400]))


# --- spelling ------------------------------------------------------------------------------------------------------ #
# Words the prompt hook looks for. A typed word becomes one of them when its letters are only swapped, or when exactly
# one letter is missing or too many. _REAL holds the English words that such a step would change by mistake.
_VOCAB = """production deploy deployment release publish restart migrate migration migrations database backfill delete remove
 record records entries account accounts payment payments billing invoice withdrawal refund salary wallet subscription password permission
 permissions authentication access customer customers application android frontend backend server servers setting settings container domain
 install implement implementation properly currently parallel commit status everything everywhere something anything nothing because available
 dashboard section component design professional beautiful responsive screenshot navbar picture image images video videos animation voice
 thumbnail generate generated narration audit complete completely missing module modules function working loading showing coming correct
 performance issue problem please change changes update separate research compare transcript subtitle feature structure""".split()
_FIXED = {w: k for k, ws in {
    "sonnet": "somnet", "want": "wnat awnt", "have": "ahve", "what": "waht", "with": "wiht", "this": "thsi tihs", "push": "psuh",
    "please": "pls plz plss", "yes": "yess yesss yessss", "commit": "comit", "looks": "lookss loks", "ugly": "uglyy", "not": "nto",
    "continue": "continu contiue contineu",
    "login": "loign logn", "sign in": "signin", "prod": "prd", "don't": "dont donot dnt", "doesn't": "doesnt", "isn't": "isnt",
    "won't": "wont", "can't": "cant", "didn't": "didnt dint", "shouldn't": "shouldnt", "wouldn't": "wouldnt",
}.items() for w in ws.split()}
_REAL = frozenset("""asleep backed cases combing compete deign deigns deplete elapse fronted impression impressions instal lading misusing notching
 notices noting pease pleas searcher serve serves settling sever severs signed singed sowing starter stats statues teenager testing""".split())
_ENDINGS = ("s", "d", "r", "ed", "es", "er", "ing", "ment", "ly", "al")
_KNOWN = frozenset(_VOCAB)
_NEAR = {w[:i] + w[i + 1:]: w for w in reversed(_VOCAB) for i in range(1, len(w))}  # one letter missing, never the first
_NEAR.update({"".join(sorted(w)): w for w in reversed(_VOCAB)})                     # letters swapped


def _spell(m: re.Match) -> str:
    w = m.group(0)
    if w in _FIXED:
        return _FIXED[w]
    if len(w) < 5 or w in _KNOWN or w in _REAL:
        return w
    near = _NEAR.get("".join(sorted(w))) or _NEAR.get(w)
    if near:
        return near
    if len(w) > 6:  # the last letter of "deploys" or "migrated" is no slip
        return next((s for i in range(1, len(w) - w.endswith(_ENDINGS)) if (s := w[:i] + w[i + 1:]) in _KNOWN), w)
    return w


def fix_spelling(text: str) -> str:
    return re.sub(r"(?<![a-z])[a-z]{3,16}(?![a-z])", _spell, text.replace("’", "'").lower())


# --- his own words ------------------------------------------------------------------------------------------------- #
_BLOCKS = re.compile(
    r"```.*?(?:```|\Z)|`[^`\n]*`"
    r"|\[(?:pasted text|image|attached)\b[^\]\n]{0,200}\]|[\"“”][^\"“”\n]{0,400}[\"“”]|(?<![\w’'])[‘'][^’'\n]{1,200}[’'](?!\w)", re.S | re.I)
_LINKS = re.compile(
    r"(?<!\w)\w{2,12}://\S+|(?<!\S)@\S+|(?<![\w.+-])[\w.+-]{1,64}@\w[\w.-]*|(?<![\w/\\])(?:[~.]|[A-Za-z]:)?(?:[\\/][\w.@$%+~-]+){2,}[\\/]?"
    r"|(?<!\S)\S{1,200}\.(?:md|tsx?|jsx?|py|json|csv|xlsx?|pdf|png|jpe?g|mp4|sql|ya?ml)\b", re.I)
# What he does not type: Claude's dashes, bullets and arrows, terminal frames, commands, tables, headings, hanging indents.
_COPIED = re.compile(r"[—–→←⇒•●❯⎿│┃├└─✻⏺▎◆✓✔✗✅❌⚠]|\*\*|^\s*(?:[>#|$]|\[\d|(?:npm|npx|pnpm|curl) )")
_INDENTED = re.compile(r"^(?: {2,}|\t)\S")
_ANSWER = re.compile(r"[.?!:)\]]\s{0,3}-{1,2}\s{0,3}(?=\w)")      # "... I recommend yes. - yess do it"
# A copied line that ends in his lower-case words, or in a sentence without a full stop behind others that have one. Of 11,517 marked lines of Claude 94 end like
# that, and one of them would have been an order.
_HIS_TAIL = re.compile(r"[.?!:)]\s+(?=[a-z][^A-Z]*$)|[.?!]\s+(?=[A-Z][^.?!:]*$)")
_CLAUDE = re.compile(r"\b(?:may i|shall i|i(?:'d| would)? recommend|(?:needs?|waits? for|waiting (?:for|on)) your (?:yes|word|ok|answers?|go)|say the word)\b")
_SENTENCES = re.compile(r"(?<=[?!\n])|(?<=\.)(?=\s)")


def _own_line(line: str, beside_copied: bool) -> str:
    parts = _ANSWER.split(line)
    if len(parts) > 1 and len(parts[0].split()) > 4:
        return parts[1] if len(parts) == 2 else " . ".join(p for p in parts[1:] if len(p.split()) <= 12)
    if not _COPIED.search(line) and not (beside_copied and _INDENTED.match(line)):
        return line
    tail = _HIS_TAIL.split(line[-2000:])
    return tail[-1] if len(tail) > 1 and not _COPIED.search(tail[-1]) else ""


@lru_cache(maxsize=8)  # the hook, the model intent and the gates ask about the same prompt
def own_words(text: str) -> str:
    text = _LINKS.sub(" ", _BLOCKS.sub(" ", typed(text)))
    # his long prompts wrap with a hanging indent, so an indent alone does not make a line Claude's
    copied = bool(_COPIED.search(text))
    text = fix_spelling("\n".join(_own_line(line, copied) for line in text.split("\n")))
    text = "".join(s for s in _SENTENCES.split(text) if not _CLAUDE.search(s))
    return re.sub(r"[^\S\n]+", " ", text).strip()


# He uses these for "do it well". In 6,879 prompts they said nothing about the size or the risk of the work.
_EMPHASIS = re.compile(r"\b(?:end[- ]to[- ]end|proper(?:ly)?|very|really|fully|completely|perfectly|carefully|extremely|super|seriously|(?:in )?detail(?:ed(?:ly)?)?"
                       r"|robust(?:ly)?|smartly|each and every(?: single)?(?: thing)?|hope (?:it is|it's|i am|that is) clear(?: to you)?)\b ?")


def plain(own: str) -> str:
    """own_words(text) without his emphasis."""
    return re.sub(r"[^\S\n]+", " ", _EMPHASIS.sub("", own)).strip()


_SPLIT = re.compile(r"[,;]|\b(?:and then|and also|but|because|then|also|so|instead)\b")
_ASKS = re.compile(r"^\W*(?:(?:and|so|but|ok|bro|hey|also|now|wait) )*(?:why|who|whom|when|where|which|(?:what|how|where)(?! (?:i|you|we)\b)|is|are|was|were|did|does|do (?:we|i|you)|am i|has"
                   r"|have (?:you|we|they)|should (?:i|we|it)|if|whether|can (?:i|we|it))\b")
_POLITE = re.compile(r"(?<!why )(?<!when )(?<!what )(?<!how )(?<!where )\b(?:can|could|would|will) you\b|\bplease\b|\bi want\b|\bmake sure\b")

_TAG = re.compile(r"[\s,]+(?:ok|okay|right|bro|got it|clear) ?\?\s*$")
_TELLS = re.compile(r"\W*(?:(?:and|so|but|ok|bro) )*(?:i|we|you|it|he|she|they|this|that|there|the)\b")


def _is_question(sentence: str) -> bool:
    """"fix the refund ok ?" is an order, "it runs on dev right ?" is a question."""
    if not sentence.rstrip().endswith("?") or _POLITE.search(sentence):
        return False
    said = _TAG.sub("", sentence)
    return said == sentence or bool(_TELLS.match(_SPLIT.split(said)[-1]))


def clauses(text: str) -> list[tuple[str, bool]]:
    """The clauses of his own words. A question that politely asks for work ("can you delete ...?") is not a question."""
    out = []
    for sentence in _SENTENCES.split(text):
        question = _is_question(sentence)
        for part in _SPLIT.split(sentence):
            part = part.strip(" .:\n-?!")
            if part:
                out.append((part, question or bool(_ASKS.search(part)) and not _POLITE.search(part)))
    return out


# --- the running task ------------------------------------------------------------------------------------------------ #
FOLLOW_UP_WORDS = 12
_GO_AHEAD = re.compile(
    r"(?:(?:yes|ya|yea|yeah|yep|yup|ok|oke|okay|k|sure|go|goo+|ahead|continue|proceed|carry|on|do|it|start|next|done|fine|correct|right|please|keep|going"
    r"|resume|finish|approved?|now|bro|and|the|all|perfect|good|great|thanks|let|lets|from|where|you|left|off|stopped|retry|again|try|hey+|hi+|hello)\b\W*)+")
_ABOUT_IT = re.compile(
    r"\b(?:still|again|same (?:issue|problem|error|thing)|not (?:fixed|working|done|right)|(?:didn't|doesn't|isn't) (?:work|fix\w*)|status|how long|progress"
    r"|what happened|whats happening|is it (?:done|working|running)|how much (?:time|left|more))\b")
_JOINS = re.compile(r"^\W*(?:and|also|plus|then|now also|even|same|still|again|or|but|yes|yeah|ok|okay|no|continue|resume)\b")


def moves(text: str) -> str:
    """What a prompt does to the task that is running: "" nothing (a go-ahead, a status question, "still not fixed", only questions, no words of
    his own), "more" it belongs to it (a few words, or it opens with "also"), "new" it starts another one. The one definition: a model that he
    names for a task and the critical mark both last as long as the task."""
    own = plain(own_words(text))
    few = len(own.split()) <= FOLLOW_UP_WORDS
    if not own or (len(own) < 300 and _GO_AHEAD.fullmatch(own)) or (few and _ABOUT_IT.search(own)) or all(asked for _, asked in clauses(own)):
        return ""
    return "more" if few or _JOINS.search(own) else "new"
