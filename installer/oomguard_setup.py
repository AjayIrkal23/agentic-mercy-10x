#!/usr/bin/env python3
"""oomguard_setup.py: installs the memory guard for this user on Linux: no sudo, nothing to approve, safe to repeat.

  ~/.config/systemd/user.conf.d/10-oom.conf        DefaultOOMPolicy=continue: one killed process does not end its whole scope
  ~/.config/systemd/user/claude-memwatch.service   watches the memory (``oomguard_unit``)
  ~/.config/systemd/user/claude-restore.service    brings sessions back after a restart of the machine
  linger                                           the user's services start at boot and survive a logout
  sessions that already run                        get a scope of their own (``oomguard_attach``)

The files come from hooks/tools/oomguard/. One without the marker ``agentic-mercy oomguard`` is the user's and is kept. The private
``oomguard.local.json`` switches parts off (``"linger": false``, ``"restore_enabled": false``). ``--dry-run`` (the default) changes
nothing, ``--apply`` does it. Without a systemd user manager (Windows, macOS, a container) there is one SKIP row. The installer, the
daily run and hooks/memwatch-ensure.py call this. Design: docs/OOM-GUARD.md.
"""
from __future__ import annotations

import argparse
import getpass
import os
import shutil
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for _p in (str(_HERE), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from lib import oomguard_config as ogc  # noqa: E402
from lib import platform as plat  # noqa: E402
from oomguard_attach import attach_live  # noqa: E402
from oomguard_unit import (  # noqa: E402,F401 (the hook and the doctor find these here)
    NO_MANAGER, bring_up, code_newer_than_daemon, restart_if_stale, start_unit, unit_file, unit_state, verb)
import receipt  # noqa: E402

MARK = "agentic-mercy oomguard"
SKIP_RC = 3  # main(): nothing to do here, which is not a failure
_CHANGED = ("CREATED", "UPDATED")
LINGER_DIR = Path("/var/lib/systemd/linger")  # one file per lingering user, readable without a session or sudo


def _render(text: str, root: Path) -> str:
    for key, value in {"PY": plat.python_exe(), "HOOKS": str(root / "hooks"), "CLAUDE_DIR": str(root)}.items():
        text = text.replace("{" + key + "}", value)
    return text


def _ensure_file(path: Path, wanted: str, dry: bool, label: str, kept: str) -> str:
    old = path.read_text(encoding="utf-8", errors="replace") if path.exists() else None
    if old is not None and old != wanted and MARK not in old:
        return f"{label}: KEPT ({kept})"
    done = "CREATED" if old is None else "PRESENT" if old == wanted else "UPDATED"
    if dry:
        return f"{label}: " + {"CREATED": "WOULD-CREATE", "UPDATED": "WOULD-UPDATE"}.get(done, done)
    if done != "PRESENT":
        path.parent.mkdir(parents=True, exist_ok=True)
        if not plat.atomic_write(path, wanted):
            return f"{label}: WARN(write failed)"
    receipt.know("unit", str(path))
    return f"{label}: {done}"


def _restore(run, dry: bool, root: Path, local_cfg: Path) -> str:
    if not (root / "scripts" / "restore_sessions.py").exists():
        return "claude-restore: SKIP(restore_sessions.py absent)"
    enabled = verb(run, "is-enabled", "claude-restore", timeout=10)[1] == "enabled"
    if ogc.restore_enabled(local_cfg):
        if enabled:
            return "claude-restore: OK"
        if dry:
            return "claude-restore: WOULD-ENABLE"
        return "claude-restore: " + ("ENABLED" if verb(run, "enable", "claude-restore")[0] == 0 else "WARN(enable failed)")
    if not enabled:
        return "claude-restore: DISABLED"
    if dry:
        return "claude-restore: WOULD-DISABLE"
    rc, _ = verb(run, "disable", "--now", "claude-restore")
    return "claude-restore: " + ("DISABLED" if rc == 0 else f"WARN(rc={rc})")


def _user() -> str:
    return os.environ.get("USER") or getpass.getuser()


def _linger(run, dry: bool, which, home: Path, linger_dir: Path = LINGER_DIR, user: str | None = None) -> str:
    """Switching it on for oneself needs no sudo."""
    if not ogc.linger_wanted(home / ".claude" / "oomguard.local.json"):
        return "linger: SKIP(oomguard.local.json)"
    user = user or _user()
    if (Path(linger_dir) / user).exists():
        return "linger: OK"
    if not which("loginctl"):
        return "linger: SKIP(no loginctl)"
    if dry:
        return "linger: WOULD-ENABLE"
    rc = getattr(run(["loginctl", "enable-linger", user], timeout=15), "returncode", 1)
    if rc == 0:
        receipt.add("linger", user)
    return "linger: ENABLED" if rc == 0 else f"linger: WARN(rc={rc}; run: sudo loginctl enable-linger {user})"


def _foreign_home(home: Path) -> bool:
    """The systemd user manager reads the account's real home; a throwaway one must not drive it."""
    try:
        import pwd  # noqa: PLC0415
        real = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
    except Exception:  # noqa: BLE001  (Windows, an unusual user database)
        return False
    return Path(home).resolve() != real


def _sandboxed(home: Path, bus_injected: bool) -> bool:
    """AGENTIC_MERCY_SANDBOX=1, or a foreign home on the real user bus (a test passes a bus of its own)."""
    return os.environ.get("AGENTIC_MERCY_SANDBOX") == "1" or (not bus_injected and _foreign_home(home))


def ensure(dry: bool = False, *, home=None, run=None, which=None, bus=..., root=None, proc_root="/proc",
           uid=None, linger_dir: Path = LINGER_DIR) -> list[str]:
    """One row per part. In a sandbox the files are written, but no systemctl or busctl runs."""
    home, root = Path(home or Path.home()), Path(root or _ROOT)
    run, which = run or plat.run, which or shutil.which
    sandbox = _sandboxed(home, bus is not ...)
    bus = plat.systemd_user_bus() if bus is ... else bus
    if plat.IS_WINDOWS or bus is None or not which("systemctl"):
        return [NO_MANAGER]
    templates, folder = root / "hooks" / "tools" / "oomguard", home / ".config" / "systemd"
    rows = [_ensure_file(folder / "user.conf.d" / "10-oom.conf", (templates / "10-oom.conf").read_text(encoding="utf-8"), dry,
                         "drop-in 10-oom.conf", "user file differs; wanted DefaultOOMPolicy=continue")]
    rows += [_ensure_file(folder / "user" / unit, _render((templates / unit).read_text(encoding="utf-8"), root), dry, f"unit {unit}",
                          "user unit") for unit in ("claude-memwatch.service", "claude-restore.service")]
    if sandbox:
        return rows + [f"{part}: SKIP(sandbox)" for part in ("systemctl daemon-reload", "claude-memwatch", "claude-restore", "linger", "attach")]
    if dry:
        rows.append("systemctl daemon-reload: " + ("WOULD-RUN" if any("WOULD-" in r for r in rows) else "OK"))
    elif any(r.endswith(_CHANGED) for r in rows):
        rc, _ = verb(run, "daemon-reload")
        rows.append("systemctl daemon-reload: " + ("OK" if rc == 0 else f"WARN(rc={rc})"))
    else:
        rows.append("systemctl daemon-reload: OK(nothing changed)")
    # after the reload, so that the new unit and the new policy count
    rows.append(bring_up(run, dry, changed=rows[1].endswith((*_CHANGED, "WOULD-CREATE", "WOULD-UPDATE"))))
    if not dry and (stale := restart_if_stale(run, root, proc_root)):
        rows.append(stale)
    rows.append(_restore(run, dry, root, home / ".claude" / "oomguard.local.json"))
    rows.append(_linger(run, dry, which, home, linger_dir))
    return rows + attach_live(dry, run=run, proc_root=proc_root, bus=bus, uid=uid)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install the memory guard for this user (docs/OOM-GUARD.md)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="make the changes")
    g.add_argument("--dry-run", action="store_true", help="print what would change (default)")
    args = ap.parse_args(argv)
    rows: list[str] = []
    try:
        rows = ensure(dry=not args.apply)
        print("\n".join(rows))
    except Exception as exc:  # noqa: BLE001 - the installer never fails on the guard
        print(f"oomguard: WARN({type(exc).__name__}: {exc})")
    return SKIP_RC if rows and rows[-1] == NO_MANAGER else 0


if __name__ == "__main__":
    sys.exit(main())
