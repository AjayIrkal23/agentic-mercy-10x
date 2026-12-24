"""excalidraw_port.py: what answers on the whiteboard's port, whose it is, and who holds the lock of its drawings. The launcher, the setup and
the doctor ask here. Pure standard library.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import socket
import struct
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import places  # noqa: E402

PORT = 3939  # 3000 stays free for projects
BOARD = re.compile(r"mcp-excalidraw-server[\\/]dist[\\/]server\.js")


def url(port: int = PORT) -> str:
    return f"http://127.0.0.1:{port}"


def windows_listeners(table: bytes, port: int) -> set[int]:
    """The processes that listen on 127.0.0.1:``port``, from a MIB_TCPTABLE_OWNER_PID: a count, then rows of state, address, port, far end, process."""
    rows = struct.iter_unpack("<6L", table[4:4 + 24 * int.from_bytes(table[:4], "little")])
    return {row[5] for row in rows if row[1] == 0x0100007F and socket.ntohs(row[2] & 0xFFFF) == port}


def _mine_on_windows(port: int) -> bool:
    """By the account in the token of the process that listens. The token of another account's process does not open: the same answer."""
    import ctypes  # noqa: PLC0415
    from ctypes import byref, c_void_p, wintypes  # noqa: PLC0415
    net, k32, adv = (ctypes.WinDLL(name) for name in ("iphlpapi", "kernel32", "advapi32"))
    k32.GetCurrentProcess.restype = k32.OpenProcess.restype = c_void_p
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = adv.GetLengthSid.argtypes = [c_void_p]
    adv.OpenProcessToken.argtypes = [c_void_p, wintypes.DWORD, c_void_p]
    adv.GetTokenInformation.argtypes = [c_void_p, ctypes.c_int, c_void_p, wintypes.DWORD, c_void_p]

    def account(process) -> bytes:
        token, size, data = c_void_p(), wintypes.DWORD(), ctypes.create_string_buffer(256)
        if not process or not adv.OpenProcessToken(process, 8, byref(token)):  # TOKEN_QUERY
            return b""
        try:
            if not adv.GetTokenInformation(token, 1, data, len(data), byref(size)):  # TokenUser: starts with a pointer to the account's id
                return b""
            sid = c_void_p.from_buffer(data).value
            return ctypes.string_at(sid, adv.GetLengthSid(sid))
        finally:
            k32.CloseHandle(token)

    def owner(pid: int) -> bytes:
        process = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        try:
            return account(process)
        finally:
            if process:
                k32.CloseHandle(process)
    table = ctypes.create_string_buffer(1 << 20)
    if net.GetExtendedTcpTable(table, byref(wintypes.DWORD(len(table))), False, 2, 3, 0) != 0:  # AF_INET, TCP_TABLE_OWNER_PID_LISTENER
        return False
    pids, me = windows_listeners(table.raw, port), account(k32.GetCurrentProcess())
    return bool(pids and me) and all(owner(pid) == me for pid in pids)


def listener_is_mine(port: int = PORT, run=plat.run) -> bool:
    """The kernel says whose process listens on the port: what a board says about itself can be made up. Not known counts as no."""
    system = places.os_name()
    try:
        if system == "windows":
            return _mine_on_windows(port)
        if system == "linux":
            rows = [line.split() for line in Path("/proc/net/tcp").read_text(encoding="ascii").splitlines()]
            owners = {row[7] for row in rows if row[1] == f"0100007F:{port:04X}" and row[3] == "0A"}
        else:  # lsof shows an account only its own processes
            said = run(["/usr/sbin/lsof", "-nP", "-a", f"-iTCP@127.0.0.1:{port}", "-sTCP:LISTEN", "-Fu"], timeout=15).stdout or ""
            owners = {line[1:] for line in said.splitlines() if line.startswith("u")}
    except (OSError, ValueError, IndexError):
        return False
    return owners == {str(os.getuid())}


def health(port: int = PORT, timeout: float = 2.0, answer: float = 10.0):
    """What answers on the port: the ``/health`` of a board of this account, False for anything else (another program, somebody else's board, one
    whose owner is not known), None for nothing. A program of this account gets ``answer`` seconds: a board on a busy computer is slow."""
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)  # never through a proxy
    try:
        con.connect()
    except OSError:
        return None
    try:
        if not listener_is_mine(port):
            return False
        con.sock.settimeout(answer)
        con.request("GET", "/health")
        data = json.loads(con.getresponse().read(65536))
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        con.close()
    return data if isinstance(data, dict) and data.get("service") == "mcp-excalidraw-canvas" else False


def unguarded(port: int = PORT) -> bool:
    """The board there was not started by the package: it answers other websites."""
    return code(port, {"Origin": "https://other.example"}) == 200


def code(port: int = PORT, headers: dict | None = None) -> int:
    """The status of a request for the drawing; 0 without an answer."""
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        con.request("GET", "/api/elements", headers=headers or {})
        return con.getresponse().status
    except (OSError, http.client.HTTPException):
        return 0
    finally:
        con.close()


def process_command(pid: int, run=plat.run) -> str | None:
    """The command line of a process; "" when this number has none, None when the system does not tell."""
    if places.os_name() == "windows":
        cp = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                 timeout=30)
        return (cp.stdout or "").strip() if cp.returncode == 0 else None
    if Path("/proc/self/cmdline").is_file():
        try:
            return Path(f"/proc/{int(pid)}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        except FileNotFoundError:
            return ""
        except OSError:
            return None
    cp = run(["ps", "-p", str(int(pid)), "-o", "command="], timeout=15)
    return (cp.stdout or "").strip() if cp.returncode in (0, 1) else None


def clear_stale_lock(data: Path, run=plat.run) -> None:
    """After a power cut the lock of the last run is still there, and its process number can belong to another program by now: the server
    would refuse to start. The lock of a board that runs stays: its command line says so, or it answers with that number."""
    folder = data / "canvas-state.lock"
    owners = sorted(folder.glob("owner-*.json"))
    if not owners:
        return
    answers = (health() or {}).get("pid")
    for owner in owners:
        try:
            pid = int(json.loads(owner.read_text(encoding="utf-8"))["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            if time.time() - owner.stat().st_mtime < 10:  # a board may be writing it right now
                return
            pid = 0
        if pid > 0:
            command = None if answers == pid else process_command(pid, run)
            if command is None or BOARD.search(command):
                return
        owner.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        folder.rmdir()
