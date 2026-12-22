"""tool_env.py: where the installed Python tools live: their commands, and the Python each one runs in.

Each tool has an environment of its own. On Linux and macOS its command in `~/.local/bin` is a link into that environment. On
Windows the command is a copy in the installer's folder, so the newest finished environment there counts (`installer/places.py`
makes them).
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from . import platform as plat


def _windows_tools() -> Path:
    """`tools_dir()` of `installer/places.py`."""
    if named := os.environ.get("AGENTIC_MERCY_TOOLS_DIR"):
        return Path(named) / "agentic-mercy-tools"
    try:
        return Path(json.loads((plat.state_dir() / "install-receipt.json").read_text(encoding="utf-8"))["items"]["place:tools"]["path"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / "agentic-mercy"


def complete_path() -> None:
    """Append the folders of our commands to PATH: an editor or a desktop entry starts Claude without the profile of his shell."""
    have = os.environ.get("PATH", "").split(os.pathsep)
    more = [str(Path.home() / ".local" / "bin"), *([str(_windows_tools() / "bin")] if plat.IS_WINDOWS else [])]
    os.environ["PATH"] = os.pathsep.join([*have, *(m for m in more if m not in have)])


def _python(env: Path) -> Path:
    return env / "Scripts" / "python.exe" if plat.IS_WINDOWS else env / "bin" / "python"


def _holds(env: Path, module: str) -> bool:
    folders = [env / "Lib" / "site-packages"] if plat.IS_WINDOWS else env.glob("lib/python3*/site-packages")
    return any((f / module).exists() for f in folders)


def python_of(command: str, package: str, module: str, *more: Path) -> "str | None":
    """The interpreter of the first environment that can import `module`: the one behind `command`, the installer's folders for
    `package`, then the environments in `more`."""
    found = shutil.which(command) or str(Path.home() / ".local" / "bin" / command)
    envs = [Path(found).resolve().parent.parent]
    if plat.IS_WINDOWS:
        made = (_windows_tools() / "py" / package).glob("*")
        envs += sorted((e for e in made if (e / ".complete").is_file()), key=lambda e: e.stat().st_mtime, reverse=True)
    for env in (*envs, *more):
        if _python(env).is_file() and _holds(env, module):
            return str(_python(env))
    return None
