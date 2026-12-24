"""excalidraw_service.py: the whiteboard starts with the computer: a systemd user unit on Linux, a LaunchAgent on macOS (``macos.start_agent``),
a Run value on Windows (``winpath``); all of them start ``excalidraw_run.py --serve``. What the user disabled or removed stays so: the receipt
knows what was there. Every function answers with the status of one row. Pure standard library.
"""
from __future__ import annotations

import os
import plistlib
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
import macos  # noqa: E402
import places  # noqa: E402
import receipt  # noqa: E402
import winpath  # noqa: E402

MARK = "agentic-mercy excalidraw"  # in everything we write; without it a file of the same name is the user's
RUN_NAME = "agentic-mercy-excalidraw"
HELD = f"WARN(port {port_of.PORT} is held by another program or another user: the board is not running)"
NO_START = f"WARN(the service did not start: journalctl --user -u {board.SERVICE})"
UNIT = f"""# {MARK}: the whiteboard on {port_of.url()}. An update rewrites this file; remove this line to keep your changes.
# Off for good: systemctl --user disable --now {board.SERVICE}, or AGENTIC_MERCY_WHITEBOARD=off in ~/.claude/settings.user.json
# Program (a new one restarts the board): {{program}}
[Unit]
Description=Excalidraw whiteboard for Claude (127.0.0.1:{port_of.PORT})
ConditionPathExists={{there}}
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
ExecStart="{{python}}" "{{launcher}}" --serve
ExecStartPost="{{python}}" "{{launcher}}" --wait
Restart=on-failure
RestartSec=5
MemoryMax=1G
NoNewPrivileges=yes

[Install]
WantedBy=default.target
"""
# launchd starts an agent again for ever while it ends with anything but 0. A version from before the board, put back by an update of its own,
# leaves this file behind without the launcher: then it does nothing.
IF_THERE = '[ -x "$0" ] && [ -f "$1" ] || exit 0; exec "$0" "$@"'
PLIST_NOTE = f"<!-- {MARK}: an update rewrites this file; remove this line to keep your changes. -->\n"


def launcher() -> Path:
    return plat.claude_dir() / "installer" / "excalidraw_run.py"


def systemd(run: Callable, dry: bool) -> str:
    unit = board.unit_file()
    python, script = (str(p).replace("%", "%%").replace("$", "$$") for p in (detect.python(), launcher()))
    there = str(launcher()).replace("%", "%%")  # a condition is a bare path: no quotes, and "$" is only a character
    wanted = UNIT.format(python=python, launcher=script, there=there, program=board.program())
    old = unit.read_text(encoding="utf-8", errors="replace") if unit.is_file() else None
    if old is None and receipt.get("unit", str(unit)):
        return f"SKIP(you removed the service {board.SERVICE})"
    if board.sandboxed():
        return "SKIP(rehearsal)"

    def ctl(*args: str, timeout: float = 30):
        return run(["systemctl", "--user", *args], timeout=timeout)
    if not places.which("systemctl") or ctl("show-environment").returncode != 0:
        return "SKIP(no systemd user manager: the board starts with the first command)"
    found = None if dry else port_of.health()
    if old is None:
        if found is False:
            return HELD
        if dry:
            return "WOULD-ENABLE"
        if not plat.atomic_write(unit, wanted):
            return "WARN(cannot write the service file)"
        receipt.add("unit", str(unit))
        ctl("daemon-reload")
        if ctl("enable", *([] if found else ["--now"]), board.SERVICE, timeout=100).returncode != 0:
            return NO_START
        return "ENABLED (a board already runs on the port; the service takes over at the next login)" if found else "ENABLED"
    changed = old != wanted
    if changed:
        if dry:
            return "WOULD-UPDATE"
        plat.atomic_write(unit, wanted)
        ctl("daemon-reload")
    if (ctl("is-enabled", board.SERVICE).stdout or "").strip() != "enabled":
        return f"SKIP(you disabled the service {board.SERVICE})"
    state = (ctl("is-active", board.SERVICE).stdout or "").strip()
    if state != "failed" and not (changed and state == "active"):  # one they stopped stays stopped
        return "UPDATED" if changed else "PRESENT"
    if found is False:
        return HELD
    if dry:
        return "WOULD-RESTART"
    ctl("reset-failed", board.SERVICE)
    return "RESTARTED" if ctl("restart", board.SERVICE, timeout=100).returncode == 0 else NO_START


