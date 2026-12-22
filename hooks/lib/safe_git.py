"""safe_git.py: how our own code starts git in a folder that somebody else may have made. The one place that decides it.

The settings inside a repository can name programs that git starts by itself: `core.fsmonitor` at every look at the files, a filter when it compares one, a hook
when it writes the index, a signature checker for a log. A clone does not bring such settings. An archive that holds `.git`, a shared folder and a copied project
do, and a clone can carry a whole bare repository as ordinary files. Claude Code alone starts none of these programs when it opens such a folder, so what runs
beside it must not either.

  env(folder, base=None)   the environment for git, and for a program that starts git itself (an index engine, a server)
  argv(folder, *args)      the command line of `git -C folder ...`: a diff runs no external program, and nothing looks into submodules
  run(folder, *args)       both, through `platform.run`

Filters from the user's own settings stay, and so does git-lfs. git 2.31 or later reads settings from the environment. The mod has the same rule in
`mods/mercy/hooks/lib/gitenv.ts`. Nothing of ours is imported at the top, because the status line loads this file.
"""
from __future__ import annotations

import os
import re

_FIXED = (("core.fsmonitor", "false"), ("core.hooksPath", "/dev/null"), ("safe.bareRepository", "explicit"), ("log.showSignature", "false"))
_FILTER_OFF = (("clean", ""), ("smudge", ""), ("process", ""), ("required", "false"))
_LFS = re.compile(r"git-lfs (?:clean|smudge|filter-process)(?: --skip)?(?: -- %f)?")
_MAY_HOLD_ONE = re.compile(rb"\[\s*(?:filter|include)", re.I)
_OURS_FROM = "AGENTIC_MERCY_GIT_FROM"  # the number of our first setting in the environment
_NO_PROGRAMS = ("--no-ext-diff", "--no-textconv")
_MORE = {"diff": (*_NO_PROGRAMS, "--ignore-submodules=dirty"), "log": _NO_PROGRAMS, "show": _NO_PROGRAMS, "status": ("--ignore-submodules=dirty",)}


def _settings(folder: str) -> list[str]:
    """The files with the settings of the repository around `folder`, also for a linked worktree and a submodule, where `.git` is a file."""
    here = os.path.abspath(folder)
    while not os.path.lexists(os.path.join(here, ".git")):
        here, below = os.path.dirname(here), here
        if here == below:
            return []
    git = os.path.join(here, ".git")
    if os.path.isfile(git):
        git = os.path.join(here, _text(git).partition("gitdir:")[2].strip())
    common = os.path.join(git, _text(os.path.join(git, "commondir")).strip())
    return [os.path.join(common, "config"), os.path.join(git, "config.worktree"), os.path.join(common, "config.worktree")]


def _text(file: str) -> str:
    try:
        with open(file, encoding="utf-8", errors="replace") as fh:
            return fh.read(4096)
    except OSError:
        return ""


def _may_hold_a_filter(file: str) -> bool:
    try:
        with open(file, "rb") as fh:
            return bool(_MAY_HOLD_ONE.search(fh.read()))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _own_filters(folder: str) -> list[str]:
    """The filters that only this repository defines. git itself is asked, and only when a settings file may hold one: that look takes 0.1 ms, a start of git 3."""
    if not any(map(_may_hold_a_filter, _settings(folder))):
        return []
    from lib import platform as plat
    said = plat.run(["git", "-C", folder, "config", "--show-scope", "--includes", "-z", "--get-regexp", r"^filter\."], timeout=10).stdout or ""
    parts, names = said.split("\0"), []
    for scope, entry in zip(parts[::2], parts[1::2]):
        key, _, value = entry.partition("\n")
        name, _, what = key.removeprefix("filter.").rpartition(".")
        if scope in ("local", "worktree") and what in ("clean", "smudge", "process") and not _LFS.fullmatch(value):
            names.append(name)
    return list(dict.fromkeys(names))


def env(folder=".", base=None) -> dict:
    """A call on an environment that comes from here replaces our settings in it; what the user had set stays."""
    out = dict(os.environ if base is None else base)
    pairs = [*_FIXED, *((f"filter.{name}.{key}", value) for name in _own_filters(str(folder)) for key, value in _FILTER_OFF)]
    before = out.get(_OURS_FROM) or out.get("GIT_CONFIG_COUNT") or "0"
    first = int(before) if before.isdigit() else 0
    for i, (key, value) in enumerate(pairs, first):  # the last one wins, also over what is there already
        out[f"GIT_CONFIG_KEY_{i}"], out[f"GIT_CONFIG_VALUE_{i}"] = key, value
    # A repository may lack objects that git then fetches, by a command it names itself. Nothing we do in the background needs the network or a lock.
    return {**out, "GIT_CONFIG_COUNT": str(first + len(pairs)), _OURS_FROM: str(first), "GIT_ALLOW_PROTOCOL": "none", "GIT_NO_LAZY_FETCH": "1",
            "GIT_OPTIONAL_LOCKS": "0"}


def argv(folder, *args: str) -> list[str]:
    at = 0
    while args[at:at + 1] == ("-c",):
        at += 2
    return ["git", "-C", str(folder), *args[:at + 1], *_MORE.get(args[at], ()), *args[at + 1:]]


def run(folder, *args: str, timeout: float = 60):
    """The finished process, never an exception: exit code 124 after `timeout` seconds, 127 without git."""
    from lib import platform as plat
    return plat.run(argv(folder, *args), env=env(folder), timeout=timeout)


__all__ = ["env", "argv", "run"]
