#!/usr/bin/env python3
"""run_contained.py <seconds> <memory MB> <command...>: runs one check of a project and lets nothing of it survive.

A test runner that crashes at its start can leave workers behind that have no parent any more and take gigabytes. So this process stands between
the hook and the command. Its first line of output is the exit code, or `timeout`, or `memory` when the cap was reached, or why the command could not
start; then comes the output. It answers after every process of the command has ended: when the command is done, crashed or took too long, and also
when the hook was killed, which it sees because its stdin closes. Who kills a hook usually kills its process tree, so on Linux and macOS this process
leaves that tree first.

Which processes belong to the command, and what caps their memory:
  mark       every process with this run's mark in its environment, also one that left the process group or the scope
  scope      Linux with systemd: every process in the scope that `lib/turn_env.py` made for this run, with a memory cap. If this process is killed
             too, systemd ends the scope after its RuntimeMaxSec
  job        Windows: a job object with a memory cap that ends all its processes when this one ends
Without a scope or a job (macOS, a container) the memory of the marked processes is added up every second, and more often near the cap, which a fast
command can pass for that moment.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

MARK = f"CLAUDE_CHECK={os.getpid()}-{time.time_ns()}"


def scope() -> Path | None:
    """The folder of this run's scope in the cgroup tree."""
    try:
        name = Path("/proc/self/cgroup").read_text(encoding="ascii").strip().rsplit("::", 1)[-1]
    except OSError:
        return None
    folder = Path("/sys/fs/cgroup" + name)
    return folder if re.search(r"/claude-check-[\w-]+\.scope$", name) and (folder / "cgroup.procs").is_file() else None


def in_scope(folder: Path) -> set[int]:
    try:
        return {int(pid) for pid in (folder / "cgroup.procs").read_text(encoding="ascii").split()} - {os.getpid()}
    except OSError:
        return set()


def ran_out_of_memory(folder: Path) -> bool:
    try:
        return bool(re.search(r"^oom_kill [1-9]", (folder / "memory.events").read_text(encoding="ascii"), re.M))
    except OSError:
        return False


def marked() -> set[int]:
    found = set()
    if Path("/proc/self/environ").exists():
        for environ in Path("/proc").glob("[0-9]*/environ"):
            try:
                if MARK.encode() in environ.read_bytes().split(b"\0"):
                    found.add(int(environ.parent.name))
            except OSError:
                continue
    else:  # macOS: `ps -E` adds the environment to the command
        for line in _ps("-axEww", "-o", "pid=,command="):
            if MARK in line.split():
                found.add(int(line.split(None, 1)[0]))
    return found


def memory_mb(pids: set[int]) -> int:
    return sum(int(kb) for kb in _ps("-o", "rss=", "-p", ",".join(map(str, pids)))) // 1024 if pids else 0


def _ps(*args: str) -> list[str]:
    try:
        return subprocess.run(["ps", *args], capture_output=True, encoding="utf-8", errors="replace").stdout.splitlines()
    except OSError:
        return []


def end_all(group: int, folder: Path | None) -> None:
    """Until none is left: a process can start another one between the look and the kill."""
    if os.name == "nt":
        return  # the job does it when this process ends
    try:
        os.killpg(group, signal.SIGKILL)
    except OSError:
        pass
    for _ in range(100):
        left = marked() | (in_scope(folder) if folder else set())
        if not left:
            return
        for pid in left:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.05)


def job(memory: int) -> None:
    """Puts this process, and so everything it starts, into a job that dies with it."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("i", ctypes.c_size_t), ("j", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    handle, limits = k32.CreateJobObjectW(None, None), Extended()
    limits.Basic.LimitFlags = 0x2000 | 0x0200  # end all processes when the last handle closes; memory of the whole job
    limits.JobMemoryLimit = memory << 20
    if not (handle and k32.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and k32.AssignProcessToJobObject(handle, k32.GetCurrentProcess())):
        raise OSError("no job object")  # without it nothing would end the leftovers, so the check does not start


def wait(proc: subprocess.Popen, seconds: float, memory: int, folder: Path | None) -> str:
    end, used, capped = time.monotonic() + seconds, 0, folder or os.name == "nt"
    while True:
        rest = max(0.0, end - time.monotonic())
        try:
            code = str(proc.wait(rest if capped else min(rest, 1 if used < memory / 3 else 0.2)))
        except subprocess.TimeoutExpired:
            if not capped and rest:
                used = memory_mb(marked())
                if used > memory:
                    return "memory"
                continue
            code = "timeout"
        return "memory" if folder and ran_out_of_memory(folder) else code


def main() -> int:
    seconds, memory, command = float(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
    if os.name == "nt":
        job(memory)
    elif os.fork():  # the parent of this process ends here, so the hook's tree no longer holds it
        os._exit(0)
    folder, (key, _, value) = scope(), MARK.partition("=")
    with tempfile.TemporaryFile() as out:  # a file, not a pipe: a leftover that keeps a pipe open would keep us waiting
        try:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, key: value},
                                    **({"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}))
        except OSError as exc:
            print(f"it could not start: {exc}", flush=True)
            os._exit(1)

        def give_up(*_) -> None:
            end_all(proc.pid, folder)
            if folder and ran_out_of_memory(folder):  # systemd may stop a whole scope after the kernel killed one process of it
                os.write(1, b"memory\n")
            os._exit(1)

        for name in ("SIGTERM", "SIGHUP", "SIGINT"):  # systemd stops the scope, or somebody this process
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), give_up)
        threading.Thread(target=lambda: give_up(sys.stdin.buffer.read()), daemon=True).start()
        code = wait(proc, seconds, memory, folder)
        end_all(proc.pid, folder)
        out.seek(max(0, out.seek(0, 2) - (8 << 20)))
        sys.stdout.buffer.write(code.encode() + b"\n" + out.read())
        sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
