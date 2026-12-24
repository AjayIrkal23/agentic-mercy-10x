#!/usr/bin/env python3
"""excalidraw_run.py: the one way into the local whiteboard. The command ``excalidraw-canvas``, the MCP server "excalidraw", the service and the menu
entry all start here, on the package's Node and with the same environment.

    (nothing)                the MCP server
    start | stop | add ...   the program's command line; the board starts and stops through the service where there is one
    --serve                  the board in the foreground (the service, the login item)
    --wait                   exit 0 once that board answers
    --open                   start it and show it in the browser (the menu entry)

The board has no login of its own: NODE_OPTIONS loads local-only.mjs into every process that can become the board or talks to it, and without
that file Node starts nothing. Never through npx, which would open a second, unguarded board on port 3000. Pure standard library.
"""
from __future__ import annotations

import contextlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import deps  # noqa: E402
import excalidraw_port as port_of  # noqa: E402
import node_js  # noqa: E402
import places  # noqa: E402
import sources  # noqa: E402
import winpath  # noqa: E402

SERVICE, LABEL = "excalidraw-canvas", "com.agentic-mercy.excalidraw"
NO_BOARD = ("status", "render", "install-skill", "help", "--help", "-h", "--version")  # commands that need none
HELD = f"excalidraw-canvas: port {port_of.PORT} is held by another program or by another user of this computer"


def data_dir() -> Path:
    """The drawings. They are the user's: nothing of ours ever deletes them."""
    if plat.IS_WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "excalidraw-canvas"
    return Path.home() / ".local" / "share" / "excalidraw-canvas"


def private_temp() -> str:
    """Pictures that ``screenshot`` leaves behind show the drawing, and on Linux everybody may read the shared temp folder."""
    folder = Path(tempfile.gettempdir()) / f"{SERVICE}-{os.getuid()}"
    with contextlib.suppress(FileExistsError):
        folder.mkdir(mode=0o700)
    seen = folder.lstat()
    if stat.S_ISDIR(seen.st_mode) and seen.st_uid == os.getuid() and not seen.st_mode & 0o077:
        return str(folder)
    return tempfile.mkdtemp(prefix=f"{SERVICE}-")  # somebody else took the name


def env(port: int = port_of.PORT, data: Path | None = None) -> dict[str, str]:
    """The program loads a ``.env`` of the folder it is called in, which may be a project of somebody else. That never replaces a variable that
    is set, so everything that could point the board, its files or an upload elsewhere is set here (empty: the program's own default)."""
    out = dict(os.environ)
    out.update(HOST="127.0.0.1", PORT=str(port), EXPRESS_SERVER_URL=port_of.url(port), EXCALIDRAW_DATA_DIR=str(data or data_dir()),
               NODE_OPTIONS=f"--import={(_HERE / 'local-only.mjs').as_uri()}")
    for name, value in (("EXCALIDRAW_EXPORT_DIR", os.getcwd()), ("EXCALIDRAW_SHARE_UPLOAD_URL", ""), ("EXCALIDRAW_SHARE_BASE_URL", ""), ("LOG_FILE_PATH", "")):
        out.setdefault(name, value)
    if not plat.IS_WINDOWS:  # there every account has a temp folder of its own
        out["TMPDIR"] = private_temp()
    return out


def program() -> Path:
    return deps.npm_folder() / "node_modules" / "mcp-excalidraw-server" / "dist"


def installed() -> bool:
    return places.complete(deps.npm_folder()) and (program() / "server.js").is_file()


def switched_off() -> bool:
    """``AGENTIC_MERCY_WHITEBOARD=off`` in ``settings.user.json`` ``env``: the package sets no board up and takes away the one it set up."""
    value = os.environ.get("AGENTIC_MERCY_WHITEBOARD")
    if value is None:
        with contextlib.suppress(OSError, ValueError, AttributeError):
            value = (json.loads((plat.claude_dir() / "settings.user.json").read_text(encoding="utf-8")).get("env") or {}).get("AGENTIC_MERCY_WHITEBOARD")
    return str(value).strip().lower() == "off"


def unit_file() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / f"{SERVICE}.service"


def agent_file() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def sandboxed() -> bool:
    """A rehearsal or a test with another home must not drive the service manager of the real account."""
    if plat.IS_WINDOWS:
        return winpath.sandboxed()
    import macos  # noqa: PLC0415
    return macos._sandbox(Path.home())


def service(run=plat.run) -> str | None:
    """"on": a service starts and stops the board. "off": somebody switched it off, so nothing starts one by itself. None: there is none."""
    if switched_off():
        return "off"
    if sandboxed():
        return None
    system = places.os_name()
    if system == "linux" and os.path.lexists(unit_file()):  # a masked unit is a link to /dev/null
        said = (run(["systemctl", "--user", "is-enabled", SERVICE], timeout=15).stdout or "").strip()
        return "on" if said == "enabled" else "off" if said in ("disabled", "masked") else None
    if system == "darwin" and agent_file().is_file():
        return "on" if run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], timeout=15).returncode == 0 else "off"
    return None


def node_path() -> str:
    """The Node the last install pass noted: a service has a short PATH and would miss one of the user's that the installer found."""
    folder = sources.noted().get("node")
    found = Path(folder, places.exe("node")) if folder else None
    return str(found) if found and found.is_file() else node_js.path()


