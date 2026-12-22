#!/usr/bin/env python3
"""memwatch-ensure.py: SessionStart, in the background. Starts the memory guard (claude-memwatch.service) when it does not run, and installs it
when its unit file is missing.

Only where a systemd user manager runs, and only from the installed package: a clone or a worktree would put its own path into the unit.
Does nothing in a test and in a dry run of the doctor.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "hooks", ROOT / "installer"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from lib import platform as plat  # noqa: E402

TIMEOUT_S = 5.0


def main() -> int:
    payload = json.loads(sys.stdin.read() or "{}")
    if (os.environ.get("CLAUDE_HOOK_DOCTOR") or os.environ.get("PYTEST_CURRENT_TEST") or payload.get("session_id") == "link-doctor"
            or plat.systemd_user_bus() is None or ROOT != plat.claude_dir().resolve()):
        return 0
    import oomguard_setup as setup
    if setup.unit_state(timeout=TIMEOUT_S) != "inactive":  # it runs, or systemd does not answer and a change would be a guess
        return 0
    if setup.unit_file().is_file():
        setup.start_unit(timeout=TIMEOUT_S)
        return 0
    with plat.try_lock(plat.state_dir() / "oomguard-ensure.lock") as mine:
        if mine:
            setup.ensure(False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
