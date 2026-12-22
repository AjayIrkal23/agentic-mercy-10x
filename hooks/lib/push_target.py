"""push_target.py: does a `git push` land on a branch that is live? For commit-gate.py, which then asks for the owner's word.

His rule for every project is "commits and pushes (I say when)", and in the largest one a push to `main` is a production deploy. The branch is read from the line.
git is asked only for what the line leaves open: the branch of a plain `git push`, and where a remote leads. A remote that is a folder on this computer is free.
"""
from __future__ import annotations

import os
import re

LIVE = frozenset("main master production prod live release".split())
_WITH_VALUE = frozenset("-o --push-option --receive-pack --exec --repo".split())
_ALL = frozenset("--all --branches --mirror".split())
_NOTHING = frozenset("--dry-run -n --delete -d".split())  # a deletion is production-gate.py's part
_FOLDER = re.compile(r"[./~]|file://|[A-Za-z]:[\\/]")
_ADDRESS = re.compile(r"\w@[\w.-]+:|\b(?!file)\w+://")
_MAKES_ONE = re.compile(r"\bmktemp\b|\bgit\b[^\n;&|]*\s(?:init|clone)\b")
_VARIABLE = re.compile(r"\$\{?(\w*)\}?")


def _ask(folder: str, *args: str) -> list[str]:
    from lib import safe_git
    said = safe_git.run(folder, *args, timeout=3)
    return said.stdout.splitlines() if said.returncode == 0 else []


def _words(args: list) -> list[str]:
    """Without `2>&1` and `> file`."""
    out, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg and set(arg) <= set("<>&"):
            skip = True
            if out and out[-1].isdigit():
                out.pop()
        else:
            out.append(arg.strip("`"))
    return out


def _value(name: str, command: str) -> str:
    """What the same line sets a variable to; "" for `B=$(..)` and for one that comes from elsewhere."""
    found = re.findall(rf"(?:^|[\s;&(]){name}=[\"']?([\w./~-]+)", command) if name else []
    return found[-1] if found else ""


def _folder(folder: str, command: str) -> str:
    """`cd $S`, with the value of S."""
    at = folder.find("$")
    if at < 0:
        return folder
    rest = os.path.expandvars(_VARIABLE.sub(lambda m: _value(m[1], command) or m[0], folder[at:]))
    return os.path.normpath(os.path.join(folder[:at], os.path.expanduser(rest)))


def _switched(args: list) -> tuple[str, bool] | None:
    """(branch, is it new) of `git checkout main` and `git switch -c x`; None when files are brought back."""
    names = [a for a in _words(args) if not a.startswith("-")]
    new = bool({"-b", "-B", "-c", "-C", "--create", "--orphan"} & set(args))
    return (names[0], new) if names and "--" not in args and (new or len(names) == 1) else None


class _Repository:
    def __init__(self, folder: str, switched: tuple[str, bool] | None):
        self.branches, here = {}, ""
        for line in _ask(folder, "for-each-ref", "--format=%(HEAD):%(refname:lstrip=2):%(push:lstrip=3):%(push:remotename)", "refs/heads"):
            head, name, to, remote = line.split(":", 3)
            self.branches[name] = (to or name, remote)
            here = name if head == "*" else here
        if switched and (switched[1] or switched[0] in self.branches or switched[0] in LIVE):
            here = switched[0]
        self.here = here
        self.goes_to, self.remote = self.branches.get(here, (here, ""))


def _on_this_computer(remote: str, folder: str, command: str) -> bool:
    if not os.path.isdir(folder):  # made on this line: a test, unless it clones from somewhere
        return bool(_MAKES_ONE.search(command)) and not _ADDRESS.search(command)
    address = (_ask(folder, "remote", "get-url", "--push", remote) or [remote])[0]
    return bool(_FOLDER.match(address)) or address == remote and os.path.isdir(os.path.join(folder, remote))


def _target(before: str, ref: str, command: str) -> str:
    """The branch that a refspec writes to, "HEAD" for the current one, "" for a tag or a deletion."""
    source, colon, to = ref.partition(":")
    if "tag" in (before, ref) or colon and not source:
        return ""
    name = to or source
    if variable := _VARIABLE.fullmatch(name):  # `$(git branch --show-current)`, or what nobody set on this line, is the current branch
        name = _value(variable[1], command) or "HEAD"
    return "HEAD" if name == "@" else name.removeprefix("refs/heads/")


def _push(args: list, folder: str, switched, command: str) -> str:
    words, options, plain = iter(_words(args)), set(), []
    for word in words:
        if word in _WITH_VALUE:
            next(words, "")
        elif word.startswith("-"):
            options.add(word.split("=")[0])
        else:
            plain.append(word)
    remote, refs = "".join(plain[:1]), [r.lstrip("+") for r in plain[1:]]
    if options & _NOTHING or not refs and "--tags" in options:
        return ""
    targets = [_target(before, ref, command) for before, ref in zip(["", *refs], refs)]
    all_of_them = bool(options & _ALL) or any(r == ":" or "*" in r for r in refs)
    repository = _Repository(folder, switched) if all_of_them or not refs or "HEAD" in targets else None
    names = [repository.here if t == "HEAD" and repository else t for t in targets]
    if repository and all_of_them:
        names += repository.branches
    elif repository and not refs:
        names = [repository.goes_to]
    live = next((n for n in names if n.lower() in LIVE), "")
    return live if live and not _on_this_computer(remote or repository and repository.remote or "origin", folder, command) else ""


def lands_on(calls: list, command: str = "") -> str:
    """The first live branch that the git calls of one line (`commit_docs_check.git_calls`) push to, else ""."""
    switched: dict = {}
    for sub, args, folder in calls:
        if sub in ("checkout", "switch"):
            switched[folder] = _switched(args) or switched.get(folder)
        elif sub == "push" and (live := _push(args, _folder(folder, command), switched.get(folder), command)):
            return live
    return ""


__all__ = ["LIVE", "lands_on"]
