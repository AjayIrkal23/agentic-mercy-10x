"""probe.py: what a program answers when it is started: its version, or why it cannot start at all."""
from __future__ import annotations

import re
from typing import Callable

_DEAD = re.compile(r"No such file or directory|Exec format error|Bad CPU type|Library not loaded|cannot open shared object|GLIBC\w*_[\d.]+' not found|"
                   r"(?:ModuleNotFound|Import|Syntax)Error")
_SIGNALS = (-4, -7, -10, -11)  # an illegal instruction or a file that ends too early


def _start(dep: dict, path: str, run: Callable):
    return run([path, *(dep.get("probe") or ["--version"])], timeout=20, stdin_devnull=True)


def version(dep: dict, path: str, run: Callable) -> str:
    cp = _start(dep, path, run)
    m = re.search(r"\d+\.\d+(?:\.\d+)*", (cp.stdout or "") + (cp.stderr or "")) if cp.returncode == 0 else None
    return m.group(0) if m else ""


def dead(dep: dict, path: str, run: Callable) -> str:
    """Why our copy cannot start, "" when it can: cut short, parts deleted, or built for another system. A slow machine and an odd exit code are no
    reason, because a new copy deletes this one while open sessions use it."""
    if dep.get("kind") or dep["source"] == "npm":
        return ""
    cp = _start(dep, path, run)
    if cp.returncode in _SIGNALS:
        return f"signal {-cp.returncode}"
    said = (cp.stderr or "").strip()
    return said.splitlines()[-1] if cp.returncode and _DEAD.search(said) else ""
