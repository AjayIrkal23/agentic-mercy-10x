#!/usr/bin/env python3
"""write-gate.py: PreToolUse check on file writes, for three things a write can spoil without anyone noticing.

- A whole-file Write over an existing secrets file (`.env`, a key): the values in it are in no git history. Denied; an Edit of
  single lines passes.
- A live credential written into a file git would track: denied, it belongs in an ignored file.
- An existing linter or formatter config: denied once per session and file, because a weaker rule makes a check green without fixing the code. No question
  to him: it would hold up a night's work for a config line. Passes at once when his words name the file, the tool or the lint rules. Build configs
  (vite, tsconfig, package.json) are free.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import gate_state, safe_git, secret_text  # noqa: E402

LINT_TOOLS = ("eslint", "prettier", "biome", "ruff", "shellcheck", "stylelint", "markdownlint", "oxlint", "commitlint")
LINT_CONFIG = re.compile(
    r"^(?:\.?(?:eslint|prettier|stylelint|commitlint|oxlint|markdownlint)(?:rc)?(?:\.config)?(?:\.[a-z0-9_-]+)*"
    r"\.(?:js|cjs|mjs|ts|mts|cts|json|jsonc|ya?ml|toml)|\.(?:eslint|prettier|stylelint|shellcheck|markdownlint)rc|\.?biome\.jsonc?"
    r"|\.?ruff\.toml|\.markdownlint-cli2\.\w+|\.(?:eslint|prettier|stylelint|markdownlint)ignore)$")
LINT_WORDS = ("lint", "formatter config", "format config")


def _new_text(args: dict) -> str:
    edits = [e for e in args.get("edits") or [] if isinstance(e, dict)]
    return "\n".join(str(a.get(k) or "") for a in [args, *edits] for k in ("content", "new_string", "new_source"))


def _tracked(path: Path) -> bool:
    """Inside a repository, and not ignored there."""
    folder = next((p for p in path.parents if p.is_dir()), path.parent)
    return safe_git.run(folder, "check-ignore", "-q", str(path), timeout=3).returncode == 1  # 0 ignored, 128 no repository


def finding(tool: str, path: Path, args: dict) -> str:
    """Why this write must not happen, or ""."""
    name, secrets_file = path.name, secret_text.SECRETS_FILE.match(path.name)
    if tool == "Write" and secrets_file and path.is_file() and path.stat().st_size:
        return (f"`{name}` exists and holds secrets that are in no git history, so writing the whole file would lose the "
                "values in it. An Edit of the lines that change passes.")
    held = {k for k in map(secret_text.kind, _new_text(args).splitlines()) if k in secret_text.SURE}
    if held and not secrets_file and _tracked(path):
        return (f"The new text holds what looks like a live {' and '.join(sorted(held))}, and git tracks `{name}`. A value "
                "read from the environment or from an ignored `.env` passes; so does a test value that says EXAMPLE.")
    return ""


def _named_by_owner(payload: dict, name: str) -> bool:
    from lib import turns
    from lib.typed_text import typed
    words = [name.lower(), *(t for t in LINT_TOOLS if t in name.lower()), *LINT_WORDS]
    return any(w in typed(m.text).lower() for m in turns.messages(turns.transcript(payload), 3) for w in words)


def main() -> int:
    payload = json.load(sys.stdin)
    args = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    target = str(args.get("file_path") or args.get("notebook_path") or "")
    if not target:
        return 0
    path = Path(payload.get("cwd") or ".", Path(target).expanduser())
    reason = finding(str(payload.get("tool_name") or ""), path, args)
    if not reason and LINT_CONFIG.match(path.name.lower()) and os.path.lexists(path) and not _named_by_owner(payload, path.name) and (
            gate_state.first_time(str(payload.get("session_id") or ""), "lint-config", str(path))):
        reason = (f"`{path.name}` decides what the linter reports. The owner wants the code fixed rather than the rule weakened. If changing the rule is what "
                  "the task needs, the same write passes when it is sent again, and the reply should say which rule changed and why.")
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    elif not os.path.lexists(path):
        from lib import own_files
        own_files.note(payload, [os.path.normpath(path)])  # what this agent makes it may delete again
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
