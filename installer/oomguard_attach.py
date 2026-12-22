"""oomguard_attach.py: Claude sessions that already run move into a scope of their own, where one killed process does not end the
rest (``OOMPolicy=continue``). New sessions get theirs from ``bin/claude``. Linux with a systemd user manager only.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
from oomguard_unit import NO_MANAGER  # noqa: E402


def _status(proc_root: Path, pid: int) -> dict:
    out = {}
    try:
        with open(proc_root / str(pid) / "status", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                key, _, val = line.partition(":")
                if key in ("PPid", "Uid"):
                    out[key] = int(val.split()[0])
    except (OSError, ValueError, IndexError):
        pass
    return out


def _comm(proc_root: Path, pid: int) -> str:
    try:
        return (proc_root / str(pid) / "comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def live_roots(proc_root="/proc", uid=None) -> tuple[list[int], dict]:
    """(the first process of each session of this user, children map). A claude below another claude belongs to that session."""
    root = Path(proc_root)
    uid = os.getuid() if uid is None and hasattr(os, "getuid") else uid
    try:
        pids = [int(e.name) for e in os.scandir(root) if e.name.isdigit()]
    except OSError:
        return [], {}
    ppid, children, claude = {}, {}, set()
    for pid in pids:
        st = _status(root, pid)
        ppid[pid] = st.get("PPid", 0)
        children.setdefault(ppid[pid], []).append(pid)
        if st.get("Uid") == uid and _comm(root, pid) == "claude":
            claude.add(pid)
    return [pid for pid in sorted(claude) if not claude & _ancestors(pid, ppid)], children


def _ancestors(pid: int, ppid: dict) -> set[int]:
    seen, cur = set(), ppid.get(pid, 0)
    while cur > 1 and cur not in seen:
        seen.add(cur)
        cur = ppid.get(cur, 0)
    return seen - {pid}


def _tree(pid: int, children: dict) -> list[int]:
    out, todo = [], [pid]
    while todo:
        cur = todo.pop(0)
        if cur not in out:
            out.append(cur)
            todo.extend(sorted(children.get(cur, [])))
    return out


def attach_live(dry: bool, *, run=None, proc_root="/proc", bus=..., uid=None) -> list[str]:
    run = run or plat.run
    bus = plat.systemd_user_bus() if bus is ... else bus
    if plat.IS_WINDOWS or bus is None:
        return [NO_MANAGER]
    roots, children = live_roots(proc_root, uid)
    rows = []
    for pid in roots:
        scope = plat.cgroup_of(pid, proc_root)
        if not scope:
            rows.append(f"attach pid {pid}: SKIP(no cgroup)")
            continue
        out = (getattr(run(["systemctl", "--user", "show", scope, "-p", "OOMPolicy"], timeout=5), "stdout", "") or "")
        if out.strip().partition("=")[2].strip() == "continue":
            rows.append(f"attach pid {pid}: SKIP(already continue)")
            continue
        pids = _tree(pid, children)
        if dry:
            rows.append(f"attach pid {pid}: WOULD-ATTACH ({len(pids)} pids)")
            continue
        cmd = ["busctl", "--user", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
               "org.freedesktop.systemd1.Manager", "StartTransientUnit", "ssa(sv)a(sa(sv))",
               f"claude-safe-{pid}.scope", "fail", "3", "PIDs", "au", str(len(pids)), *[str(p) for p in pids],
               "OOMPolicy", "s", "continue", "ManagedOOMPreference", "s", "avoid", "0"]
        rc = getattr(run(cmd, timeout=10), "returncode", 1)
        rows.append(f"attach pid {pid}: " + (f"MOVED ({len(pids)} pids)" if rc == 0 else f"WARN(rc={rc})"))
    return rows
