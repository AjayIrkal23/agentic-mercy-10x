"""shell_writes.py: the files that a shell command itself names as the ones it writes.

    files(command, cwd)     their paths, in the order of the steps

A command is read as its shell reads it: quotes, heredocs, `cd`, variables that the same command sets. Text that goes into a file is no command. It becomes a program
when a later step runs that file, and a program is followed to its own writing calls (`scripted_writes.py`). A name counts only when all of it stands in the command:
a pattern, a list from another program and an unknown variable are passed over. So this misses some files, and what it names is written.

What it knows: `cat`, `echo` and `printf` into a file, `tee`, `sed -i` and its like, a script on the command line, a patch, and `Set-Content`. Other programs write
their own output (a formatter, a generator, `git show`), what `ssh` or `docker` gets runs somewhere else, and a file that the command removes again is none.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path

LONGEST, MOST = 100_000, 40  # characters of a command; heredocs in it, and names in one step, that are looked at
UNKNOWN = "\1"  # stands for what only the shell will know
_HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*([\"']?)\\?([A-Za-z_][\w.-]*)\2")
_TOKEN = re.compile(r"\0(?P<body>\d+)\0|(?P<skip>(?<![^\s;&|(])\#[^\n]*|[^\S\n]+|\\\n|\d?>&\d?-?)|(?P<into>(?P<fd>(?<!\w)\d|&)?>{1,2}[|!]?)|(?P<fed><+)"
                    r"|(?P<end>&&|\|\|?&?|;+|&|\n|[()])|(?P<raw>\$?'[^']*')|(?P<quoted>\"(?:[^\"\\]|\\.)*\")|(?P<bare>\\.|[^\s'\"\\;&|()<>\0]+|.)", re.S)
_FILLED = re.compile(r"\\([\\\"$`\n])|\$(?:\{(\w+)\}|(\w+))|\$|`")
_BEFORE = re.compile(r"(?:sudo|env|export|time|nohup|command|exec|nice|ionice|timeout|stdbuf|systemd-run|uv|npx|bunx|run|(?:\S*/)?mercy-run|then|do|else|if|while|until|!|\{|-.*|\w+=.*|[\d.]+[smh]?)", re.S)


def _cut(text: str) -> tuple[str, list[str]]:
    """The command with a mark in place of each heredoc, and what stood in them. Only a text that ends is one."""
    bodies, at = [], 0
    for _ in range(MOST):
        m = _HEREDOC.search(text, at)
        if not m:
            break
        start = text.find("\n", m.end())
        end = re.compile("^" + ("\t*" if m[1] else "") + re.escape(m[3]) + "$", re.M).search(text, start + 1) if start >= 0 else None
        at = m.end()
        if end:
            mark = f"\0{len(bodies)}\0"
            bodies.append(text[start + 1:end.start()])
            text, at = text[:m.start()] + mark + text[m.end():start] + text[end.end():], m.start() + len(mark)
    return text, bodies


def _steps(command: str, known: dict) -> Iterator[tuple]:
    """(words, files its output goes into, its heredoc, the sign behind it) of every step. `known`: the variables so far."""
    text, bodies = _cut(command[:LONGEST].replace("\0", ""))
    words, into, fed, word, role = [], [], "", None, "word"

    def filled(m: re.Match) -> str:
        return m[1].strip("\n") if m[1] else known.get(m[2] or m[3], UNKNOWN)
    for m in _TOKEN.finditer(text + "\n"):
        kind = m.lastgroup
        if kind in ("raw", "quoted", "bare"):
            piece = m[0].lstrip("$")[1:-1] if kind == "raw" else m[0][1:-1] if kind == "quoted" else m[0]
            word = (word or "") + (piece if kind == "raw" else piece[1:] if kind == "bare" and piece[0] == "\\" else _FILLED.sub(filled, piece))
            continue
        if word is not None:
            if role != "skip":
                (into if role == "into" else words).append(word)
            word, role = None, "word"
        if kind == "into":
            role = "into" if m["fd"] in (None, "1", "&") else "skip"
        elif kind == "fed":  # `< file`
            role = "skip"
        elif kind == "body":
            fed = bodies[int(m["body"])]
        elif kind == "end":
            yield words, into, fed, m["end"]
            words, into, fed, role = [], [], "", "word"


def files(command: str, cwd: str) -> list[Path]:
    here, outer = Path(cwd or "."), []  # None: a folder that only the shell will know
    known, saved, out = {}, {}, {}  # variables; what was written into which file; the answer

    def at(name: str) -> "Path | None":
        if not name or re.search("[\0\1\ud800-\udfff]", name):  # not known, or no name of a file
            return None
        path = Path(os.path.expanduser(name))
        return path if path.is_absolute() else here and here / path

    def program(args: list[str], flag: str) -> str:
        """What an interpreter runs: the text behind its flag, a file that this command wrote, or its heredoc."""
        for i, arg in enumerate(args):
            if re.fullmatch(flag, arg):
                return "".join(args[i + 1:i + 2])
            if not arg.startswith("-"):
                return saved.get(at(arg), "")
        return fed
    for words, into, fed, sign in _steps(command, known):
        first = next((i for i, w in enumerate(words) if not _BEFORE.fullmatch(w)), len(words))
        if first == len(words):
            known.update((k, v if len(v) < 300 else UNKNOWN) for k, eq, v in (w.partition("=") for w in words) if eq)
        name, args = (words[first].rsplit("/", 1)[-1].lower(), words[first + 1:]) if first < len(words) else ("", [])
        plain, named = [a for a in args if not a.startswith("-")], []
        if name in ("cd", "pushd", "popd", "set-location"):
            here = at((plain or ["" if args or name == "popd" else "~"])[0])
        elif name in ("cat", "echo", "printf"):
            named = into
        elif name == "tee":
            named = plain
        elif name in ("sed", "perl", "ruby") and any(re.match(r"-[0-9a-zE]*i|--in-place", a) for a in args):
            named = [a for a in plain if os.path.isfile(at(a) or "")]
            named = named if len(named) < 3 else []  # one mechanical change in many files
        elif name in ("set-content", "add-content", "out-file"):
            named = [b for a, b in zip(args, args[1:]) if a.lower() in ("-path", "-literalpath", "-filepath")] or plain[:1]
        elif name == "patch" or name == "git" and "apply" in args[:3]:
            named = re.findall(r"^\+\+\+ (?:b/)?([^\t\n]+)", fed, re.M) if not re.search(r"--(?:check|stat|cached|dry-run)", " ".join(args)) else []
        elif name == "rm":
            gone = {at(a) for a in plain}
            out = {path: True for path in out if not gone & {path, *path.parents}}
        elif script := re.fullmatch(r"(python[\d.]*|py)|node|bun|deno|tsx", name):
            code = program(args, r"-\w*c" if script[1] else r"-e|-p|-pe|--eval|eval")
            if code:
                from lib import scripted_writes  # the parser takes a millisecond to load
                named = scripted_writes.python(code) if script[1] else scripted_writes.javascript(code)
        for path in filter(None, map(at, named[:MOST])):
            saved[path] = fed or " ".join(args)
            if os.path.isfile(path) or os.path.isdir(path.parent) or "mkdir" in command or "makedirs" in command:
                out[path] = True
        if sign == "(":
            outer.append(here)
        elif sign == ")" and outer:
            here = outer.pop()
    return [*out]


__all__ = ["files"]
