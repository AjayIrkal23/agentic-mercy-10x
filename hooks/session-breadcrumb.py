#!/usr/bin/env python3
"""session-breadcrumb.py: Stop. Notes where this session stands, for the next session in the same repository, and ends a rate-limit
episode: a turn that finished means `scripts/restore_sessions.py` has nothing to resume here."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))


def main() -> int:
    payload = json.load(sys.stdin)
    if os.environ.get("CLAUDE_HOOK_DOCTOR"):
        return 0
    from lib import breadcrumb, platform as plat
    session = str(payload.get("session_id") or "")
    breadcrumb.write(payload.get("cwd") or ".", session, str(payload.get("last_assistant_message") or ""))
    if session:  # the same name as in stop-failure-log.py
        name = re.sub(r"[^A-Za-z0-9._-]", "_", session)[:120]
        (plat.state_dir() / f"{name}.stop-failure.json").unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
