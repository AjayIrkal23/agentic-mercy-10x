"""claude_code.py: the Claude Code program itself, and which of its newer features this machine has.

Claude Code updates itself, so the package only sets a floor (``tools.lock.json`` ``claude``). An older copy first gets its
own ``claude update``; when that does not reach the floor, or there is no copy, the locked program is downloaded, its hash
checked, and asked to install itself (``claude install <version>``): the same steps Anthropic's script takes, without
running a script nobody hashed. Pure standard library.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import places  # noqa: E402
import winutil  # noqa: E402

SIGNER = "Anthropic, PBC"  # the name in the Windows program's certificate
_LAUNCHER = b"agentic-mercy oomguard launcher"  # the first lines of bin/claude


def _is_launcher(path: str) -> bool:
    try:
        with open(os.path.realpath(path), "rb") as fh:
            return _LAUNCHER in fh.read(512)
    except OSError:
        return False


def real(environ=None) -> str | None:
    """The program itself, never our launcher ``bin/claude`` (it would start a session scope)."""
    environ = os.environ if environ is None else environ
    pinned = environ.get("CLAUDE_REAL_BIN") or ""
    if pinned and os.path.isfile(pinned) and os.access(pinned, os.X_OK):
        return pinned
    dirs = (environ.get("PATH") or "").split(os.pathsep) + [str(Path.home() / ".local" / "bin")]
    for d in dirs:
        found = shutil.which("claude", path=d) if d and d != "." else None
        if found and not _is_launcher(found):
            return found
    return None


def version(run: Callable = plat.run) -> str:
    exe = real()
    m = re.search(r"\d+\.\d+\.\d+", run([exe, "--version"], timeout=30, stdin_devnull=True).stdout or "") if exe else None
    return m.group(0) if m else ""


def at_least(want: str, have: str) -> bool:
    def nums(v: str) -> tuple:
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    return bool(have) and nums(have) >= nums(want)


def install(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import deps  # noqa: PLC0415
    import sources  # noqa: PLC0415
    want = deps.wanted(dep)
    exe = real()
    if exe:
        run([exe, "update"], timeout=900, stdin_devnull=True)
        if at_least(want, version(run)):
            return [Path(real() or exe)]
    if os.environ.get("AGENTIC_MERCY_SANDBOX") == "1" and plat.IS_WINDOWS:
        raise OSError("sandbox: `claude install` writes the real user PATH")
    program = sources.fetch_archive("claude", places.tools_dir() / "cache", download)
    try:
        if plat.IS_WINDOWS and (bad := winutil.signature_problem(program, run, os.environ, (SIGNER,))):
            raise OSError(bad)
        program.chmod(0o755)
        cp = run([str(program), "install", want], timeout=900, stdin_devnull=True)
    finally:
        winutil.drop(program)
    link = Path.home() / ".local" / "bin" / places.exe("claude")
    if cp.returncode != 0 or not link.exists():
        raise OSError(f"claude install rc={cp.returncode} {(cp.stderr or cp.stdout or '').strip()[-120:]}")
    return [link]
