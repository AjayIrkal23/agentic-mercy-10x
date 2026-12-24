"""reached.py: what a step of a shell command reaches without naming it, for the settings gate.

    readings(command)        the line, and the line with the names that it sets itself replaced: `for f in *.py; do rm $f; done`, `F=settings.json; echo x > $F`
    words(args)              the words that are no options, and the same without what belongs to a redirect
    matches(path)            what the shell puts in place of a pattern: `rm *.py`, `rm ./disp*`
    find_takes(args, here)   what `find … -delete` or `find … -exec rm` can take out of the configuration folder: `find . -name "*.py" -delete`
    fed(steps, at, …)        the names that a step gets from another one: `ls *.py | xargs rm`, `rm $(ls *.py)`
    copied(head, args, …)    what `cp`, `mv`, `install`, `ln` and `rsync` write, also behind `-t`, and the folder itself that `ln -sfn` replaces
"""
from __future__ import annotations

import fnmatch
import glob
import itertools
import os
import re
from pathlib import Path

from lib import platform as plat
from lib.shell_steps import SHELL_WORDS

_PATTERN = re.compile(r"[*?\[]")
_TAKES = frozenset({"rm", "unlink", "shred", "truncate", "mv"})
_MOST = 2000  # matches of one pattern that are looked at

_PIECE = r"(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|()<>'\"])"
_WORD = re.compile(_PIECE + "+")
_SETS_OR_USES = re.compile(rf"\bfor\s+(?P<each>\w+)\s+in\s+(?P<list>[^;\n]+)|(?<![^\s;&|(])(?P<name>\w+)=(?P<value>\"?\$\([^()\n]*\)\"?|{_PIECE}*)|{_PIECE}+")
_NAME = re.compile(r"\$\{(\w+)\}|\$(\w+)")
_LONGEST, _ROOM = 4000, 20_000  # characters of one value, and of all that is put in
_LISTS = frozenset({"ls", "dir", "gci", "get-childitem", "git", "fd", "cat"})  # without a name of their own: everything here, or what nobody can tell
_SIEVES = frozenset("grep egrep fgrep rg sed awk sort head tail uniq tr cut tee read".split())  # pass on what the step before them says
_HANDS_ON = {how: re.compile(rx) for how, rx in {"args": r"\b(?:xargs|parallel)\b", "read": r"\b(?:read|mapfile|readarray)\b",
                                                 "file": r"\b(?:xargs|parallel)\s[^\n;|&]{0,200}?(?:\s-a\b|--arg-file\b|::::)|\b(?:xargs|parallel)\s+-a\b"}.items()}
_INTO = re.compile(r"-[A-Za-su-z]*t(.*)|--t[a-z-]*(?:=(.*))?", re.S)  # `-t hooks`, `-fthooks`, `--target-directory=hooks`


def filled_in(command: str) -> str:
    """Each use gets the value set last before it. What comes from outside of the line stays as it is, and so does what would make a long text of a short one."""
    known, room = {}, _ROOM

    def put(m) -> str:
        nonlocal room
        found = [m[0]]
        for name in [*dict.fromkeys(a or b for a, b in _NAME.findall(m[0]))][:4]:
            values, size = known.get(name) or ((), 0)
            if values and len(found) * (size + len(values) * len(m[0])) <= min(room, _LONGEST):
                found = [_NAME.sub(lambda n: value if name in n.groups() else n[0], word) for word in found for value in values]
        text = " ".join(found)
        room -= len(text) - len(m[0])
        return text

    def step(m) -> str:
        if not (m["each"] or m["name"]):
            return put(m)
        text = _WORD.sub(put, m["list"] or m["value"])
        value = text.replace('"', "").replace("'", "")[:_LONGEST]
        known[m["each"] or m["name"]] = [value] if "$(" in value else value.split(), len(value)
        return m[0][:len(m[0]) - len(m["list"] or m["value"])] + text
    return re.sub(r'"(\$\([^()"\n]*\))"', r"\1", _SETS_OR_USES.sub(step, command)) if "$" in command else command


