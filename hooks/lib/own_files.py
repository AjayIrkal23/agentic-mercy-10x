"""own_files.py: an agent may delete what it made itself. Asked by dangerous-bash-gate.py before a local `rm`; write-gate.py and the same gate note what is made.

  without_own(payload, command, text, known)  the command as the gate has to judge it: each `rm` that takes only the agent's own things, or makes room for a new one, is blanked
  note_command(payload, command, text, known) what `mkdir`, `cp`, `ln`, `git worktree add` and `--outDir` are about to make, and what is gone or moved after this command
  note(payload, paths)                        the same for the files of a Write

"Made itself" is proven, never guessed: nothing stood at that place when a call of this same agent was about to make it, and that call came back without an error. The highest
folder that was missing counts, with all below it, for a day and until it is removed. It does not count when another agent made something in it, when a `mv` brought something in,
or when it is a repository of its own. A step that cannot be read for certain (a variable that is not known, a loop, a bracket, a link that leads out) is judged as before.
"""
from __future__ import annotations

import os
import re
import shlex
import time

from lib import gate_state, shell_steps
from lib import platform as plat

KEPT, DAY = 3000, 86400
TEMP = ("/tmp/", "/var/tmp/", "/private/tmp/", "/private/var/folders/", "/var/folders/")
_BRINGS_IN = re.compile(r"(?<![\w.-])(?:mv|rename|mount|sshfs|bindfs)(?![\w.-])|--(?:remove-source-files|move)\b")
MATTERS = re.compile(rf"(?<![\w.-])(?:mkdir|cp|ln|worktree|rm|rmdir|--outDir)(?![\w.-])|{_BRINGS_IN.pattern}")
_MAY_LINK = re.compile(r"(?<![\w.-])(?:ln|cp|rsync|tar|unzip|git|npm|pnpm|yarn|bun)(?![\w.-])")  # `ln -sfn src own; rm -rf own/` empties src
_ELSEWHERE = re.compile(r"(?<![\w.-])(?:eval|source|pushd|popd|function|\.(?=\s)|(?:for|while|until|select|case)(?=[\s\S]*?(?<![\w.-])cd\s))(?![\w-])")  # after it the folder is not certain
_CD = re.compile(r"(?<![\w./-])cd(?![\w./-])")
_UNSURE = re.compile(r"[$`(){}!\\<>|&;\"'\n]|^~[^/]|^-")
_VARIABLE = re.compile(r"\$\{(\w+)\}|\$(\w+)")
_REDIRECT = re.compile(r"(?<!\S)\d*&?>>?\s*&?\S+|(?<!\S)<\s*\S+")
_RM_OPTION = re.compile(r"-[rRfvdI]+|--(?:recursive|force|verbose|dir|one-file-system)?")
_PATTERN = re.compile(r"[*?\[]")


def _in(path: str, folder: str) -> bool:
    return f"{path}/".startswith(f"{folder}/")


def _at(word: str, folder: str) -> str:
    """The path of a word in a folder, "" when it is not certain."""
    if not word or _UNSURE.search(word):
        return ""
    word = os.path.expanduser(word)
    if not os.path.isabs(word):
        if not folder:
            return ""
        word = os.path.join(folder, word)
    path = os.path.normpath(word)
    return path if ".." not in word or path == os.path.realpath(word) else ""  # behind a link `..` is another folder than it looks


def _steps(text: str, known: dict, cwd: str):
    """(start, end, words, the folders it may run in) of every step of the line itself; a folder that is not certain is ""."""
    flat = shell_steps._flat(text)
    folders, left, at, made, lost, either = {cwd}, set(), 0, [], _ELSEWHERE.search(flat), False
    for m in [*shell_steps._SEPARATOR.finditer(flat), None] if flat else ():
        if lost and at > lost.start():
            folders, left = {""}, set()
        end, joint = (m.start(), m.group()) if m else (len(text), "")
        try:
            words = shlex.split(_VARIABLE.sub(lambda v: known.get(v[1] or v[2], v[0]), _REDIRECT.sub(" ", text[at:end])), comments=True)
        except ValueError:
            words = []
        if words:
            yield at, end, words, frozenset(folders)
        if words[:1] == ["cd"]:
            to = [_at(words[1], f) for f in folders] if len(words) == 2 else [""]
            left |= folders
            folders = {t if t and (os.path.isdir(t) or any(_in(t, p) for p in made)) else "" for t in to} | (left if either else set())
        elif _CD.search(flat[at:end]):  # `then cd src`, `{ cd src`
            folders, left = {""}, set()
        else:
            made += _made(words, folders)
        if joint != "&&":  # only behind `&&` it is certain that the `cd` worked
            folders, left = folders | left, set()
        either = joint == "||" or either and joint in ("&&", "|")  # `cd a || cd b && rm x`: the second `cd` may never run
        at = m.end() if m else end


def _made(words: list[str], folders) -> list[str]:
    """What a step is about to make, when its folder is certain."""
    if len(folders) != 1 or not words:
        return []
    (folder,), name, args = folders, words[0], [w for w in words[1:] if not w.startswith("-")]
    if name == "git" and "worktree" in args and "add" in args:
        rest = words[words.index("add") + 1:]
        new = [w for before, w in zip(["", *rest], rest) if not w.startswith("-") and before not in ("-b", "-B", "--reason")][:1]
        folder = _at(words[words.index("-C") + 1], folder) if "-C" in words[:words.index("worktree")] else folder
    elif "--outDir" in words[:-1]:  # `vite build --outDir ../proof`
        new = [words[words.index("--outDir") + 1]]
    else:
        new = args if name == "mkdir" else args[-1:] if name in ("cp", "ln") and len(args) > 1 and not {"-t", "-T"}.intersection(words) else []
    return [path for path in (_at(w, folder) for w in new) if path and not _PATTERN.search(path)]


