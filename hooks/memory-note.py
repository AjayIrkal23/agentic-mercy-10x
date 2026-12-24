#!/usr/bin/env python3
"""memory-note.py: PreToolUse fact for heavy work while the machine is almost out of memory.

Speaks only at the level `crit` of `state/mem-pressure.json` (written by the memory guard), and once per agent in ten minutes. It never
stops a call: the guard itself frees memory. In a shell command the program that runs counts, not a word in its text.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from tool_compat import is_shell_tool  # noqa: E402

AGAIN_AFTER_S = 600
_QUOTED = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\s*\2\s*$|\"(?:\\.|[^\"\\])*\"|'[^']*'", re.S | re.M)
_TOOL = r"(?:vitest|jest|playwright|tsc|pytest|webpack|turbo|gradlew?|graphify|esbuild)(?![\w./@-])"
HEAVY = re.compile(
    r"(?<![\w-])(?:npx|bunx|uvx|exec|-m)\s+(?:-\S+\s+)*" + _TOOL +  # behind any wrapper: `flock x timeout 300 npx vitest run`
    # no `=` in the path: `a=/x/mercy-run` could be read as an assignment and as the wrapper, and every repeat doubled the time
    r"|(?:^|[;&|(\n])[ \t]*(?:(?:sudo|env|nice|time|timeout\s+\S+|\w+=\S*|(?:[^\s;&|(=]*/)?mercy-run)\s+)*(?:(?:\S*/)?" + _TOOL +
    r"|(?:cargo|go)\s+(?:build|test)\b|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|build|typecheck)\b)")


def heavy(command: str) -> bool:
    return bool(HEAVY.search(_QUOTED.sub(" ", command)))


def main() -> int:
    payload = json.load(sys.stdin)
    if is_shell_tool(str(payload.get("tool_name") or "")) and not heavy(str((payload.get("tool_input") or {}).get("command") or "")):
        return 0
    from lib import gate_state, memwatch_state
    now = memwatch_state.read(stale_s=30)
    if now.level != "crit":
        return 0
    session, agent = str(payload.get("session_id") or ""), str(payload.get("agent_id") or "main")
    said = gate_state.load(session, "memory-note")
    if time.time() - float(said.get(agent) or 0) < AGAIN_AFTER_S:
        return 0
    gate_state.save(session, "memory-note", {**said, agent: time.time()})
    print(json.dumps({"additionalContext": f"Memory on this machine is critical: {(now.mem_available_mb or 0) / 1024:.1f} GB available. The memory guard "
                                           "stops the largest builds first, so heavy work started now may be killed. One job at a time gets through."}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
