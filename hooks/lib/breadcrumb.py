"""breadcrumb.py: one line about what another session in a repository said last.

`write` runs at every Stop, `line` at the next session start there. The file is keyed by the git root, else by the folder,
so a session never gets another project's line.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from lib import platform as plat
from lib.repo_context import git_root
from lib.scrub import scrub

MAX_AGE_S = 14 * 86400
SAID = 300


def _file(cwd) -> Path:
    where = str(git_root(cwd) or Path(cwd).resolve())
    return plat.state_dir() / "breadcrumbs" / f"{hashlib.sha256(where.encode()).hexdigest()[:16]}.json"


def write(cwd, session: str, said: str) -> bool:
    said = scrub(" ".join(said.split()))  # a password he was told once is not for the next session
    return bool(said) and plat.atomic_write(_file(cwd), json.dumps({"ts": time.time(), "session": session, "said": said[:SAID]}))


def line(cwd, session: str) -> str:
    try:
        last = json.loads(_file(cwd).read_text(encoding="utf-8"))
        when = float(last["ts"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if last.get("session") == session or time.time() - when > MAX_AGE_S:
        return ""
    # Written at every Stop: that session may still be at work in the next window.
    return f"Another session here last said, {time.strftime('%d %b %H:%M', time.localtime(when))}: \"{last['said']}\""


__all__ = ["write", "line"]
