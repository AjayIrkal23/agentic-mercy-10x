#!/usr/bin/env python3
"""search-gate.py: PreToolUse check on one kind of search, a symbol looked up by text across a whole repository.

A text search lists every line that holds the word; the symbol index knows the definition, the importers and the callers. So
in a repository whose index is complete and fresh the first such search of an agent is denied and names the index call. The same
search passes when it is sent again. Everything else passes at once: a folder or a file, several words, a phrase, a small
repository, an index with gaps, a repository without one, an agent without the tools of the index.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import gate_state  # noqa: E402

MIN_FILES = 500  # below this a text search answers in one screen
SYMBOL = re.compile(r"(?:[a-z]+\d*(?:[A-Z][a-z0-9]*)+|(?:[A-Z][a-z0-9]+){2,}|[A-Za-z][a-z0-9]*(?:_[a-z0-9]+)+|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)")
VALUE_OPTIONS = frozenset("-e -f -g -t -T -A -B -C -m -j --glob --type --include --exclude --exclude-dir --regexp --max-count".split())


def shell_search(command: str, cwd: str) -> tuple[str, str]:
    """(pattern, folder) of the first step when it is a recursive search, else ("", "")."""
    try:
        words = shlex.split(command.split("|", 1)[0].split("\n", 1)[0], posix=True)
    except ValueError:
        return "", ""
    while len(words) > 3 and words[0] == "cd" and words[2] == "&&":
        cwd, words = os.path.join(cwd, os.path.expanduser(words[1])), words[3:]
    if any(w in ("&&", "||", ";") for w in words):
        words = words[:next(i for i, w in enumerate(words) if w in ("&&", "||", ";"))]
    if words[:2] == ["git", "grep"]:
        words, recursive = words[1:], True
    elif words[:1] in (["rg"], ["ag"], ["ack"]):
        recursive = True
    elif words[:1] in (["grep"], ["egrep"], ["fgrep"]):
        recursive = any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive", w) for w in words)
    else:
        return "", ""
    plain, pattern, i = [], "", 1
    while i < len(words):
        if words[i] in ("-e", "--regexp") and i + 1 < len(words):
            pattern = pattern or words[i + 1]
        if words[i] in VALUE_OPTIONS:
            i += 2
            continue
        if not words[i].startswith("-"):
            plain.append(words[i])
        i += 1
    if not pattern and plain:
        pattern = plain.pop(0)
    if not recursive or not pattern or len(plain) > 1:
        return "", ""
    return pattern, os.path.join(cwd, os.path.expanduser(plain[0])) if plain else cwd


def has_index(agent: str) -> bool:
    """False for an agent whose file leaves the tools of the index out: text search is all it has."""
    file = HOOKS.parent / "agents" / f"{agent}.md"
    if not re.fullmatch(r"[\w-]+", agent) or not file.is_file():
        return True
    lines = dict(re.findall(r"^(tools|disallowedTools):(.*)$", file.read_text(encoding="utf-8").split("\n---", 1)[0], re.M))
    return "mcp__jcodemunch" in lines["tools"] if "tools" in lines else "mcp__jcodemunch" not in lines.get("disallowedTools", "")


def main() -> int:
    payload = json.load(sys.stdin)
    args, cwd = payload.get("tool_input") or {}, str(payload.get("cwd") or os.getcwd())
    if payload.get("tool_name") == "Grep":
        pattern, folder = str(args.get("pattern") or ""), os.path.join(cwd, str(args.get("path") or ""))
    else:
        pattern, folder = shell_search(str(args.get("command") or ""), cwd)
    symbol = pattern.replace("\\b", "").strip("()^$ ")
    if not SYMBOL.fullmatch(symbol) or not (Path(folder) / ".git").exists():
        return 0
    from lib.coverage import coverage
    index = coverage(os.path.realpath(folder)).get("jcodemunch") or {}
    if not (index.get("complete") and index.get("fresh") and index.get("repo_ids") and index.get("indexed", 0) >= MIN_FILES):
        return 0
    if not has_index(str(payload.get("agent_type") or "")):
        return 0
    if not gate_state.first_time(str(payload.get("session_id") or ""), "search-gate", str(payload.get("agent_id") or "main")):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"`{symbol}` looks like a symbol, and all {index['indexed']:,} code files of this repository are in the symbol "
                                    f"index. jcodemunch `check_references(repo=\"{index['repo_ids'][0]}\", identifier=\"{symbol}\")` returns its importers "
                                    f"and uses, `search_symbols` its definition. This is said once; the same search passes now."}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
