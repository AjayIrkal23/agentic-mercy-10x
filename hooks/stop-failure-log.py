#!/usr/bin/env python3
"""stop-failure-log.py: StopFailure link (a turn ended on an API error).

Every call leaves one telemetry row (error and session, never text). A usage limit in the main conversation of a session that stays
open also writes ``state/<sid>.stop-failure.json`` {sid, reason, ts, resume_at, cwd, transcript}, so that the session can go on after the
reset even when its process is gone by then (lib/limit_resume.py). Launches nothing. Exit 0 always.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HOOK_DIR = Path(__file__).resolve().parent
if str(HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(HOOK_DIR))

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "null")
    except ValueError:
        payload = None
    print("{}")
    if not isinstance(payload, dict) or os.environ.get("CLAUDE_HOOK_DOCTOR"):
        return 0
    sid = _UNSAFE.sub("_", str(payload.get("session_id") or "unknown"))[:120]
    err = str(payload.get("error") or "unknown")[:60]
    try:
        from lib import hook_telemetry
        hook_telemetry.record("StopFailure", "stop-failure-log", error=err, session=sid)
    except Exception:  # noqa: BLE001
        pass
    from lib import limit_resume
    if err != "rate_limit" or payload.get("agent_id") or limit_resume.session_kind() == "print":
        return 0
    from lib import platform as plat
    now = time.time()
    text = f"{payload.get('error_details') or ''} {payload.get('last_assistant_message') or ''}"
    plat.atomic_write(plat.state_dir() / f"{sid}{limit_resume.SUFFIX}", json.dumps({
        "sid": sid, "reason": err, "ts": round(now, 3), "resume_at": limit_resume.parse_reset(text, now),
        "cwd": str(payload.get("cwd") or ""), "transcript": str(payload.get("transcript_path") or "")}, indent=1))
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - fail open
        pass
    sys.exit(0)
