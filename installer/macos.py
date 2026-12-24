"""macos.py: the parts of the install only macOS has.

Programs, Python tools and npm packages come from the same lock files as on Linux; ``shellpath`` writes ``~/.zprofile``.
What is left: the background services of ollama and of the whiteboard (LaunchAgents, where Linux uses systemd units) and the few programs
that only Homebrew offers. Homebrew is used when it is there and never installed by us. Tested by CI on Apple silicon and Intel;
the login window, the keychain and a person's own Mac are not covered by that. Pure standard library.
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
import places  # noqa: E402
import receipt  # noqa: E402

LABEL = "com.agentic-mercy.ollama"
BREW_WAITS = 480  # seconds for one program; a part that it depends on may still be compiled, and that must not hold up an install


def agent_file(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _sandbox(home: Path) -> bool:
    """launchd belongs to the account, not to $HOME: a rehearsal with another home must not start anything."""
    import pwd  # noqa: PLC0415
    return os.environ.get("AGENTIC_MERCY_SANDBOX") == "1" or home.resolve() != Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def start_ollama(exe: Path, run: Callable = plat.run, home: Path | None = None, up: bool = False) -> bool | None:
    """A LaunchAgent that keeps ``ollama serve`` running (``start_agent``)."""
    home = home or Path.home()
    wanted = plistlib.dumps({"Label": LABEL, "ProgramArguments": [str(exe), "serve"], "RunAtLoad": True,
                             "KeepAlive": True, "ProcessType": "Background"})
    return start_agent(agent_file(home), wanted, run, home, up)


def start_agent(f: Path, wanted: bytes, run: Callable, home: Path, up: bool = False) -> bool | None:
    """Write the LaunchAgent ``f`` (its name is its label) and load it. True: it is loaded. False: nothing may start it (the user
    disabled it, or this is a rehearsal). None: launchd could not. ``up``: its server answers already."""
    changed = not f.is_file() or f.read_bytes() != wanted
    if up and (not changed or not f.is_file()):
        return True
    if changed:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(wanted)
        receipt.add("unit", str(f))
    if _sandbox(home):
        return False
    domain = f"gui/{os.getuid()}"
    if changed:
        run(["launchctl", "bootout", f"{domain}/{f.stem}"], timeout=30)
    rc = run(["launchctl", "bootstrap", domain, str(f)], timeout=30).returncode
    return {0: True, 37: True, 119: False}.get(rc)  # 37: already loaded, 119: "Service is disabled"


def stop_agent(f: Path, run: Callable = plat.run) -> None:
    run(["launchctl", "bootout", f"gui/{os.getuid()}/{f.stem}"], timeout=30)
    f.unlink(missing_ok=True)


def brew_tools(manifest: dict, *, dry_run: bool, run: Callable = plat.run, say: Callable = lambda line: None) -> list[tuple[str, str]]:
    """Programs without a download of their own (tmux): through Homebrew, or a line for the user. Only what Homebrew has ready:
    for an Intel Mac it has no tmux any more, and compiled it with all its parts for half an hour, on every install."""
    rows = []
    for tool in manifest.get("os_tools", []):
        if not tool.get("brew") or places.which(tool["bin"]):
            continue
        cmd = ["brew", "install", "--force-bottle", tool["brew"]]
        if not places.which("brew"):
            rows.append((tool["bin"], f"MISSING({tool['why']} is off; with Homebrew: brew install {tool['brew']})"))
        elif dry_run:
            rows.append((tool["bin"], "WOULD-RUN " + " ".join(cmd)))
        else:
            say(f"{tool['bin']} comes with Homebrew, this can take some minutes")
            cp = run(cmd, timeout=BREW_WAITS, stdin_devnull=True)
            rows.append((tool["bin"], "INSTALLED" if cp.returncode == 0 else
                         f"WARN(Homebrew has nothing ready for this Mac, rc={cp.returncode}: {tool['why']} is off)"))
    return rows
