#!/usr/bin/env python3
"""detect.py: this machine: its system, its memory, and the Python every hook will run on.

The interpreter is written into settings.json as an absolute path, because ``python3`` means something else as soon as
the user installs conda or starts Claude Code from the Dock. So the choice has to be stable: the one settings.json already
names while it still works, then the system's own (Linux), then the one running this file (on a Mac the installer brings
its own through uv; ``/usr/bin/python3`` there is 3.9 or a dialog). Pure standard library.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_HOOKS = Path(__file__).resolve().parents[1] / "hooks"
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))
from lib import platform as plat  # noqa: E402
import places  # noqa: E402

os_name = places.os_name
MIN_PYTHON = (3, 10)
MOUNTS = Path("/proc/mounts")


def _in_settings() -> str:
    """The interpreter the rendered hooks name today ("" when none, or an older style without a path)."""
    try:
        hooks = json.loads((plat.claude_dir() / "settings.json").read_text(encoding="utf-8")).get("hooks") or {}
    except (OSError, ValueError, AttributeError):
        return ""
    for groups in hooks.values():
        for hook in (h for g in groups if isinstance(g, dict) for h in g.get("hooks") or []):
            if "hooks/dispatch.py" in str(hook.get("args") or "") and os.path.isabs(str(hook.get("command") or "")):
                return hook["command"]
    return ""


def python_version(exe: str) -> tuple[int, int]:
    if exe == sys.executable:
        return sys.version_info[:2]
    try:
        out = subprocess.run([exe, "-c", "import sys;print(*sys.version_info[:2])"], capture_output=True, text=True,
                             encoding="utf-8", timeout=20, check=False, **plat.no_window_kwargs()).stdout.split()
        return int(out[0]), int(out[1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return 0, 0


def python() -> str:
    running = str(getattr(sys, "_base_executable", None) or sys.executable)
    candidates = [_in_settings(), "/usr/bin/python3" if os_name() == "linux" else "", running]
    for exe in candidates:
        if exe and os.path.isfile(exe) and python_version(exe) >= MIN_PYTHON:
            return exe.replace("\\", "/") if plat.IS_WINDOWS else exe
    return running.replace("\\", "/") if plat.IS_WINDOWS else running


def memory_mb() -> int:
    """All memory of this machine in MB; 0 when unknown."""
    try:
        if os_name() == "linux":
            text = Path("/proc/meminfo").read_text(encoding="ascii", errors="replace")
            return int(re.search(r"MemTotal:\s+(\d+)", text).group(1)) // 1024  # type: ignore[union-attr]
        if os_name() == "darwin":
            return int(plat.run(["sysctl", "-n", "hw.memsize"], timeout=10).stdout) // (1 << 20)
        import ctypes  # noqa: PLC0415  (Windows)

        class _Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("rest", ctypes.c_ulonglong * 6)]
        st = _Status(length=ctypes.sizeof(_Status))
        return st.total // (1 << 20) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) else 0
    except (OSError, ValueError, AttributeError):
        return 0


def in_memory(folder: str) -> bool:
    """``folder`` lies in a file system that is kept in memory. Asked on Linux only."""
    real, mount, kind = os.path.realpath(folder) + "/", "", ""
    try:
        for row in MOUNTS.read_text(encoding="utf-8", errors="replace").splitlines():
            point, fs = row.split()[1:3]
            if real.startswith(point.rstrip("/") + "/") and len(point) >= len(mount):  # of two at one place the later counts
                mount, kind = point, fs
    except (OSError, ValueError):
        return False
    return kind in ("tmpfs", "ramfs")


@dataclass
class Env:
    os_name: str
    python: str
    node: str
    git: bool
    claude: bool
    uv: bool


def detect() -> Env:
    return Env(os_name(), python(), places.which("node") or "", bool(places.which("git")), bool(places.which("claude")),
               bool(places.which("uv")))


if __name__ == "__main__":
    print(detect())