def readings(command: str) -> list:
    """The line as it stands and filled in. Both are judged, so nothing that the first one shows gets lost."""
    return [*dict.fromkeys((command, filled_in(command)))]


def words(args: list) -> tuple:
    """(every word, the words of the program). `cp x hooks/ 2>/dev/null` ends in `hooks/`; a `'>'` in quotes is a name and no redirect, so a reader takes both."""
    marks = [k for k, a in enumerate(args) if a.startswith((">", "<", "&>"))]
    redirect = {j for k in marks for j in (k, k + 1, k - 1 if k and args[k - 1].isdigit() else k)}
    named = [(k, a.strip("`")) for k, a in enumerate(args) if not a.startswith("-")]  # rm `ls *.py`
    return [a for _, a in named], [a for k, a in named if k not in redirect]


def matches(path: str) -> list:
    """The files that `path` stands for when it is a pattern. One with a sign in more than three of its parts is left: reading it can take longer than the hook has."""
    if not 0 < sum(bool(_PATTERN.search(part)) for part in path.replace("\\", "/").split("/")) <= 3:
        return []
    return [*itertools.islice(glob.iglob(path), _MOST)]


def _there() -> list:
    """The configuration folder, what lies at its top and in `hooks/`, and the manifest of the installer: all that the gate can call protected, and little more."""
    home = plat.claude_dir()
    found = [home, home / "installer" / "manifest.json", *home.glob("*")]
    for folder, dirs, names in os.walk(home / "hooks"):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        found += [Path(folder, name) for name in (*dirs, *names)]
    return [str(path) for path in found if path.exists()]


def find_takes(args: list, here: str) -> list:
    """Judged by `-name`, `-type`, `-maxdepth` and `-empty`; any other test is read as one that everything passes, and so is a `!`. The tree is not walked as `find`
    walks it: only what the gate protects is asked whether it lies under a starting point."""
    pairs = [*zip(args, args[1:])]
    if not ("-delete" in args or any(a in ("-exec", "-execdir", "-ok", "-okdir") and os.path.basename(b) in _TAKES for a, b in pairs)):
        return []
    names = [] if {"!", "-not"} & set(args) else [b for a, b in pairs if a in ("-name", "-iname")]
    fold = str.lower if "-iname" in args or plat.FOLDS_CASE else str
    kind = next((b for a, b in pairs if a == "-type"), "")
    depth = next((int(b) for a, b in pairs if a == "-maxdepth" and b.isdigit()), 99)
    starts = itertools.dropwhile(lambda a: a in ("-H", "-L", "-P"), args)
    roots = [*itertools.takewhile(lambda a: not a.startswith(("-", "(", "!")), starts)] or ["."]
    there, found = [(one, os.path.realpath(one)) for one in _there()], []
    for word in roots:
        path = os.path.join(here, os.path.expanduser(word))
        for root in map(os.path.realpath, matches(path) or [path]):
            for one, real in there:
                if not (real == root and word != "." or real.startswith(os.path.join(root, ""))):  # `find .` leaves the folder it stands in
                    continue
                folder = os.path.isdir(one)
                if (kind == "f" and folder or kind == "d" and not folder or os.path.relpath(real, root).count(os.sep) >= depth
                        or names and not any(fnmatch.fnmatchcase(fold(os.path.basename(one)), fold(name)) for name in names)
                        or "-empty" in args and (os.listdir(one) if folder else os.path.getsize(one))):
                    continue
                found.append(one)
    return found


def handed_on(command: str) -> set:
    """How the line hands names from one step to another: "args" (`xargs`, `parallel`), "file" (they take the names out of a file), "read" (into a variable)."""
    return {how for how, rx in _HANDS_ON.items() if rx.search(command)}


def past_parallel(step: list) -> list:
    """`parallel -j 4 rm ::: *.py`, from the program on that it starts."""
    return step[next((k for k, word in enumerate(step) if os.path.basename(word).lower() in _TAKES | {"sed", "perl", "cp", "tee"}), 0):]


def _plain(step: list) -> list:
    return [*itertools.dropwhile(SHELL_WORDS.__contains__, step)]


