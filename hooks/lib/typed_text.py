"""typed_text.py: what the owner typed himself, and what he only put in front of Claude.

split(text)      (typed, copied). Copied is a paste, a selection in the editor, the output of a command, a message of another agent, and a mail, chat, log or
                 ticket that stands in the line without marks
typed(text)      the first of the two, as he wrote it
asks_about(text) (his words, what he only asks about): a short copy has no marks and no shape
unquoted(text)   a text of Claude without the sentences it quotes from somewhere else

Only what he typed opens a gate. So in doubt a text is copied: that costs a question, the other mistake costs data. His own sentence in front of a copy
counts, and one behind it when it is clear where the copy ends. Prompts can hold megabytes, so everything here is linear.
"""
from __future__ import annotations

import re
from functools import lru_cache

# The blocks of Claude Code have names with a dash or an underscore, which prose and HTML do not. <command-...> is a slash command that he typed.
_BLOCK = re.compile(r"<(channel|[a-z]{2,20}(?:[-_][a-z]{1,20}){1,4})\b([^<>]{0,400})>")
_ID = re.compile(r'\bid="([^"]{1,80})"')
_FOREIGN = frozenset("ide_selection bash-stdout bash-stderr teammate-message channel".split())  # a text in there may hold the closing tag: the last one counts
_MANY = 50  # names without a closing tag; nobody types that

_HEAD = re.compile(
    r"\s*(?:(?:from|subject|sent|cc|reply-to)\s?:\s*\S|-{2,}\s*(?:original|forwarded) message|on .{6,80} wrote:\s*$"
    r"|(?:hi|hello|dear|hey|good (?:morning|afternoon|evening))\s+(?!(?:claude|opus|sonnet|haiku|fable|bro|there|buddy|man|dude|sir|again|yes|ok|please|now|so|and|just|i|the)\b)[\w.'-]{2,30}(?:\s+[\w.'-]{1,30}){0,2}\s*[,:]"
    r"|(?:ticket|incident)\s*#?\d+|(?:assignee|reporter|severity|steps to reproduce|acceptance criteria)\s*:)", re.I)
_END = re.compile(r"(?:^|[.!?,]\s{1,8}|\s{2,8})(?:(?:(?:best|kind|warm|with) ){0,2}(?:regards|wishes)|thanks (?:and|&) regards|(?:yours )?sincerely|sent from my)\b[^.!?\n]{0,40}[,.!]?\s*$", re.I)
_LINE = re.compile(  # of a chat or a log
    r"\s*(?:\[?\d{1,4}[./-]\d{1,2}[./-]\d{1,4},?[ T]+\d{1,2}[:.]\d{2}|\[?\d{1,2}:\d{2}(?::\d{2})?(?:\s?[apAP]\.?[mM]\.?)?\]?\s*[-–:]?\s*[\w .'+~()-]{2,40}:\s"
    r"|[\w .'-]{2,30}[,(\[]\s?\d{1,2}:\d{2}(?:\s?[apAP]\.?[mM]\.?)?[)\]]?\s*:|[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\s"
    r"|\[?(?:ERROR|WARN(?:ING)?|INFO|DEBUG|FATAL|TRACE)\b|(?:[A-Z]\w{0,60})?(?:Error|Exception|Warning):\s|at \S{1,200} ?\(|Traceback \(|npm (?:ERR!|WARN|error))")
_LOOK_AT = re.compile(  # "look at this mail and tell me what he wants", then the mail
    r"\b(?:look|see|check|read|reading|here|this is|got|received|find|below|answer|reply)\b[^.\n]{0,30}\b(?:e?-?mail|message|msg|chat|ticket|whatsapp|reply)\b[^.\n]{0,60}(?::|\n)"
    r"|\b(?:e?-?mail|message|msg|chat|ticket|whatsapp|reply)\s*:", re.I)
_SAYS = re.compile(r"\b(?:client|customer|manager|boss|support|he|she|they)\s+(?:said|says|sent|wrote|replied|mailed|told me)\b[^.:\n]{0,40}:", re.I)
INTRO_WORDS, INTRO_CHARS = 25, 300


def _marked(text: str) -> tuple[str, list[str]]:
    """Without the blocks that Claude Code puts around text he did not type. A paste has the same random id in both tags, so a closing tag that somebody wrote
    into the pasted text ends nothing, and a paste without its own closing tag reaches to the end."""
    typed, copied, start, at, unclosed = [], [], 0, 0, set()
    while m := _BLOCK.search(text, at):
        name, at = m[1], m.end()
        if name.startswith("command-") or name in unclosed:
            continue
        if name == "pasted_content":
            its_id = _ID.search(m[2])
            end = text.find(f'</pasted_content id="{its_id[1]}"', at) if its_id else text.rfind("</pasted_content>", at)
        else:
            end = text.rfind(f"</{name}>", at) if name in _FOREIGN else text.find(f"</{name}>", at)
        if end < 0:
            unclosed.add(name)
            if name not in ("pasted_content", "system-reminder", "task-notification") and name not in _FOREIGN and len(unclosed) < _MANY:
                continue
            end = len(text)
        typed.append(text[start:m.start()])
        copied.append(text[at:end])
        start = at = text.find(">", end) + 1 or len(text)
    return " ".join([*typed, text[start:]]), copied


