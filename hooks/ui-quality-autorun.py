#!/usr/bin/env python3
"""ui-quality-autorun.py: when an agent that builds screens is done, its UI files are measured once (SubagentStop).

Runs the vendored Impeccable detector over the UI files that this run of the designer or the frontend implementor wrote
and sends the agent back once when a visitor would see something broken: text that cannot be read, is cut off, hidden or
covered, a missing picture, a script that crashes. Opinions about style are left out: they belong to the direction that
was chosen. Drafts outside the repository or in a dot folder are not checked. The detector is only used when it is
already installed. Silent on any doubt.

In a workflow nobody can be sent back: the agent has given its answer and Claude Code ends it, whatever a hook says. So the
last check of `build` measures the changed screens itself (workflows/pieces_change.py `screens`, with `faults` from here).

stdin : {"agent_type", "agent_transcript_path", "stop_hook_active", ...}
stdout: {"decision": "block", "reason": "..."} or {}
"""
from __future__ import annotations

import collections
import json
import os
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

AGENTS = ("frontend-uiux-designer", "frontend-implementor-specialist")
UI_EXT = (".html", ".htm", ".css", ".scss", ".jsx", ".tsx", ".vue", ".svelte", ".astro")
BUILD_DIRS = {"node_modules", "dist", "build", "out", "coverage", "vendor"}
FLOOR = {"low-contrast", "tiny-text", "text-overflow", "text-occlusion", "body-text-viewport-edge", "content-hidden-at-rest",
         "broken-image", "script-error"}
MAX_FILES, MAX_SHOWN, TIMEOUT_S = 40, 8, 20


def written_files(transcript: Path) -> list[Path]:
    """The UI files in a repository that the agent wrote and that still exist, newest last."""
    from lib import repo_context
    seen: dict[Path, bool] = {}
    with transcript.open(encoding="utf-8", errors="replace") as rows:
        for row in rows:
            if '"file_path"' not in row:
                continue
            try:
                parts = (json.loads(row).get("message") or {}).get("content")
            except ValueError:
                continue
            for part in parts if isinstance(parts, list) else []:
                if isinstance(part, dict) and part.get("name") in ("Write", "Edit"):
                    path = Path(str((part.get("input") or {}).get("file_path") or ""))
                    if path.suffix.lower() in UI_EXT:
                        seen.pop(path, None)
                        seen[path] = True
    files = []
    for path in seen:
        root = repo_context.git_root(path.parent) if path.is_file() else None
        if root and not any(p in BUILD_DIRS or p.startswith(".") for p in path.resolve().relative_to(root).parts):
            files.append(path)
    return files[-MAX_FILES:]


def faults(files: list[Path], root: Path | None = None) -> list[str]:
    """What a visitor would meet on these pages. A file is called by its name, or by its path from `root`."""
    from lib import impeccable_engine
    from lib import platform as plat
    engine = impeccable_engine.cached_binary()
    if not engine or not files:
        return []
    done = plat.run([str(engine), "detect", "--json", *map(str, files)], cwd=files[0].parent, timeout=TIMEOUT_S,
                    stdin_devnull=True)
    rows = [r for r in json.loads(done.stdout or "[]") if isinstance(r, dict) and r.get("antipattern") in FLOOR]
    counted = collections.Counter((r["antipattern"], str(r.get("file") or ""), str(r.get("snippet") or "")[:110]) for r in rows)
    return [f"{rule} in {os.path.relpath(file, root).replace(os.sep, '/') if root else Path(file).name}: {what}" + (f" ({n} places)" if n > 1 else "")
            for (rule, file, what), n in counted.most_common()]


def answer(payload: dict) -> dict:
    if payload.get("agent_type") not in AGENTS or payload.get("stop_hook_active"):
        return {}
    found = faults(written_files(Path(str(payload.get("agent_transcript_path") or ""))))
    if not found:
        return {}
    more = f"\n- and {len(found) - MAX_SHOWN} more" if len(found) > MAX_SHOWN else ""
    return {"decision": "block", "reason": (
        "The UI files of this run were measured once. A visitor would meet these faults:\n- "
        + "\n- ".join(found[:MAX_SHOWN]) + more
        + "\nA real one is part of the work. A false alarm, or a fault that was there before, can stay, with one line "
          "about it in the report. The direction of the design is not in question.")}


def main() -> int:
    out: dict = {}
    try:
        out = answer(json.load(sys.stdin))
    except Exception:  # noqa: BLE001
        pass
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
