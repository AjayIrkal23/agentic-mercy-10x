"""repo_context.py: which repository a path belongs to.

  git_root(path)            the nearest folder at or above the path that has a `.git` entry (in a worktree it is a file), or None
  repo_key(root, digits=8)  a stable name for its state files: `<folder>-<hash of the real path>`

The home folder is a ceiling, never a repository: with a stray `git init` in it every session would work on all of it.
A stored width must not change: 8 digits for state files, 12 for `state/model-modes/` (`lib/model_mode.py`).
"""
from __future__ import annotations

import os
from pathlib import Path


def git_root(path: str | os.PathLike) -> Path | None:
    try:
        home, here = Path.home().resolve(), Path(path).expanduser().resolve()  # resolved, or `~/x/..` would pass the ceiling
        for folder in (here, *here.parents):
            if folder == home:
                return None
            if (folder / ".git").exists():
                return folder
    except (OSError, RuntimeError):
        pass
    return None


def repo_key(root: str | os.PathLike, *, digits: int = 8) -> str:
    import hashlib
    real = os.path.realpath(root)
    return f"{Path(real).name or 'root'}-{hashlib.sha1(real.encode('utf-8', 'replace')).hexdigest()[:digits]}"


__all__ = ["git_root", "repo_key"]
