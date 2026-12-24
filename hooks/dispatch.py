#!/usr/bin/env python3
"""dispatch.py <event>: runs the hook links of one Claude Code event.

`dispatch.config.json` is the one list of links, per event, in order. A link is a script in this folder. It
runs inside this process: its `main()` reads the payload from stdin and prints the hook answer, the same as when
you start the script by hand. That keeps a tool call at one Python start. Fields of a link:

  id, cmd      the name in telemetry, and `["{PY}", "{HOOKS}/<script>.py", args...]`
  tools        regex that has to match the whole tool name
  command_re   regex that has to occur in a shell command (or a Grep call has to be the tool)
  near_config  runs as well when a word of the command, read from the session's folder, leads to the configuration (`_leads_to_config`)
  opens        "npx" or "npx|sh": the link also judges what `npx -c '…'` (and `bash -c '…'`) runs, each line for itself (`_views`)
  async        started as its own detached process; its output is dropped
  fail         "closed": when the link crashes, the call is denied. For the checks of what cannot be undone.

The first deny or block ends the chain. An ask waits for the later links, because a deny outranks it. Context
lines are joined; a changed tool input is what the later links see.

A crashed link without `fail` is logged and skipped. When the dispatcher itself cannot work (unreadable list,
unreadable payload) it exits 1: Claude Code shows a notice and goes on, except where settings.json sets
`onFailure: "block"`, which is the entry for shell commands and outside servers.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import sys
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
CONFIG = HOOKS / "dispatch.config.json"

EVENTS = {
    "session-start": "SessionStart",
    "user-prompt-submit": "UserPromptSubmit",
    "pre-tool-use": "PreToolUse",
    "post-tool-use": "PostToolUse",
    "post-tool-use-failure": "PostToolUseFailure",
    "stop": "Stop",
    "stop-checks": "Stop",
    "stop-failure": "StopFailure",
    "subagent-start": "SubagentStart",
    "subagent-stop": "SubagentStop",
    "session-end": "SessionEnd",
}
TAKES_CONTEXT = {"session-start", "user-prompt-submit", "pre-tool-use", "post-tool-use", "post-tool-use-failure",
                 "subagent-start", "stop-checks"}
MAX_CONTEXT = 7800  # Claude Code shows the model a 2,000 character preview of anything over 10,000
SLOW_MS = 200
MAX_LOOK = 8192  # characters of a command whose words are looked up one by one
WORD_RE = re.compile(r"[^\s\x00'\"=;|&<>()`{}]+")
CONFIG_NAMES = ("settings.json", "settings.local.json", "settings.user.json", ".claude.json", "model-policy.json")


def _log(event: str, link: str, **fields) -> None:
    try:
        from lib import hook_telemetry
        hook_telemetry.record(event, link, **fields)
    except Exception:  # noqa: BLE001 - a full disk is no reason to stop a tool call
        pass


def _matches(link: dict, tool: str, payload: dict) -> bool:
    if link.get("tools") and not re.fullmatch(link["tools"], tool):
        return False
    if link.get("command_re"):
        command = (payload.get("tool_input") or {}).get("command")
        return tool == "Grep" or isinstance(command, str) and (bool(re.search(link["command_re"], command))
                                                               or bool(link.get("near_config")) and _leads_to_config(command, str(payload.get("cwd") or "")))
    return True


def _leads_to_config(command: str, cwd: str) -> bool:
    """The text alone does not tell: `rm dispatch.py` in the hooks folder, `> notes` where notes is a link to the settings. True when a word of the command,
    read from `cwd` with its links resolved, lies in the configuration folder or is one of the files that grant permissions."""
    if len(command) > MAX_LOOK:
        return True  # the gate costs less than a look at thousands of words
    from lib import platform as plat
    fold = str.lower if plat.FOLDS_CASE else str
    home = fold(os.path.realpath(plat.claude_dir()))
    for word in set(WORD_RE.findall(command)):
        try:
            at = fold(os.path.realpath(os.path.join(cwd, os.path.expanduser(word))))
        except (OSError, ValueError):  # half a character, a name that Windows refuses: an error here would refuse the whole call
            return True
        if at == home or at.startswith(home + os.sep) or os.path.basename(at) in CONFIG_NAMES:
            return True
    return False


def _script(link: dict) -> tuple[Path, list[str]]:
    script, *args = link["cmd"][1:]
    return Path(script.replace("{HOOKS}", str(HOOKS))), args


def run_inline(script: Path, args: list[str], text: str) -> dict:
    """The answer of one link. Whatever goes wrong in it is raised."""
    name = "link_" + script.stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, script)
    module = importlib.util.module_from_spec(spec)
    saved, out = (sys.argv, sys.stdin, sys.stdout), io.StringIO()
    sys.argv, sys.stdin, sys.stdout = [str(script), *args], io.StringIO(text), out
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        try:
            code = module.main()
        except SystemExit as stop:
            code = stop.code
        if code not in (None, 0):
            raise RuntimeError(f"exit {code}")
    finally:
        sys.argv, sys.stdin, sys.stdout = saved
    answer = out.getvalue().strip()
    if answer.startswith("{"):
        return json.loads(answer)
    return {"additionalContext": answer} if answer else {}


def _spawn(link: dict, text: str) -> bool:
    from lib import platform as plat
    script, args = _script(link)
    return plat.spawn_worker([plat.python_exe(), str(script), *args], stdin_text=text) is not None


def _run(link: dict, event: str, payload: dict, text: str) -> dict:
    """One link: its answer as a dict with only the keys that say something."""
    t0, error, answer = time.perf_counter(), "", {}
    if link.get("async"):
        if not _spawn(link, text):
            _log(event, link["id"], decision="error", error="could not start", session=payload.get("session_id"))
        return {}
    try:
        raw = run_inline(*_script(link), text)
        nested = raw.get("hookSpecificOutput") or {}
        answer = {k: v for k, v in {**raw, **nested}.items() if v and k not in ("hookSpecificOutput", "hookEventName")}
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"[:300]
        if link.get("fail") == "closed":
            answer = {"permissionDecision": "deny", "permissionDecisionReason":
                      f"The check {link['id']} crashed ({error}), so this call was not run. The check stands between "
                      f"a command and data that cannot be brought back. Its code is {_script(link)[0]}."}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    if error or answer or ms > SLOW_MS or os.urandom(1)[0] < 5:  # of the silent runs one in fifty is logged, for timing
        _log(event, link["id"], ms=ms, session=payload.get("session_id"), agent=payload.get("agent_type"),
             tool=payload.get("tool_name"), decision=answer.get("permissionDecision") or answer.get("decision")
             or ("context" if answer else "error" if error else "silent"),
             chars_out=len(str(answer.get("additionalContext") or "")), **({"error": error} if error else {}))
    return answer


def _views(link: dict, payload: dict) -> list[dict]:
    """The payload, and for a link with `opens` one more for each line in quotes that the command runs; `as_written` keeps the command itself. The payload comes first and is
    untouched, and the strictest answer counts, so a further one can add a refusal and never take one away."""
    args = payload.get("tool_input")
    command = args.get("command") if link.get("opens") and isinstance(args, dict) else None
    if not isinstance(command, str):
        return [payload]
    from lib import package_runners
    return [payload, *({**payload, "tool_input": {**args, "command": reading}, "as_written": command} for reading in package_runners.readings(command, link["opens"])[1:])]


def run_chain(event: str, payload: dict, links: list[dict]) -> dict:
    """Runs the matching links and returns the one answer for Claude Code."""
    tool, text = str(payload.get("tool_name") or ""), json.dumps(payload)
    contexts, notices, asks, changed = [], [], [], None
    for link in links:
        if not _matches(link, tool, payload):
            continue
        for view in _views(link, payload):
            answer = _run(link, event, view, text if view is payload else json.dumps(view))
            if answer.get("decision") == "block":
                return {"decision": "block", "reason": str(answer.get("reason") or "")}
            decision = answer.get("permissionDecision")
            if decision == "deny":
                return _answer(event, permissionDecision="deny",
                               permissionDecisionReason=str(answer.get("permissionDecisionReason") or ""))
            if decision == "ask":  # he sees one question and answers all of them
                asks.append(str(answer.get("permissionDecisionReason") or ""))
            if answer.get("updatedInput"):
                changed = answer["updatedInput"]
                payload = {**payload, "tool_input": changed}
                text = json.dumps(payload)
            if answer.get("additionalContext"):
                contexts.append(str(answer["additionalContext"]).strip())
            if answer.get("systemMessage"):
                notices.append(str(answer["systemMessage"]).strip())
    fields = {}
    if asks:
        fields = {"permissionDecision": "ask", "permissionDecisionReason": "\n".join(filter(None, dict.fromkeys(asks)))}
    if changed is not None:
        fields["updatedInput"] = changed
    if contexts and event in TAKES_CONTEXT:
        fields["additionalContext"] = _cut("\n\n".join(dict.fromkeys(contexts)))
    out = _answer(event, **fields) if fields else {}
    if notices:
        out["systemMessage"] = "\n".join(notices)
    return out


def _answer(event: str, **fields) -> dict:
    return {"hookSpecificOutput": {"hookEventName": EVENTS[event], **fields}}


def _cut(text: str) -> str:
    return text if len(text) <= MAX_CONTEXT else text[:MAX_CONTEXT].rsplit("\n", 1)[0] + "\n(cut)"


def main(argv: list[str]) -> int:
    event = argv[0] if argv else ""
    if event not in EVENTS:
        print("{}")
        return 0
    if hasattr(sys.stdin, "reconfigure"):  # Claude Code writes UTF-8 whatever the console code page is
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    try:
        links = json.loads(CONFIG.read_text(encoding="utf-8"))["chains"].get(event, [])
        payload = json.loads(sys.stdin.read() or "{}")
        if event == "user-prompt-submit":
            from lib.prompt_text import is_machine_text
            if is_machine_text(str(payload.get("prompt") or "")):  # three of four "prompts" are notifications
                links = []
        answer = run_chain(event, payload, links)
    except Exception as exc:  # noqa: BLE001
        print(f"hooks/dispatch.py {event}: {type(exc).__name__}: {exc}", file=sys.stderr)
        _log(event, "_dispatch", decision="error", error=f"{type(exc).__name__}: {exc}"[:300])
        return 1
    if event == "stop-checks" and answer.get("decision") == "block":
        print(answer["reason"], file=sys.stderr)  # settings.json runs this event with asyncRewake: exit 2 wakes Claude
        return 2
    print(json.dumps(answer))  # ASCII: a cp1252 console cannot print every character
    return 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # skips interpreter teardown (about 5 ms per tool call)