def _unmarked(text: str) -> tuple[str, list[str]]:
    """Without a mail, chat, log or ticket that he copied into the line."""
    copied, told = [], _LOOK_AT.search(text, 0, INTRO_CHARS) or _SAYS.search(text)
    if told and text[told.end():].strip():
        lines = text[told.end():].split("\n")
        end = max((i for i, line in enumerate(lines) if _END.search(line)), default=len(lines))
        behind = _behind(lines, end)
        return "\n".join([text[:told.end()], *lines[behind:]]), ["\n".join(lines[:behind])]
    lines, own, i = text.split("\n"), [], 0
    signed = max((i for i, line in enumerate(lines) if _END.search(line)), default=-1)
    while i < len(lines):
        until = i
        if _HEAD.match(lines[i]):
            until = _behind(lines, signed if signed >= i else len(lines))
        elif _LINE.match(lines[i]):
            until = next((j for j in range(i + 1, len(lines)) if not lines[j].strip()), len(lines))
        elif lines[i].lstrip().startswith(">"):
            until = i + 1
        elif i <= signed and (i or len(lines[i].split()) > INTRO_WORDS or signed == 0):  # a mail without its greeting: only a short first line is his
            until = _behind(lines, signed)
        if until > i:
            copied.append("\n".join(lines[i:until]))
            i = until
        else:
            own.append(lines[i])
            i += 1
    return "\n".join(own), copied


def _behind(lines: list[str], end: int) -> int:
    """The first line behind a signature: his name and number belong to it, up to an empty line."""
    return next((i for i in range(end + 1, min(end + 6, len(lines))) if not lines[i].strip()), len(lines) if end + 6 > len(lines) else end + 6)


@lru_cache(maxsize=16)  # the prompt hook and every gate ask about the same messages
def split(text: str) -> tuple[str, str]:
    typed, marked = _marked((text or "").replace("\r\n", "\n").replace("\r", "\n"))
    typed, unmarked = _unmarked(typed)
    return typed, "\n".join([*marked, *unmarked])


def typed(text: str) -> str:
    return split(text)[0]


_ASKS_ABOUT = re.compile(  # a question about a text, or a request to read one; "why is it slow" asks about a state
    r"\W*(?:(?:hey|hi|ok|okay|bro|please|pls|and|so|now|can you|could you|just|claude)\b[\s,]*){0,4}(?:what(?:'?s)?|who|whose|which|is (?:this|that|it)|are (?:these|those)|does (?:this|that|it)|do (?:i|we) need (?:this|that|it)"
    r"|check (?:what|who|whether|if|this|that|these)|explain|review|compare|summari[sz]e|translate|read|look at|see (?:this|what|if)|tell me|analy[sz]e|reply|answer)\b", re.I)
_SPEAKER = re.compile(r"\s*[A-Za-z][\w.'-]{0,20}(?: [A-Z][\w.'-]{0,20}){0,2}\s*:\s")


def asks_about(text: str) -> tuple[str, str]:
    """(what counts, what does not) of the words he typed, for a change without an undo. Claude Code marks no copy of one or two short lines, so what stands
    behind "what does he want", on a later line or behind a colon, may be a copy. When the question comes last, it is the lines with a speaker."""
    lines = typed(text).split("\n")
    asking = next((i for i, line in enumerate(lines) if _ASKS_ABOUT.match(line)), None)
    if asking is None:
        return "\n".join(lines), ""
    first = next(i for i, line in enumerate(lines) if line.strip())
    if asking == first:
        head, colon, behind = lines[asking].partition(":")
        return head, "\n".join([behind, *lines[asking + 1:]])
    return "\n".join(line for line in lines if not _SPEAKER.match(line)), "\n".join(line for line in lines if _SPEAKER.match(line))


_QUOTED = re.compile(r"(?s:```.*?(?:```|\Z))|[\"“”]([^\"“”\n]{1,600})[\"“”]|(?<![\w’'])[‘']([^’'\n]{1,400})[’'](?!\w)|`([^`\n]{1,400})`|^[ \t]*>.*$"
                     r"|\b(?:says|said|reads|states|writes|wrote|asks|holds|contains)\b[^.:\n]{0,30}:[^.?!\n]*[.?!]?", re.M)


def unquoted(text: str) -> str:
    """A question that Claude quotes from a file is not its offer. Names and commands in quotes stay."""
    def cut(m: re.Match) -> str:
        said = next((g for g in m.groups() if g), "")
        return " " if not said or "?" in said or not m[3] and len(said.split()) > 3 else m.group()
    return _QUOTED.sub(cut, text or "")


__all__ = ["split", "typed", "unquoted", "asks_about"]
