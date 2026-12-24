"""excalidraw_setup.py: the local whiteboard on this computer: its command, its menu entry and its start with it (``excalidraw_service``).

What is written here carries ``MARK``. A service or command of the same name without it is the user's own board and stays.
``AGENTIC_MERCY_WHITEBOARD=off`` takes ours away. The drawings are never touched. Pure standard library.
"""
from __future__ import annotations

import os
import shlex
import signal
import sys
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import detect  # noqa: E402
import excalidraw_port as port_of  # noqa: E402
import excalidraw_run as board  # noqa: E402
import excalidraw_service as autostart  # noqa: E402
import places  # noqa: E402
import winpath  # noqa: E402

MARK = autostart.MARK


def desktop_file() -> Path:
    return Path.home() / ".local" / "share" / "applications" / "excalidraw-whiteboard.desktop"


def _desktop() -> str:
    start = " ".join(f'"{str(p).replace("%", "%%")}"' for p in (detect.python(), autostart.launcher()))
    return (f"# {MARK}\n[Desktop Entry]\nVersion=1.0\nType=Application\nName=Whiteboard\nComment=Excalidraw board shared with Claude\n"
            f"Exec={start} --open\nIcon=applications-graphics\nTerminal=false\nCategories=Graphics;\n"
            "Keywords=excalidraw;flowchart;diagram;brainstorm;drawing;\n")


def command_files() -> dict[Path, str]:
    """``excalidraw-canvas`` in the folder of the package's commands. Windows gets a second one for Git Bash, which starts no ``.cmd``."""
    python, script = detect.python(), autostart.launcher()
    windows = places.os_name() == "windows"
    shell = f"#!/bin/sh\n# {MARK}\nexec {shlex.quote(python)} {shlex.quote(script.as_posix() if windows else str(script))} \"$@\"\n"
    files = {places.bin_dir() / board.SERVICE: shell}
    if windows:
        files[places.bin_dir() / f"{board.SERVICE}.cmd"] = f'@rem {MARK}\r\n@"{python}" "{script}" %*\r\n'
    return files


def _ours(path: Path) -> bool:
    try:
        return path.is_file() and MARK in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _service_file() -> Path | None:
    return {"linux": board.unit_file, "darwin": board.agent_file}.get(places.os_name(), lambda: None)()


def taken_over(f: Path | None) -> bool:
    """``f`` is the board's unit or LaunchAgent, and the user took our mark out or wrote it: it is theirs, and nothing of ours stops or deletes it."""
    return bool(f) and f == _service_file() and os.path.lexists(f) and not _ours(f)


def theirs() -> str:
    """A board of the user's own that ours would collide with: a service or a command of its name without our mark."""
    for f in [_service_file(), *command_files(), places.which(board.SERVICE)]:
        if f and os.path.lexists(f) and not _ours(Path(f)):
            return str(f)
    return ""


def blocked() -> str:
    """Why the MCP server "excalidraw" does not belong on this computer now; "" when it does."""
    return "off" if board.switched_off() else "own" if theirs() else "" if board.installed() else "missing"


def _write(path: Path, text: str, dry: bool, mode: int = 0o644) -> str:
    old = path.read_bytes() if path.is_file() else None
    if old == text.encode():
        return "PRESENT"
    if old is not None and MARK.encode() not in old:
        return "KEPT (yours)"
    if dry:
        return "WOULD-CREATE" if old is None else "WOULD-UPDATE"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.new")
    part.write_text(text, encoding="utf-8", newline="")  # as it is: sh takes no CRLF
    part.chmod(mode)
    plat.replace_file(part, path)
    return "CREATED" if old is None else "UPDATED"


def ensure(*, dry_run: bool = False, run: Callable = plat.run, registry=None) -> list[tuple[str, str]]:
    """The step of an install pass: it changes only what differs."""
    if board.switched_off():
        done = [] if dry_run else [go() for _what, go in remove(run, registry)]
        return [("whiteboard", "REMOVED (switched off; your drawings stay)" if done else "SKIP(switched off: AGENTIC_MERCY_WHITEBOARD)")]
    if own := theirs():
        return [("whiteboard", f"KEPT (yours: {own}; the package sets no board up beside it)")]
    if not dry_run and not board.installed():
        return [("whiteboard", "SKIP(its program is not installed)")]
    states = [_write(f, text, dry_run, 0o755) for f, text in command_files().items()]
    system = places.os_name()
    if system == "darwin":
        started = autostart.launchd(run, dry_run)
    else:
        started = autostart.run_key(registry, dry_run) if system == "windows" else autostart.systemd(run, dry_run)
    rows = [("excalidraw-canvas", next((s for s in states if s != "PRESENT"), "PRESENT")), ("whiteboard", started)]
    if system == "linux":
        rows.append(("whiteboard-menu", _write(desktop_file(), _desktop(), dry_run)))
    return rows


def _end(pid: int) -> bool:
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass  # gone already, with its service
    return True


def remove(run: Callable = plat.run, registry=None, *, services: bool = True) -> list[tuple[str, Callable[[], bool]]]:
    """What of the board is ours on this computer, as steps, for the off switch and the uninstaller. ``services``: with the unit or
    LaunchAgent, which the uninstaller takes from the receipt anyway. The drawings are never one of the steps."""
    steps: list[tuple[str, Callable[[], bool]]] = []
    unit = _service_file()
    if services and unit and _ours(unit):
        steps.append((f"the whiteboard's service {unit}", lambda: autostart.drop(unit, run)))
    if places.os_name() == "windows" and not board.sandboxed():  # a rehearsal has another home, but the registry of the real account
        registry = registry or winpath.WinRegistry()
        if registry.get(autostart.RUN_NAME, winpath.RUN_KEY):
            steps.append(("the whiteboard's login item", lambda: autostart.drop_run_key(registry)))
    files = [f for f in [*command_files(), desktop_file()] if _ours(f)]
    if not files:  # nothing of the board was set up here: nobody's running board is ours to ask
        return steps
    pid = None if board.sandboxed() or taken_over(unit) else (port_of.health() or {}).get("pid")
    if pid and str(places.tools_dir()) in (port_of.process_command(pid, run) or ""):  # one that runs without a service
        steps.append(("the running whiteboard", lambda: _end(pid)))
    steps.append(("the command excalidraw-canvas and the menu entry of the board", lambda: not any(f.unlink(missing_ok=True) for f in files)))
    return steps