def launchd(run: Callable, dry: bool) -> str:
    f = board.agent_file()
    there = f.is_file()
    if not there and receipt.get("unit", str(f)):
        return "SKIP(you removed the login item of the board)"
    wanted = plistlib.dumps({"Label": board.LABEL, "RunAtLoad": True, "ProcessType": "Background",
                             "ProgramArguments": ["/bin/sh", "-c", IF_THERE, detect.python(), str(launcher()), "--serve"],
                             "KeepAlive": {"SuccessfulExit": False},  # a `stop` ends it, a crash does not
                             "StandardErrorPath": str(Path.home() / "Library" / "Logs" / "excalidraw-mcp.log"),  # the program's own log
                             "EnvironmentVariables": {"AGENTIC_MERCY_BOARD_PROGRAM": str(board.program())}})  # a new program reloads it
    wanted = wanted.replace(b"<plist", PLIST_NOTE.encode() + b"<plist", 1)
    same = there and f.read_bytes() == wanted
    if dry:
        return "PRESENT" if same else "WOULD-UPDATE" if there else "WOULD-ENABLE"
    if not there and port_of.health() is False:
        return HELD
    started = macos.start_agent(f, wanted, run, Path.home())
    if started is None and same:  # launchctl answers 5 also for one that is loaded; after a change it could be the old one that is still closing
        started = run(["launchctl", "print", f"gui/{os.getuid()}/{board.LABEL}"], timeout=15).returncode == 0 or None
    if started is None:
        return "WARN(launchd did not take the login item of the board)"
    if not started:
        return "SKIP(the login item is disabled, or this is a rehearsal)"
    return "PRESENT" if same else "UPDATED" if there else "ENABLED"


def run_key(registry, dry: bool) -> str:
    registry = registry or winpath.WinRegistry()
    have = registry.get(RUN_NAME, winpath.RUN_KEY)
    if not have and receipt.get("run", RUN_NAME):
        return "SKIP(you removed the login item of the board)"
    python, script = detect.python(), str(launcher())
    wanted = f'conhost.exe --headless "{python}" "{script}" --serve'
    if have and have[0] == wanted:
        return "PRESENT"
    if dry:
        return "WOULD-UPDATE" if have else "WOULD-ENABLE"
    if not winpath.set_run_value(RUN_NAME, wanted, registry):
        return "SKIP(rehearsal)"
    receipt.add("run", RUN_NAME)
    if have:
        return "UPDATED"
    found = port_of.health()
    if found is None:  # the Run value counts from the next login on
        plat.spawn_detached([python, script, "--serve"])
    return HELD if found is False else "ENABLED"


def drop(f: Path, run: Callable) -> bool:
    """The unit or LaunchAgent ``f`` of ours: stopped, then gone. A later setup counts it as never there."""
    if board.sandboxed():
        f.unlink(missing_ok=True)
    elif f.suffix == ".plist":
        macos.stop_agent(f, run)
    else:
        run(["systemctl", "--user", "disable", "--now", f.name], timeout=60)
        f.unlink(missing_ok=True)
        run(["systemctl", "--user", "daemon-reload"], timeout=30)
    receipt.drop("unit", str(f))
    return True


def drop_run_key(registry) -> bool:
    registry.delete(RUN_NAME, winpath.RUN_KEY)
    receipt.drop("run", RUN_NAME)
    return True
