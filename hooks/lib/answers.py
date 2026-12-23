"""answers.py: which of Claude's points he answered with what.

He answers several points at once: "1 yes 2 no", "2 no rest yes", or he sends lines of Claude back with his answer behind them ("Restart the worker? - yess").
Read as one text, the first word counted for all of them.

    pairs(text, claude)       ([(his answer, the point)], what he wrote beside them), "" for a point he left open. ``claude``: the message he answers
    sent_back(text, claude)   (his own part, what he had copied from it)
"""
from __future__ import annotations

import re

_POINT = re.compile(r"[ \t>*•_#-]{0,8}(\d{1,2})[.):][*_]*[ \t]+(?=\S)")
_NUMBERS = r"\d{1,2}(?:\s*(?:,|&|\+|and|/)\s*\d{1,2})*"
_SAYS = (r"(?:yes+|ya+|yeah|yep|yup|ok(?:ay)?|sure|no+|nope|nah|not (?:now|yet)|do(?: ?n['’]?t| ?not| it| this| that| so)?|dnt|never|avoid|cancel|hold(?: on)?|stop|skip|keep|leave|go(?: ahead)?|later|approved?|fine|agreed?"
         r"|confirmed?|wait|tomorrow|next week|ask me|once i|after my|haa?n|nahi+n?|nhi|mat|ruko)")
_SHORT = re.compile(rf"(?<![\w.,:/-])(?P<n>{_NUMBERS})\s{{0,3}}[.):=-]?\s{{0,3}}(?P<his>(?:both |all )?{_SAYS}\b[^\d\n;]{{0,120}})", re.I)
_BEFORE = re.compile(rf"\b(?P<his>{_SAYS}) (?:to |for |with )(?:point |number |no\.? )?(?P<n>{_NUMBERS})(?![\w.%])", re.I)
_REST = re.compile(rf"\b(?:the )?(?:rest|others?|remaining)(?: (?:all|is|are))? (?P<his>{_SAYS})\b|\b(?P<his2>{_SAYS}) (?:to |for )(?:all )?(?:the )?(?:rest|others?|remaining)\b", re.I)
_ONLY = re.compile(rf"^\W*(?:yes+,? )?(?:only|just) (?:point |number )?(?P<n>{_NUMBERS})\W*$", re.I)
_SENT_BACK = re.compile(r"(?P<item>[^\n]*[\w.?!:)\]`*\"'])[ \t]{1,3}[-–—]{1,2}[ \t]{0,3}(?P<his>[A-Za-z][^\n]{0,300})")
MIN_WORDS = 4  # of a line he sent back
MAX = 40_000


def sent_back(text: str, claude: str) -> tuple[str, str]:
    """(his own part, the sentences of Claude's last message that he sent back): one of the things it had offered. Eight words or more, else it is chance; five behind another one."""
    before = " ".join(re.findall(r"\w+", claude.lower()))
    own, back, last = [], [], None
    for sentence in re.split(r"(?<=[.?!\n])\s+", text[:MAX // 2]) if before else ():
        words = re.findall(r"\w+", sentence.lower())
        last = back if len(words) > (4 if last is back else 7) and " ".join(words) in before else own
        last.append(sentence)
    return ("\n".join(own), "\n".join(back)) if back else (text, "")


def _points(claude: str) -> dict[int, str]:
    """The numbered points of a text, each with the lines that belong to it."""
    found: dict[int, str] = {}
    now = 0
    for line in claude[-MAX:].split("\n"):
        start = _POINT.match(line)
        if start:
            now = int(start[1])
            found[now] = line[start.end():]
        elif not line.strip():
            now = 0
        elif now:
            found[now] += " " + line.strip()
    return {n: re.sub(r"[*_]{2}", "", text)[:1500] for n, text in found.items()}


def pairs(text: str, claude: str) -> tuple[list[tuple[str, str]], str]:
    text = text[:MAX]
    found, rest = [], []
    for line in text.split("\n"):
        back = _SENT_BACK.fullmatch(line.strip())
        if back and len(back["item"].split()) >= MIN_WORDS:
            found.append((back["his"].strip(), _POINT.sub("", back["item"], count=1).strip()))
        else:
            rest.append(line)
    if found:
        return found, "\n".join(rest)
    points = _points(claude)
    if not points:
        return [], text
    said, spans = {}, []
    for m in [*_SHORT.finditer(text), *_BEFORE.finditer(text)]:
        numbers = [int(n) for n in re.findall(r"\d+", m["n"])]
        if all(n in points for n in numbers) and not any(n in said for n in numbers):
            said.update(dict.fromkeys(numbers, m["his"].strip()))
            spans.append(m.span())
    only = _ONLY.match(text)
    if only and all(int(n) in points for n in re.findall(r"\d+", only["n"])):
        chosen = {int(n) for n in re.findall(r"\d+", only["n"])}
        return [("yes" if n in chosen else "no", item) for n, item in points.items()], ""
    others = _REST.search(text) if said else None
    if others:
        said.update({n: others["his"] or others["his2"] for n in points if n not in said})
        spans.append(others.span())
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + " " + text[end:]
    return [(said.get(n, ""), item) for n, item in points.items()] if said else [], text


__all__ = ["pairs", "sent_back"]