def _name(step: list) -> str:
    return os.path.basename((_plain(step) or [""])[0]).lower()


def _sent_in(step: list) -> list:
    """The step whose output it reads: `done < <(ls *.py)`, `<<< "$(ls *.py)"`; for `< list.txt` a `cat`, whose output nobody knows."""
    rest = [*itertools.dropwhile(lambda word: not word.lstrip("(").startswith("<"), step)]
    if "<(" in rest:
        return [rest[rest.index("<(") + 1:]]
    text = " ".join(rest[1:])
    return [] if text in ("", "/dev/null") else [["cat"]] if rest[0] != "<<<" else [text[2:-1].split() if text.startswith("$(") else ["echo", *text.split()]]


def fed(steps: list, at: int, here: str, how: set) -> list:
    """The words of the steps that list the names; ``how``: `handed_on`. The `xargs` itself is gone by now, so its `rm` stands there bare. What a listing step prints is not
    worked out: `ls | grep -v x | xargs rm` counts as everything in the folder."""
    args, sources, pipes = steps[at][1:], [], []
    if any(a.endswith("$") for a in args):  # `rm $(ls *.py)`: the brackets make the listing a step of its own, behind this one
        sources += steps[at + 1:at + 2] + _sent_in(steps[at])
    if "args" in how or not words(args)[0]:
        if "file" in how:
            return ["*"]
        sources += _sent_in(steps[at])
        pipes = [] if _sent_in(steps[at]) else [at]
    if "read" in how and any("$" in a for a in args):
        near = range(at - 1, max(-1, at - 30), -1)
        sources += [sent for k in near if _name(steps[k]) in ("mapfile", "readarray") for sent in _sent_in(steps[k])]
        for loop in [k for k in near if _name(steps[k]) == "read"][:1]:
            sent = _sent_in(steps[loop]) + next((_sent_in(step) for step in steps[at + 1:at + 30] if _name(step) == "done"), [])
            sources += sent
            pipes += [] if sent else [loop]
    for end in pipes:
        for step in filter(None, map(_plain, reversed(steps[max(0, end - 9):end]))):
            sources += [step, *_sent_in(step)]
            if _name(step) not in _SIEVES or _sent_in(step):
                break
    found = []
    for name, *rest in filter(None, sources):
        name = os.path.basename(name).lower()
        if name == "find":
            found += find_takes([*rest, "-delete"], here)
        else:
            listed = words(rest)[0][name == "git":]  # `git ls-files`
            found += ["*"] if name == "cat" or name in _LISTS and not listed else listed
    return found


def copied(head: str, args: list, is_folder) -> list:
    """The last word, or a file in it when it is a folder; the same for the folder that `-t` names."""
    every, inner = words(args)
    lines = [(line[-1], line[:-1], is_folder(line[-1])) for line in (inner, every) if len(line) >= 2]
    if head == "ln" and len(inner) == 1:
        lines = [(".", inner, True)]  # `ln -sf /x/dispatch.py` puts it here
    if head in ("cp", "mv", "install", "ln"):
        named = [m[1] or m[2] or "".join(args[k + 1:k + 2]) for k, a in enumerate(args) if (m := _INTO.fullmatch(a))]
        lines += [(folder, [w for w in every if w != folder], True) for folder in named[-1:]]
    # the folder itself and no file in it: `ln -sfn x hooks` where `hooks` is a link, `cp -rT x hooks`
    itself = any(re.match(r"-[A-Za-z]*[nThF]|--no-[dt]" if head == "ln" else r"-[A-Za-z]*T|--no-t", a) for a in args)
    found = []
    for dest, sources, folder in lines:
        if not folder and not dest.endswith(("/", "\\")):
            found.append(dest)  # a file, or a link to one: `cp x notes` writes what it points to
            continue
        found += [dest.rstrip("/\\") + "/" + os.path.basename(w if head == "rsync" else w.rstrip("/\\")) for w in sources]  # `rsync x/ hooks`: what is in x
        found += [dest] if itself and not dest.endswith("/") else []
    return found
