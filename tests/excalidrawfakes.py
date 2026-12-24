"""Fakes for the tests of the whiteboard: a computer on which its program is installed, no port answers and no service manager is real
(``pc``), and a real Node server behind the guard on a free port (``serving``)."""
from __future__ import annotations

import contextlib
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT / "installer"), str(ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CHANGING = ("enable", "disable", "start", "stop", "restart", "reset-failed", "daemon-reload")
OTHER = "https://other.example"
LINUX = pytest.mark.skipif(not Path("/proc/net/tcp").is_file(), reason="only Linux tells whose a connection is")
# the same two doors as the board: requests, and the upgrade to a WebSocket. Every request that gets through is noted in the file "seen".
STAND_IN = """import http from 'node:http';
import fs from 'node:fs';
const s = http.createServer((req, res) => {
  fs.appendFileSync('seen', req.method + ' ' + req.url + '\\n');
  if (req.url === '/broken') res.setHeader('Content-Security-Policy', "default-src 'none'"); // as Express does on its error pages
  res.writeHead(req.url === '/broken' ? 404 : 200).end(req.url === '/health' ? '{"service": "mcp-excalidraw-canvas", "pid": 1}' : '[]');
});
s.on('upgrade', (req, sock) => sock.end('HTTP/1.1 101 Switching Protocols\\r\\nConnection: Upgrade\\r\\nUpgrade: websocket\\r\\n\\r\\n'));
s.listen(Number(process.env.PORT), '127.0.0.1');
"""


class Systemd:
    """``systemctl --user`` with the one unit of the board: what it was asked, and what it says."""

    def __init__(self, enabled: str = "disabled", state: str = "inactive", manager: bool = True):
        self.calls, self.enabled, self.state, self.manager = [], enabled, state, manager

    def __call__(self, argv, **_):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        verb, rc = argv[2] if argv[0] == "systemctl" else "", 0 if self.manager else 1
        out = {"is-enabled": self.enabled, "is-active": self.state}.get(verb, "")
        if verb == "enable":
            self.enabled, self.state = "enabled", "active" if "--now" in argv else self.state
        elif verb == "disable":
            self.enabled, self.state = "disabled", "inactive"
        elif verb in ("start", "restart", "stop"):
            self.state = "inactive" if verb == "stop" else "active"
        elif verb == "is-active" and "--quiet" in argv:
            rc = 0 if self.state == "active" else 3
        return subprocess.CompletedProcess(argv, rc, out + "\n", "")

    def verbs(self) -> list[str]:
        return [c[2] for c in self.calls if c[0] == "systemctl"]

    def changes(self) -> list[str]:
        return [v for v in self.verbs() if v in CHANGING]


class Launchd:
    """``launchctl`` with one agent. ``again``: what it answers to a second bootstrap; macOS says 5 or 37."""

    def __init__(self, loaded: bool = False, again: int = 5):
        self.loaded, self.again, self.calls = loaded, again, []

    def __call__(self, argv, **_):
        verb, rc = argv[1], 0
        self.calls.append(verb)
        if verb == "bootstrap":
            rc, self.loaded = self.again if self.loaded else 0, True
        elif verb == "bootout":
            self.loaded = False
        elif verb == "print":
            rc = 0 if self.loaded else 113
        return subprocess.CompletedProcess(argv, rc, "", "")


@pytest.fixture
def pc(machine, monkeypatch):
    """``answers[0]`` is what the port says, ``codes`` what the board answers itself and another website, ``system`` which computer it is,
    ``unit()`` writes a service file of the board."""
    import deps
    import detect
    import excalidraw_port as port
    import excalidraw_run as board
    import excalidraw_setup as setup
    import macos
    import node_js
    import places
    dist = board.program()
    dist.mkdir(parents=True)
    for name in ("server.js", "bin.js"):
        (dist / name).write_text("", encoding="utf-8")
    places.finish(deps.npm_folder())
    machine.system, machine.answers, machine.codes = "linux", [None], {None: 200, OTHER: 403}
    monkeypatch.setattr(places, "os_name", lambda: machine.system)
    commands = places.bin_dir()  # on Windows the tools folder's own, not ~/.local/bin
    monkeypatch.setattr(places, "which", lambda n: str(commands / n) if (commands / n).is_file() else "/usr/bin/systemctl" if n == "systemctl" else None)
    monkeypatch.setattr(port, "health", lambda *_a: machine.answers[0])
    monkeypatch.setattr(port, "code", lambda _port=0, headers=None: machine.codes[(headers or {}).get("Origin")])
    monkeypatch.setattr(board, "sandboxed", lambda: False)
    monkeypatch.setattr(macos, "_sandbox", lambda _home: False)
    monkeypatch.setattr(node_js, "path", lambda: "/pkg/node")
    monkeypatch.setattr(detect, "python", lambda: "/usr/bin/python3")
    monkeypatch.delenv("AGENTIC_MERCY_WHITEBOARD", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(machine.home.parent))

    def unit(text: str = "# agentic-mercy excalidraw\n") -> None:
        board.unit_file().parent.mkdir(parents=True, exist_ok=True)
        board.unit_file().write_text(text, encoding="utf-8")

    def switch(value: str) -> None:
        (machine.claude / "settings.user.json").write_text('{"env": {"AGENTIC_MERCY_WHITEBOARD": "%s"}}' % value, encoding="utf-8")
    machine.port, machine.board, machine.setup, machine.unit, machine.switch = port, board, setup, unit, switch
    machine.command, machine.menu = commands / "excalidraw-canvas", setup.desktop_file()
    return machine


def node() -> str:
    found = shutil.which("node")
    said = subprocess.run([found, "--version"], capture_output=True, text=True).stdout if found else ""
    if not said or int(said.lstrip("v").split(".")[0]) < 20:
        pytest.skip("needs Node 20 or newer on the PATH")
    return found


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def aside(tmp_path, monkeypatch):
    """``(the stand-in, the installed program or None)``, the stand-in in the folders of the program, with a page and a font. Home, state, temp
    and log of the board then lie under tmp_path, so that a test writes nothing of the machine."""
    import excalidraw_run as board
    installed = board.program() / "server.js" if board.installed() else None  # looked up before HOME moves
    for name, folder in (("HOME", "home"), ("XDG_STATE_HOME", "state"), ("LOCALAPPDATA", "local"), ("LOG_FILE_PATH", "board.log")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    font = (b"\0\1\0\0" + struct.pack(">4H", 2, 0, 0, 0) + b"glyf" + struct.pack(">3L", 0, 44, 3) + b"head" + struct.pack(">3L", 0, 48, 200)
            + b"abc\0" + b"h" * 200)  # a TTF with two tables
    for name, data in {"program/dist/server.mjs": STAND_IN.encode(), "program/assets/fonts/Excalifont-Regular.ttf": font,
                       "program/dist/frontend/index.html": b'<html>\n<head>\n<script type="module" src="/x.js"></script>'}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    return tmp_path / "program" / "dist" / "server.mjs", installed


@contextlib.contextmanager
def serving(program: Path, *, account: str = ""):
    """``(port, process)`` of ``program``, started as the launcher starts the board. ``account``: JavaScript for the account number it believes
    to run as, which makes the test itself another account."""
    import excalidraw_run as board
    port, here = free_port(), Path.cwd()
    environ = board.env(port, here / "data")
    if account:
        believed(environ, here, account)
    server = subprocess.Popen([node(), str(program)], env=environ, cwd=here, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 30
        while time.monotonic() < end and server.poll() is None:
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=5):
                break
            time.sleep(0.1)
        assert server.poll() is None, "the server ended"
        yield port, server
    finally:
        server.kill()
        server.wait(timeout=10)


def believed(environ: dict, folder: Path, account: str) -> None:
    """The process started with ``environ`` takes itself for another account, before the guard is loaded."""
    (folder / "account.mjs").write_text(f"const own = process.getuid(); process.getuid = () => {account};\n", encoding="utf-8")
    environ["NODE_OPTIONS"] = f"--import={(folder / 'account.mjs').as_uri()} {environ['NODE_OPTIONS']}"