def node(args: list[str], environ: dict) -> int:
    command = [node_path(), *args]
    if plat.IS_WINDOWS:  # exec there starts a second process and ends this one: the MCP client would lose its pipe
        return subprocess.run(command, env=environ, check=False).returncode  # noqa: S603
    sys.stdout.flush()
    os.execve(command[0], command, environ)  # noqa: S606
    return 0


def wait(main_pid: int = 0, seconds: float = 20) -> int:
    """0 once the board answers; ``main_pid``: the service's own process, not another board on the port. Once that one has ended there is nothing
    to wait for, and its own exit code tells systemd how it went."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if main_pid and not plat.pid_alive(main_pid):
            return 0
        found = port_of.health()
        if found and (not main_pid or found.get("pid") == main_pid):
            return 0
        time.sleep(0.3)
    return 1


def start_service(run) -> None:
    linux = places.os_name() == "linux"
    command = ["systemctl", "--user", "start", SERVICE] if linux else ["launchctl", "kickstart", f"gui/{os.getuid()}/{LABEL}"]
    if run(command, timeout=100).returncode != 0 or (not linux and wait()):
        see = f"journalctl --user -u {SERVICE}" if linux else f"launchctl print {command[-1]}"
        print(f"excalidraw-canvas: the service does not start; see: {see}", file=sys.stderr)


def stop(how: str | None, environ: dict, run) -> int:
    """Returns when the board has ended: a start right behind it would meet the old one while it closes."""
    if how == "on" and places.os_name() == "linux" and run(["systemctl", "--user", "is-active", "--quiet", SERVICE], timeout=15).returncode == 0:
        if run(["systemctl", "--user", "stop", SERVICE], timeout=100).returncode != 0:  # systemd waits for the end
            print(f"excalidraw-canvas: the service did not stop; see: journalctl --user -u {SERVICE}", file=sys.stderr)
            return 1
        print(json.dumps({"stopped": True, "message": "The board is stopped; it is back with the next command or the next start of the computer."}))
        return 0
    pid = (port_of.health() or {}).get("pid")
    done = subprocess.run([node_path(), str(program() / "bin.js"), "stop"], env=environ, check=False).returncode  # noqa: S603
    if pid and not plat.IS_WINDOWS:  # there, ending it is immediate
        end = time.monotonic() + 10
        while plat.pid_alive(pid) and time.monotonic() < end:
            time.sleep(0.1)
    return done


def client(argv: list[str], run=plat.run) -> int:
    """The MCP server (no argument) or one command of the program's own command line."""
    mode = argv[0] if argv else ""
    if not installed():
        print("excalidraw-canvas: the program is not installed; the installer repairs this", file=sys.stderr)
        return 127
    found = port_of.health() if mode == "status" or mode not in NO_BOARD else None
    if found is False and not (mode == "stop" and port_of.listener_is_mine()):  # the program's own stop ends nothing but a board
        print(f"{HELD}: nothing is read from it or sent to it", file=sys.stderr)
        return 1
    if found and mode != "stop" and port_of.unguarded():
        print(f"excalidraw-canvas: the board on port {port_of.PORT} was started without the guard of the package, so every website can read and change "
              "it. End it with `excalidraw-canvas stop`; the next command starts the guarded one", file=sys.stderr)
        return 1
    environ = env()
    port_of.clear_stale_lock(data_dir(), run)
    how = service(run)
    if how:  # a board started by this process would take the port and the lock of the service
        environ["EXCALIDRAW_NO_AUTOSTART"] = "1"
    if mode == "stop":
        return stop(how, environ, run)
    if how == "on" and mode not in NO_BOARD and not found:
        start_service(run)
    return node([str(program() / "bin.js"), *argv], environ)


def cannot_serve() -> str:
    """What another try would meet again; "" when the board can start."""
    if not installed():
        return "excalidraw-canvas: the program is not installed; the installer repairs this"
    if found := port_of.health():
        return f"excalidraw-canvas: a board runs on port {port_of.PORT} already (process {found.get('pid')})"
    if found is False:
        return HELD
    data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    port_of.clear_stale_lock(data_dir())
    if any((data_dir() / "canvas-state.lock").glob("owner-*.json")):
        return f"excalidraw-canvas: another board holds the drawings in {data_dir()}"
    return ""


def serve() -> int:
    if switched_off():
        print("excalidraw-canvas: switched off (AGENTIC_MERCY_WHITEBOARD)", file=sys.stderr)
        return 0
    if why := cannot_serve():
        print(why, file=sys.stderr)
        return 0 if places.os_name() == "darwin" else 1  # launchd tries again for ever after every other end; systemd gives up by itself
    environ = env()
    os.chdir(program())  # the server loads a .env of the folder it starts in
    return node([str(program() / "server.js")], environ)


def main(argv: list[str]) -> int:
    first = argv[0] if argv else ""
    if first == "--serve":
        return serve()
    if first == "--wait":
        return wait(int(os.environ.get("MAINPID") or 0))
    if first == "--open":
        done = subprocess.run([sys.executable, str(Path(__file__).resolve()), "start"], check=False).returncode  # noqa: S603
        if done == 0:
            webbrowser.open(port_of.url())
        return done
    return client(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
