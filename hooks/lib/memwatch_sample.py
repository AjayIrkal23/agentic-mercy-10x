"""memwatch_sample.py: what the memory guard sees: free memory, swap and pressure, and every process of the machine with its size.

`proc_root` is /proc, or a made-up tree in tests and rehearsals. Command lines are read only for the few processes that somebody asks about.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from lib import platform as plat

_INTERPRETER = re.compile(r"^(?:node|nodejs|bun|deno|python[\d.]*|sh|bash|zsh|dash)$")
_TAKES_VALUE = {"-r", "--require", "--import", "--loader", "--experimental-loader", "-C", "--conditions", "--env-file"}
_PROJECT_MARKS = ("package.json", "node_modules", "tsconfig.json")


def read_procs(proc_root="/proc") -> list[dict]:
    """One row per process of a user: pid, name, ppid, rss_mb, swap_mb, unit, uid."""
    out = []
    try:
        entries = [e.name for e in os.scandir(proc_root) if e.name.isdigit()]
    except OSError:
        return out
    for name in entries:
        fields = {}
        try:
            with open(os.path.join(proc_root, name, "status"), encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    key, _, val = line.partition(":")
                    if key in ("Name", "PPid", "VmRSS", "VmSwap", "Uid"):
                        fields[key] = val.strip()
        except OSError:
            continue
        if "VmRSS" not in fields:
            continue  # kernel thread
        try:
            row = {"pid": int(name), "name": fields.get("Name", "?"), "ppid": int(fields.get("PPid", "0").split()[0] or 0),
                   "rss_mb": int(fields["VmRSS"].split()[0]) // 1024, "swap_mb": int(fields.get("VmSwap", "0").split()[0]) // 1024,
                   "uid": int(fields.get("Uid", "-1").split()[0])}
        except (ValueError, IndexError):
            continue
        out.append({**row, "unit": plat.cgroup_of(row["pid"], proc_root)})
    return out


def size_of(p: dict) -> int:
    """Memory plus swap: under pressure the big ones are swapped out and look small."""
    return p["rss_mb"] + p.get("swap_mb", 0)


def chain(pid, by_pid: dict) -> list[int]:
    """The process, its parent, and so on up."""
    out, cur = [], pid
    while cur in by_pid and cur not in out and len(out) < 64:
        out.append(cur)
        cur = by_pid[cur].get("ppid")
    return out


def argv_of(pid: int, proc_root="/proc") -> list[str]:
    """The command line; [] when unreadable. A process that gave itself a title has one long argument."""
    try:
        with open(os.path.join(proc_root, str(pid), "cmdline"), "rb") as fh:
            raw = fh.read(4096)
    except OSError:
        return []
    return raw.decode("utf-8", "replace").rstrip("\0 ").split("\0") if raw.strip(b"\0 ") else []


def program_of(argv: list[str]) -> str:
    """The program and, behind an interpreter, its script. Not the other arguments: `rsync cargo /backup` is no build."""
    if not argv or not _INTERPRETER.match(argv[0].rsplit("/", 1)[-1]):
        return argv[0] if argv else ""
    rest = iter(argv[1:])
    for a in rest:
        if a in _TAKES_VALUE:
            next(rest, None)
        elif not a.startswith("-"):
            return f"{argv[0]} {a}"
    return argv[0]


def cwd_of(pid: int, proc_root="/proc") -> str:
    """The working folder ("... (deleted)" when it is gone); "" when unreadable."""
    try:
        return os.readlink(os.path.join(proc_root, str(pid), "cwd"))
    except OSError:
        return ""


def typed_at(pid: int, proc_root="/proc") -> float:
    """When somebody last typed into the terminal of this process, as `w` tells it; 0.0 without a terminal."""
    try:
        tty = os.readlink(os.path.join(proc_root, str(pid), "fd", "0"))
        return os.stat(tty).st_atime if tty.startswith("/dev/") and tty != "/dev/null" else 0.0
    except OSError:
        return 0.0


def in_project(cwd: str) -> bool:
    """A folder of a JavaScript project or below one. A deleted or unreadable folder cannot speak against it."""
    if not cwd or cwd.endswith(" (deleted)"):
        return True
    p = Path(cwd)
    return any((d / mark).exists() for d in (p, *list(p.parents)[:4]) for mark in _PROJECT_MARKS)


def top_by_name(procs: list[dict], n: int = 8) -> list[dict]:
    """The largest groups of processes with the same name in the same unit; `pid` is the largest one of the group."""
    groups: dict = {}
    for p in procs:
        g = groups.setdefault((p["name"], p.get("unit")), {"name": p["name"], "pid": p["pid"], "rss_mb": 0, "unit": p.get("unit"), "_m": 0})
        g["rss_mb"] += p["rss_mb"]
        if p["rss_mb"] > g["_m"]:
            g["_m"], g["pid"] = p["rss_mb"], p["pid"]
    rows = sorted(groups.values(), key=lambda g: -g["rss_mb"])[:n]
    return [{k: v for k, v in g.items() if k != "_m"} for g in rows]


def psi_trigger(proc_root: str):
    """Wakes the loop when processes waited 150 ms for memory within two seconds. None when the kernel or the account refuses."""
    try:
        import select
        fh = open(os.path.join(proc_root, "pressure", "memory"), "r+b", buffering=0)  # noqa: SIM115 - open as long as the service runs
        fh.write(b"some 150000 2000000\0")
        poller = select.poll()
        poller.register(fh.fileno(), select.POLLPRI)
        return fh, poller
    except (OSError, AttributeError, ImportError):
        return None


def sample(proc_root="/proc", top_n: int = 8) -> dict | None:
    """None when the system does not say how much memory is free."""
    s = plat.mem_probe(proc_root)
    if s is None:
        return None
    procs = read_procs(proc_root)
    return {**s, "procs": procs, "top": top_by_name(procs, top_n)}
