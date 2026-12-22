"""index_run.py: how an index builder runs: one at a time per machine, at low priority, only when there is room, and under a memory
cap where the system has one. When it takes too long, everything it started ends with it."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from . import coverage as cov
from . import platform as plat
from .scrub import scrub

BATCH_TIMEOUT_S = 900        # one step without an end is stuck; a normal one takes 10 to 60 s
MACHINE_WAIT_S = 3600
CAP = ("MemoryHigh=3G", "MemoryMax=4G", "MemorySwapMax=0", "CPUWeight=20", "IOWeight=20")
SPARE_MB = 1000              # stays free for everything else
SPARE_DISK_MB = 3000


class Stop(Exception):
    """Not now (memory, disk, another builder); nothing is wrong."""


class Failed(Exception):
    """An engine call failed; the message holds the end of its output."""


class Damaged(Failed):
    """An engine cannot read its own index any more, for instance after a power cut."""

    def __init__(self, text: str, repo_id: str = ""):
        super().__init__(text)
        self.repo_id = repo_id


@contextmanager
def lock(path: Path, wait: float = 0):
    """Yields True when this process holds the lock, False when another one kept it for `wait` seconds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+b")
    end, held = time.monotonic() + wait, False
    try:
        while not held:
            try:
                if plat.IS_WINDOWS:
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except OSError:
                if time.monotonic() >= end:
                    break
                time.sleep(2)
        yield held
    finally:
        fh.close()


def step_aside() -> None:
    """Low priority for this process and for everything it starts."""
    try:
        if plat.IS_WINDOWS:
            import ctypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)  # below normal; children inherit it
        else:
            os.nice(19)
    except (OSError, AttributeError):
        pass


def pressed() -> bool:
    """The memory guard of this machine asks everybody to hold back."""
    try:
        from . import memwatch_state
        return memwatch_state.read(stale_s=30).level != "ok"
    except Exception:  # noqa: BLE001 - no guard on this machine
        return False


def obstacle(need_mb: int) -> str:
    """Why a step that will use about `need_mb` has to wait; "" when there is room."""
    free = (plat.mem_probe() or {}).get("mem_available_mb")
    if pressed() or (free is not None and free < need_mb + SPARE_MB):
        return f"memory: about {need_mb} MB needed, {free if free is not None else '?'} MB free"
    disk = shutil.disk_usage(Path.home()).free >> 20
    return "" if disk >= SPARE_DISK_MB else f"disk: only {disk} MB free"


def server_env(server: str, **extra) -> dict:
    """The environment of the MCP server (its ollama address), which a process started by a hook does not have."""
    env = dict(os.environ)
    try:
        own = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8"))["mcpServers"][server]["env"]
        env.update({k: v for k, v in own.items() if isinstance(v, str)})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return {**env, **extra}


def _scoped(cmd: list, name: str) -> list:
    """`cmd` in a systemd scope of its own, so that an overrun ends the builder and not the session. memwatch finds builders by
    the prefix `claude-index-`."""
    if not shutil.which("systemd-run") or plat.systemd_user_bus() is None:
        return cmd
    unit = f"claude-index-{name}-{os.getpid()}-{time.monotonic_ns()}"
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--unit", unit, *(x for m in CAP for x in ("-p", m)), *cmd]


def _end(proc, hard: bool) -> None:
    """End the process group of `proc`, also what the engine started itself."""
    try:
        if plat.IS_WINDOWS:
            plat.kill_tree(proc.pid)
        else:
            os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
    except OSError:
        pass  # nobody left


def run(cmd: list, env: "dict | None", timeout: float) -> tuple:
    """(exit code, stdout, stderr). Nothing that `cmd` started is left when this returns. It never runs in the repository: a
    Python that starts itself again with `-m` takes modules from the working folder, and somebody else may have written those."""
    cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
    env = {**(os.environ if env is None else env), "PYTHONSAFEPATH": "1"}
    try:
        proc = plat.popen_new_group(cmd, cwd=Path(__file__).resolve().parents[1], env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        return 127, "", str(exc)
    tries = 0
    try:
        while True:
            try:
                out, err = proc.communicate(timeout=timeout if not tries else 20)
                break
            except subprocess.TimeoutExpired:
                tries += 1
                _end(proc, hard=tries > 1)
    finally:
        _end(proc, hard=True)
    text = [b.decode("utf-8", "replace") for b in (out, err)]
    return (124, text[0], f"no end after {timeout:.0f} s") if tries else (proc.returncode, *text)


def engine(name: str, cmd: list, env: dict, need_mb: int, timeout: float = BATCH_TIMEOUT_S, lane: str = "machine",
           wait: float = MACHINE_WAIT_S) -> str:
    """Run one engine command, one per `lane` and machine at a time; its output. Raises Stop or Failed."""
    with lock(cov.state_path("x").parent / f"{lane}.lock", wait) as mine:
        why = obstacle(need_mb) if mine else "another repository is being indexed"
        if why:
            raise Stop(why)
        code, out, err = run(_scoped(cmd, name), env, timeout)
    if code and pressed():
        raise Stop("the memory guard ended the step")
    if code:
        said = "\n".join(ln for ln in err.splitlines() if not ln.startswith("Deprecated:")).strip()
        raise Failed(scrub(f"exit {code}: {said or out.strip()}")[-400:])
    return out
