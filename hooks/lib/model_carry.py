"""model_carry.py: what the owner set goes along when Claude Code gives the same window a new session id (`/clear`, `/branch`).

"Opus only" holds until he changes it, and neither command changes it. The hook input names only the new id, so every SessionStart notes
which session its process has: <state>/model-modes/process/<pid>.json. A process that starts anew overwrites what an older one with its
number left. A branch is the same conversation and keeps the model of the running task, too; after `/clear` a new task begins.
"""
from __future__ import annotations

import json
import os

from lib import model_state as ms
from lib import platform as plat


def follow(session_id: str, cwd: object, source: str) -> None:
    """SessionStart: takes over what he set in the session that this process had until now."""
    pid = os.environ.get("CLAUDE_PID", "")  # Claude Code sets it for every hook command
    if not session_id or not pid.isdigit() or os.environ.get("CLAUDE_HOOK_DOCTOR") and not os.environ.get("CLAUDE_HOOK_STATE_DIR"):
        return
    path = ms.state_dir() / "model-modes" / "process" / f"{pid}.json"
    before = ms.load(path).get("sid")
    if before == session_id:
        return
    if before and source in ("clear", "fork"):
        old = ms.load(ms._session_file(before))
        keep = {k: old.get(k) for k in ms.SLOTS}
        if source == "clear":
            keep = {k: v for k, v in keep.items() if k in ("only", "effort", "levels") and (v or {}).get("until") != "task"}
            keep["bans"] = [b for b in old.get("bans") or [] if not b["task"]] or None
        if any(keep.values()):
            ms._change(ms._session_file(session_id), ms.repo_key(cwd), lambda d: d.update(keep))
    plat.atomic_write(path, json.dumps({"sid": session_id}) + "\n")


__all__ = ["follow"]
