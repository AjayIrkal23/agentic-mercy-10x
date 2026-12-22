"""model_pin.py: which project a folder belongs to, and the model that he pinned for it.

<state>/model-modes/<project key> holds the model's name and behind it the least effort of the agents there: "opus xhigh". lib/model_state builds on this.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from lib import platform as _plat
from lib import repo_context as _rc
from lib.model_mode import EFFORTS, MODES


def load(path: Path) -> dict:
    """A JSON object from a file, {} when there is none that can be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def state_dir() -> Path:
    """The state folder, not created by a read."""
    env = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    return Path(env).expanduser() if env else _plat.claude_dir() / "state"


def _main_checkout(root: Path) -> Path:
    """The repository itself when `root` is one of its linked worktrees: there `.git` is a file that names the shared folder."""
    try:
        git = root / (root / ".git").read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
        shared = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve()
        return shared.parent if shared.name == ".git" else shared
    except (OSError, ValueError, IndexError):  # a normal checkout, or a submodule: it has no `commondir`
        return root


def repo_key(cwd: object) -> str | None:
    """`<folder>-<hash of its real path>` of the project that `cwd` belongs to: the repository; outside one the nearest folder
    he pinned, else the folder the session was started in. A pin on the home folder counts for no folder below it."""
    if not cwd:
        return None
    try:
        root = _rc.git_root(str(cwd))
        if root:
            return _rc.repo_key(_main_checkout(root), digits=12)
        here, home = Path(str(cwd)).expanduser().resolve(), Path.home().resolve()
        for folder in (here, *here.parents):
            if folder != here and (folder == home or folder == folder.parent):
                break
            if (state_dir() / "model-modes" / (key := _rc.repo_key(folder, digits=12))).is_file():
                return key
        started = Path(os.environ.get("CLAUDE_PROJECT_DIR") or here).resolve()
        return _rc.repo_key(started if started in here.parents and started != home else here, digits=12)
    except (OSError, RuntimeError, ValueError):
        return None


def read(key: str | None) -> dict | None:
    """The pin as a mode, None without one."""
    path = state_dir() / "model-modes" / (key or "?")
    try:
        model, _, level = path.read_text(encoding="utf-8").strip().lower().partition(" ")
        since = path.stat().st_mtime
    except OSError:
        return None
    pin = {"model": model, "scope": "project", "since": since, "source": "project", **({"least": level} if level in EFFORTS else {})}
    return pin if model in MODES else None


def write(key: str, model: str | None, level: str | None) -> bool:
    path = state_dir() / "model-modes" / key
    if model:
        return _plat.atomic_write(path, f"{model} {level or ''}".strip() + "\n")
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


__all__ = ["load", "read", "repo_key", "state_dir", "write"]
