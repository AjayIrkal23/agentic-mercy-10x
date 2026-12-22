#!/usr/bin/env python3
"""shell-write-gate.py: PreToolUse check on a shell command that writes into a source file of a project.

In the modes `bypassPermissions` and `auto` Claude Code advises its model to read and edit files in the shell. The structure rules (`rules/*.md`
with `paths:`), the note of a folder and the checks after an edit come only with Read, Edit and Write, so in such a session they never came:
54 files changed by shell commands and none with Edit or Write in the first six sessions of version 6, with the owner's rule in CLAUDE.md.

The first such command of a session, and of each agent, is denied with the reason and the rules for that file, if they have not loaded yet. After that
nothing is held back until a compaction (`session-start.py` starts over): a script is right for one mechanical change in many files. The mod `mercy`
takes the advice out of the prompt; this hook holds the rule where mods are switched off.

A wrong stop costs more than a missed one, because the model then writes a whole script a second time. So only a file that the command itself names as
written counts (`lib/shell_writes.py`), and when that is unclear the command passes. After a change replay real commands: names and folders, not words.
"""
from __future__ import annotations

import json
import mmap
import re
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

SOURCE = re.compile(r"\.(?:[cm]?[jt]sx?|vue|svelte|astro|py|go|rs|java|kt|cs|php|rb|dart|swift|sql|s?css|less|html)(?!\w)")


def written(command: str, cwd: str) -> "Path | None":
    """The first source file of a project that this command writes into, or None. A repository in the temporary folder is a trial, no project."""
    if not SOURCE.search(command):
        return None
    from lib import shell_writes
    from lib.repo_context import git_root
    found = [path for path in shell_writes.files(command, cwd) if SOURCE.fullmatch(path.suffix) and git_root(path.parent)]
    if not found:
        return None
    import tempfile  # takes 4 ms to load, and few commands come this far
    trials = Path(tempfile.gettempdir()).resolve()
    return next((path for path in found if trials not in path.resolve().parents and _kept(path)), None)


def _kept(path: Path) -> bool:
    """In a repository, and not ignored there."""
    from lib import safe_git
    folder = next((p for p in path.parents if p.is_dir()), path.parent)  # the command may make its folder itself
    return safe_git.run(folder, "check-ignore", "-q", str(path), timeout=3).returncode == 1  # 0 ignored, 128 no repository


def _pattern(glob: str) -> str:
    """A `paths:` entry as a regular expression: `**/` any folders, `*` inside one name, `{a,b}` one of them."""
    known = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    return "".join(known.get(part) or (f"(?:{'|'.join(map(re.escape, part[1:-1].split(',')))})" if part.startswith("{") else re.escape(part))
                   for part in re.split(r"(\*\*/|\*\*|\*|\{[^{}]*\})", glob))


def _has(transcript: object, words: str) -> bool:
    """Since the last compaction."""
    try:
        with open(str(transcript), "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as rows:  # it can be 200 MB
            return rows.find(words.encode(), max(0, rows.rfind(b'"compact_boundary"'))) >= 0
    except (OSError, ValueError):  # none, or empty
        return False


def rules_for(path: Path, transcript: object) -> str:
    """The text of the rules whose `paths:` cover this file. A new file has nothing to read before it is written, so Claude Code would bring them only after the
    first change. Rules that the session has already are left out."""
    from lib.repo_context import git_root
    root = git_root(path.parent)
    if root is None:
        return ""
    name, out = path.resolve().relative_to(root).as_posix(), []
    for rule in sorted((HOOKS.parent / "rules").glob("*.md")):
        front, _, body = rule.read_text(encoding="utf-8").partition("\n---\n")
        if any(re.fullmatch(_pattern(glob), name) for glob in re.findall(r'^\s+-\s+"([^"]+)"', front, re.M)) and not _has(transcript, f'rules/{rule.name}"'):
            out.append(body.strip())
    return "\n\n".join(out)


def main() -> int:
    from lib import gate_state
    payload = json.load(sys.stdin)
    session, agent = str(payload.get("session_id") or ""), str(payload.get("agent_id") or "")
    told = gate_state.load(session, "shell-write")
    if told.get(agent or "main"):
        return 0
    command = str((payload.get("tool_input") or {}).get("command") or "")
    if payload.get("tool_name") == "PowerShell":
        command = command.replace("\\", "/")  # there it stands between folders and hides no sign
    path = written(command, str(payload.get("cwd") or ""))
    if path is None:
        return 0
    gate_state.save(session, "shell-write", {**told, agent or "main": True})
    reason = (f"This command writes into `{path.name}` through the shell. Open the file with Read and change it with Edit or Write: the owner's structure "
              "rules, the folder's notes and the checks after an edit come only with these tools, and the owner reviews their diffs. For one mechanical "
              "change in many files a script is fine: then send the same command again, it passes.")
    rules = rules_for(path, None if agent else payload.get("transcript_path"))
    reason += f"\n\nThe owner's rules for this kind of file:\n\n{rules}" if rules else ""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
