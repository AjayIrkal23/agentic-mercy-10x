"""shell_steps.py: the steps of a command line, each from the program it starts: `sudo -S -p "" timeout 30 docker exec -i db psql -c ...` -> `psql -c ...`.

A step is then looked at from its beginning, so a word in a text is no command and the time grows with the text. Keep it that way in whoever uses this:
`match` on a step, never `search` with an open repetition.
"""
from __future__ import annotations

import re

PATH = r"(?:[\w.~$/-]{0,200}/)?(?:(?:npx|bunx|pnpx)\s+(?:-\S+\s+)*)?"  # what may stand before the name of a program
_WRAPPER = re.compile(  # `sudo -S -p "" -u root`, `env A=b`, `timeout 30`, `xargs -r`, `docker exec -i db`, `then`: what runs comes after it
    r"\s*(?:(?:sudo|doas)(?:\s+(?:-[ugpCTRD]\s+\S+|-\S+|\w+=\S*))*|env(?:\s+(?:-\S+|\w+=\S*))*|\w+=\S*|nohup|exec|command|time|setsid|nice(?:\s+-n\s*\S+|\s+-\d+)?"
    r"|ionice(?:\s+-\S+(?:\s+\d)?)*|timeout(?:\s+-\S+)*\s+[\d.]+\w?|xargs(?:\s+-(?:[nPIL]\s*\S+|\S+))*|docker(?:\s+compose(?:\s+-\S+\s+\S+)*)?\s+exec(?:\s+(?:-[euw]\s+\S+|-\S+))*\s+[\w.$-]+"
    r"|(?:k3s|microk8s)(?=\s+kubectl)|then|do|else|if|while|until|!|[{(])(?=\s)\s*")


def segments(text: str) -> list[str]:
    """What stands between `&&`, `;`, `|` and the like, wrappers included."""
    return re.split(r"&&|\|\||[;|\n]|(?<!>)&(?!>)|\$\(|`", text)


def steps(text: str):
    for step in segments(text):
        for _ in range(6):
            wrapper = _WRAPPER.match(step)
            if not wrapper:
                break
            step = step[wrapper.end():]
        if step.strip():
            yield step.strip()


_QUOTED = re.compile(r"\\.|'[^']*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`|(?<![^\s;&|()])#[^\n]*|[()'\"`]", re.S)
_SEPARATOR = re.compile(r"&&|\|\||[;\n|&]")
_GOES_ON = ("&&", "||", "|")
_OPENS, _CLOSES = frozenset("if while until for select case".split()), frozenset("fi done esac".split())
_IN_FRONT = frozenset("then do else elif ! time {".split())


def _flat(text: str) -> str:
    """The line with quotes, brackets and comments blanked out, every character in its place; "" when a quote or a bracket does not close."""
    out, depth, at = [], 0, 0
    for m in _QUOTED.finditer(text):
        word = m.group()
        out.append("x" * (m.start() - at) if depth else text[at:m.start()])
        depth += (word == "(") - (word == ")")
        if depth < 0 or word in ("'", '"', "`") or word[0] == '"' and word.count("(") != word.count(")"):  # `"$(echo "a; b")"`
            return ""
        out.append((" " if word[0] == "#" and not depth else "x") * len(word))
        at = m.end()
    return "" if depth else "".join(out) + text[at:]


def statement_ends(text: str) -> set[int]:
    """The `;` and line ends at which a statement of the line itself is over: not in quotes, brackets, `if`, loops, `{ }` or a function, and not right behind `&&`, `||` or
    `|`. What stands behind such a place runs whatever came before it. Nothing when the line cannot be read for certain."""
    ends, depth, at, last = set(), 0, 0, ""
    flat = _flat(text)
    for m in _SEPARATOR.finditer(flat):
        words, at = flat[at:m.start()].split(), m.end()
        depth += words.count("{") - words.count("}")
        first = next((w for w in words if w not in _IN_FRONT), "")
        depth += (first in _OPENS) - (first in _CLOSES)
        if depth < 0:
            return set()
        if not words and last in _GOES_ON:
            continue  # `a && # why` and the command on the next line
        last = m.group()
        if last in ";\n" and not depth:
            ends.add(m.start())
    return ends


__all__ = ["PATH", "segments", "steps", "statement_ends"]