def _notes(payload: dict) -> dict:
    """{path: [agent, call, when]}"""
    return {k: v for k, v in gate_state.load(str(payload.get("session_id") or ""), "own-files").items() if isinstance(v, list) and len(v) == 3}


def _update(payload: dict, change) -> None:
    plat.locked_update(gate_state.path(str(payload.get("session_id") or ""), "own-files"), change)


def note(payload: dict, paths: list[str], gone: list[str] = ()) -> None:
    """The highest folder of each path that does not stand there yet will come from this call. ``gone``: what the same command removes first."""
    who, call, new = str(payload.get("agent_id") or ""), str(payload.get("tool_use_id") or ""), {}

    def there(path):
        return os.path.lexists(path) and not any(_in(path, g) for g in gone)
    for path in paths:
        if not call or path.startswith(TEMP) or there(path):
            continue
        while not there(os.path.dirname(path)) and os.path.dirname(path) != path:
            path = os.path.dirname(path)
        new[path] = [who, call, int(time.time())]
    if new:
        _update(payload, lambda old: dict([*{k: v for k, v in old.items() if k not in new}.items(), *new.items()][-KEPT:]))


def note_command(payload: dict, _command: str, text: str, known: dict) -> None:
    """Before a command that will run."""
    new, gone, brought = [], [], []
    for _start, _end, words, folders in _steps(text, known, str(payload.get("cwd") or "")):
        new += _made(words, folders)
        moved = words[0] == "mv"
        if moved or words[0] in ("rm", "rmdir"):
            paths = [_at(w.rstrip("/"), f) for w in words[1:] if not w.startswith("-") for f in folders]
            gone += [os.path.dirname(p) + "/." if _PATTERN.search(p) else p for p in paths[:-1] + paths[-1:] * (not moved) if p]  # `own/*`: what is in it, not the folder
            brought += paths[-len(folders):] if moved else []
    if _BRINGS_IN.search(text) and not brought:
        brought = [""]  # by a way that is not read here
    if (gone or brought) and _notes(payload):  # a folder of that name is somebody else's from now on, and what somebody else made may lie in the other one
        _update(payload, lambda old: {k: v for k, v in old.items() if not any(_in(k, g.removesuffix("/.")) and k != g.removesuffix("/.") or k == g for g in gone)
                                      and all(b and not _in(b, k) for b in brought)})
    note(payload, new, [g for g in gone if not g.endswith("/.")])


def _is_own(path: str, notes: dict, payload: dict) -> bool:
    who = str(payload.get("agent_id") or "")
    top = max((k for k in notes if _in(path, k)), key=len, default="")
    if not top or notes[top][0] != who or time.time() - notes[top][2] > DAY or any(_in(k, path) and v[0] != who for k, v in notes.items()):
        return False
    if not _in(_real(path), _real(top)) or os.path.isdir(os.path.join(path, ".git")):
        return False
    from lib import turns
    return turns.went_well(payload, notes[top][1], who)


def _real(path: str) -> str:
    """Where it lies; a link itself is not followed."""
    return os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))


def _what_goes(word: str, folder: str, notes: dict, payload: dict, made: list[str]) -> str:
    """What an `rm` takes away with this word: "own", "nothing" or "temporary"; "" for anything else, and when it is not certain."""
    path = _at(word.rstrip("/"), folder)
    if not path or word.endswith("/") and os.path.islink(path):
        return ""
    if _PATTERN.search(path):
        inside = os.path.dirname(path)  # all that the pattern can meet lies in there; the second look follows a link to where it leads
        return "own" if not _PATTERN.search(inside) and _is_own(inside, notes, payload) and _is_own(path, notes, payload) else ""
    if _is_own(path, notes, payload):
        return "own"
    if not os.path.lexists(path):
        return "own" if any(_in(new, path) for new in made) else "nothing"  # `rm -rf out; mkdir out`, and no `out` is there yet
    return "temporary" if _real(path).startswith(TEMP) else ""


def without_own(payload: dict, command: str, text: str, known: dict) -> str:
    """``text``: the command with its heredocs blanked, every character in its place. ``known``: the variables whose value is certain."""
    if plat.IS_WINDOWS or _BRINGS_IN.search(text):  # `/c/Users/me` is no path for Python there
        return command
    steps = [*_steps(text, known, str(payload.get("cwd") or ""))]
    removals = [step for step in steps if step[2][0] == "rm"]
    notes, made = _notes(payload) if removals else {}, [path for _, _, words, folders in steps if removals for path in _made(words, folders)]
    links = bool(_MAY_LINK.search(text))
    for start, end, words, folders in removals:
        options, targets = [w for w in words[1:] if w.startswith("-")], [w for w in words[1:] if not w.startswith("-")]
        sure = all(map(_RM_OPTION.fullmatch, options)) and not (links and any(w.endswith("/") for w in targets))
        went = [{_what_goes(w, f, notes, payload, made) for f in folders} for w in targets] if sure else []
        if went and all("" not in w for w in went) and any("own" in w for w in went) and all(w != {"nothing"} for w in went):
            command = command[:start] + "true".ljust(end - start) + command[end:]
    return command


__all__ = ["MATTERS", "without_own", "note_command", "note"]
