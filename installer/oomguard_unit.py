"""oomguard_unit.py: the service ``claude-memwatch``: is it there, does it run, and does it run today's code?

``oomguard_setup`` installs it, ``hooks/memwatch-ensure.py`` starts it, the doctor reports on it; all three ask here.
Pure standard library.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402

UNIT = "claude-memwatch"
NO_MANAGER = "SKIP: no systemd user manager"
HOOK_TIMEOUT = 5.0
# what the service reads: a file newer than the running process means that it still runs the old code
CODE = ("hooks/tools/memwatch.py", "hooks/memwatch.config.json", "hooks/lib/memwatch_*.py", "hooks/lib/oomguard_config.py", "hooks/lib/limit_resume.py",
        "hooks/lib/transcript_file.py", "hooks/lib/gate_state.py", "hooks/session-ledger.py", "hooks/lib/twin_session.py", "hooks/lib/platform.py",
        "hooks/lib/hook_telemetry.py")


def verb(run, *args, timeout: float = 30) -> tuple[int, str]:
    cp = run(["systemctl", "--user", *args], timeout=timeout)
    return getattr(cp, "returncode", 1), (getattr(cp, "stdout", "") or "").strip()


def unit_file(home=None) -> Path:
    return Path(home or Path.home()) / ".config" / "systemd" / "user" / f"{UNIT}.service"


def unit_state(*, run=None, which=None, bus=..., timeout: float = HOOK_TIMEOUT) -> str:
    """'active', 'inactive' or 'unknown'. Unknown (no user manager, no systemctl, or one that hangs or cannot start) says
    nothing about the service, so nobody installs or starts anything on it."""
    run = run or plat.run
    bus = plat.systemd_user_bus() if bus is ... else bus
    if plat.IS_WINDOWS or bus is None or not (which or shutil.which)("systemctl"):
        return "unknown"
    rc, out = verb(run, "is-active", UNIT, timeout=timeout)
    if rc in (124, 127):  # plat.run: timed out, could not start
        return "unknown"
    return "active" if out == "active" else "inactive"


def start_unit(*, run=None, timeout: float = HOOK_TIMEOUT) -> int:
    return verb(run or plat.run, "start", UNIT, timeout=timeout)[0]


def bring_up(run, dry: bool, changed: bool = False) -> str:
    """Enable and start the service; restart a running one when its unit file changed."""
    enabled = verb(run, "is-enabled", UNIT, timeout=10)[1] == "enabled"
    active = verb(run, "is-active", UNIT, timeout=10)[1] == "active"
    if enabled and active:
        if not changed:
            return f"{UNIT}: OK"
        if dry:
            return f"{UNIT}: WOULD-RESTART"
        rc, _ = verb(run, "try-restart", UNIT, timeout=60)
        return f"{UNIT}: " + ("RESTARTED" if rc == 0 else f"WARN(try-restart rc={rc})")
    if dry:
        return f"{UNIT}: WOULD-ENABLE"
    rc, _ = verb(run, "enable", "--now", UNIT, timeout=60)
    return f"{UNIT}: " + ("ENABLED" if rc == 0 else "WARN(enable failed)")


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _started_at(run, proc_root) -> float | None:
    """When the service's process started, from /proc: systemctl prints a date in the language of the user."""
    pid = verb(run, "show", UNIT, "-p", "MainPID", timeout=5)[1].rpartition("=")[2].strip()
    if not pid.isdigit() or pid == "0":
        return None
    try:
        with open(Path(proc_root) / "stat", encoding="utf-8") as fh:
            boot = next(int(ln.split()[1]) for ln in fh if ln.startswith("btime "))
        with open(Path(proc_root) / pid / "stat", encoding="utf-8") as fh:
            after_name = fh.read().rsplit(")", 1)[1].split()
        return boot + int(after_name[19]) / os.sysconf("SC_CLK_TCK")  # field 22: ticks since boot
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def code_newer_than_daemon(run, root: Path, proc_root="/proc") -> bool | None:
    """True when the service runs older code than the files on disk; None when it does not run."""
    started = _started_at(run, proc_root)
    return None if started is None else max(_mtime(f) for name in CODE for f in [Path(root) / name, *Path(root).glob(name)]) > started


def _tier() -> str:
    try:
        from lib import memwatch_state as mws  # noqa: PLC0415
        return mws.read().raw_level or "ok"
    except Exception:  # noqa: BLE001
        return "ok"


def restart_if_stale(run, root: Path, proc_root) -> str | None:
    """Old code still running: restart, but never while the memory is critical. None: the service does not run."""
    stale = code_newer_than_daemon(run, root, proc_root)
    if stale is None:
        return None
    if not stale:
        return "memwatch-code: OK(current)"
    if _tier() == "crit":
        return "memwatch-code: SKIP(crit: restart later)"
    rc, _ = verb(run, "restart", UNIT, timeout=20)
    return "memwatch-code: " + ("RESTARTED" if rc == 0 else f"WARN(restart rc={rc})") + "(code newer than daemon)"
