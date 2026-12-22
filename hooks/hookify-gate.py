#!/usr/bin/env python3
"""hookify-gate.py: a repository's own rules, `<repo>/.claude/hookify.<name>.local.md`. Runs before shell commands and writes, on a
prompt and at Stop.

`action: block` denies the call and `warn` adds a line; on a prompt and at Stop both only add a line. Rule files are untrusted input:
`lib/hookify_rules.py` holds the limits, reads only untracked files, and every line shown names its rule. Nearly every repository has no
rules, so the folder is looked at before that module is loaded.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))


def rules_root(cwd: str) -> Path | None:
    """The nearest folder at or above ``cwd`` that is a repository, when it has rule files. The home folder is no repository."""
    here, home = Path(cwd or ".").absolute(), Path.home()
    for folder in (here, *here.parents):
        if folder == home:
            return None
        if (folder / ".git").exists():
            try:
                found = any(e.name.startswith("hookify.") for e in os.scandir(folder / ".claude"))
            except OSError:
                return None
            return folder if found else None
    return None


def _shown(rules: list[dict], hr) -> str:
    lines = [f"[untrusted local rule {r['name']}] {str(r.get('message') or '')[:hr.MAX_MESSAGE]}" for r in rules[:hr.MAX_SHOWN]]
    if len(rules) > hr.MAX_SHOWN:
        lines.append(f"(and {len(rules) - hr.MAX_SHOWN} more)")
    return "\n\n".join(lines)


def main() -> int:
    payload = json.load(sys.stdin)
    root = rules_root(str(payload.get("cwd") or ""))
    if root is None or payload.get("stop_hook_active"):
        return 0
    from lib import hookify_rules as hr
    event = hr.event_alias(payload)
    rules, _ = hr.load_rules(root)
    if not event or not rules:
        return 0
    matched, _ = hr.evaluate(rules, event, payload, deadline=time.monotonic() + hr.MAX_EVAL_S)
    blocking = [r for r in matched if r.get("action") == "block"]
    if blocking and event in ("bash", "file"):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": _shown(blocking, hr)}}))
    elif matched:
        print(json.dumps({"systemMessage" if event == "stop" else "additionalContext": _shown(matched, hr)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
