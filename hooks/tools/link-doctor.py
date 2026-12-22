#!/usr/bin/env python3
"""link-doctor.py: runs every link of ``hooks/dispatch.config.json`` once with a made-up event.

A link passes when it ends within 10 s with exit 0 and prints nothing, a JSON object, or plain text on an event that takes context.
The dispatcher skips a link that crashes, so without this check a dead hook stays unnoticed.

Prints a table and exits 1 when a link fails or the list holds no link at all. ``installer/doctor.py`` calls ``run_doctor()``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_HOOKS = Path(__file__).resolve().parents[1]
_CONFIG = _HOOKS / "dispatch.config.json"
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))

try:
    from dispatch import EVENTS, TAKES_CONTEXT
except Exception:  # noqa: BLE001  a broken dispatcher must not hide the doctor
    EVENTS, TAKES_CONTEXT = {}, set()


def _sample_tool(tools: str | None) -> str:
    """The first tool name in the link's regex."""
    m = re.search(r"[A-Za-z_]\w*", tools or "")
    return m.group(0) if m else ("Bash" if tools else "")


def _resolve_cmd(cmd: list) -> list:
    subs = {"{PY}": sys.executable or "python3", "{HOOKS}": str(_HOOKS)}
    out = []
    for part in map(str, cmd):
        for k, v in subs.items():
            part = part.replace(k, v)
        out.append(part)
    return out


def _payload_for(event: str, link: dict) -> dict:
    tool = _sample_tool(link.get("tools"))
    p: dict = {"session_id": "link-doctor", "hook_event_name": EVENTS.get(event, event), "cwd": tempfile.gettempdir()}
    if tool:
        probe = os.path.join(tempfile.gettempdir(), "link_doctor_probe.py")
        p["tool_name"] = tool
        p["tool_input"] = {"command": "true"} if tool in ("Bash", "PowerShell") else {"file_path": probe, "content": "x = 1\n"}
    p.update({
        "session-start": {"source": "startup"},
        "user-prompt-submit": {"prompt": "add a paginated GET /products endpoint"},
        "stop-failure": {"error": "rate_limit", "error_details": "", "last_assistant_message": ""},
        "post-tool-use-failure": {"tool_name": tool or "Bash", "tool_input": {"command": "false"}, "error": "exit 1"},
        "subagent-start": {"agent_type": "qa-verifier", "agent_id": "a1"},
    }.get(event, {}))
    return p


def _child_env(scratch: str) -> dict:
    """State and telemetry of the probes go to a throwaway folder, unless the caller already redirected them."""
    env = dict(os.environ)
    for var in ("CLAUDE_HOOK_DOTSTATE_DIR", "CLAUDE_HOOK_STATE_DIR", "CLAUDE_HOOK_TELEMETRY_DIR"):
        if not env.get(var):
            env[var] = os.path.join(scratch, var.lower())
    env.setdefault("CLAUDE_HOOK_DOCTOR", "1")
    return env


def _probe(event: str, link: dict, env: dict) -> str:
    cmd = _resolve_cmd(link.get("cmd", []))
    if not cmd or any(p.endswith(".py") and not Path(p).is_file() for p in cmd[1:2]):
        return "FAIL(missing-script)"
    try:
        proc = subprocess.run(cmd, input=json.dumps(_payload_for(event, link)), capture_output=True, encoding="utf-8",
                              errors="replace", timeout=10, check=False, env=env)
    except subprocess.TimeoutExpired:
        return "FAIL(timeout>10s)"
    except Exception as exc:  # noqa: BLE001
        return f"FAIL({type(exc).__name__})"
    out = (proc.stdout or "").strip()
    if proc.returncode != 0:
        return f"FAIL(rc={proc.returncode})"
    if out.startswith("{"):
        try:
            json.loads(out)
        except ValueError:
            return "FAIL(bad-json)"
    elif out and event not in TAKES_CONTEXT:
        return "FAIL(text-nobody-reads)"
    return "PASS"


def run_doctor(verbose: bool = False) -> tuple[int, int, list]:
    """(passed, failed, rows); a row is (event, link id, status, ms)."""
    chains = json.loads(_CONFIG.read_text(encoding="utf-8")).get("chains") or {}
    scratch, rows = tempfile.mkdtemp(prefix="link-doctor-"), []
    try:
        env = _child_env(scratch)
        for event, links in chains.items():
            for link in links:
                t0 = time.perf_counter()
                status = _probe(event, link, env)
                rows.append((event, link.get("id", "?"), status, round((time.perf_counter() - t0) * 1000, 1)))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if not rows:
        rows.append(("-", "-", "FAIL(no links)", 0.0))
    failed = sum(1 for r in rows if r[2] != "PASS")
    return len(rows) - failed, failed, rows


def main() -> int:
    passed, failed, rows = run_doctor()
    for event, lid, status, ms in rows:
        print(f"  {'OK ' if status == 'PASS' else 'XX '} {event:22s} {lid:28s} {status:22s} {ms:>7.1f}ms")
    print(f"=== {passed}/{passed + failed} OK, {failed} FAIL ===")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
