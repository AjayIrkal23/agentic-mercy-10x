#!/usr/bin/env python3
"""state-cleanup.py: background link at session start that removes files nobody reads any more.

``RETENTION`` says what goes and after how many days; ``state-cleanup.py --table`` prints it. Paths are relative to ~/.claude,
``<dotstate>`` is hooks/.state. Kinds:

  files        files that match
  dirs         whole folders;  empty-dirs: only empty ones
  ledger       entries of sessions whose process is gone
  teams        folders of agent teams whose lead session is gone
  process      files with the number of a process in their name, once that process is gone
  jsonl-rows   rows with an old ``ts``; the file stays
  stub         transcripts that hold a title and no conversation
  generated    workflow scripts written by the renderer that no longer exists, under the name it gave them

On top: files of test sessions and lock files without their data file (1 day), and the logs that grew too large (``_rotate``). Each run that
removed something appends its counts to state/state-cleanup.log. His model pins (files directly in state/model-modes) never go. Nothing goes
while the clock may be wrong (``_clock_is_odd``), nor under CLAUDE_HOOK_DOCTOR.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

_HOOKS = Path(__file__).resolve().parents[1]
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))

from lib import platform as _plat  # noqa: E402

_DAY = 86400.0
_ROTATE_BYTES = 2 * 1024 * 1024
_STUB_BYTES = 400

# family, folder, patterns, days, kind
RETENTION = (
    ("hook-fires", "telemetry", ("hook-fires-*.jsonl", "*.router-shadow.jsonl"), 14, "files"),
    ("telemetry", "hooks/.telemetry", ("*.*.jsonl", "*.suite-gate.json", "skill-effectiveness.jsonl"), 14, "files"),
    ("turn-profile", "state", ("*.turn.json", "*.router-manifest.json", "*.classification.json", "*.stack.json"), 14, "files"),  # three old names
    ("sessions", "state", ("gates/*.json", "model-modes/sessions/*.json", "spawn-ledger/*.json", "persist-dedup/*.json"), 14, "files"),
    ("projects", "state", ("breadcrumbs/*.json", "typecheck/*", "hookify-cache/*.json"), 60, "files"),  # typecheck: tsc builds it again
    ("limit-stops", "state", ("*.stop-failure.json",), 9, "files"),  # after the longest limit, see lib/limit_resume.py
    ("old-gates", "state", ("*.toolring.json", "*.typecheck.json", "*.brake-tier", "*.ui-autorun.json", "*.mcp-unhealthy.json",
                            "*.router-reset", "*.once.json", "lower-auto-showings-*.json"), 7, "files"),
    ("tmp-swap", "state", (".tmp-*.swap",), 1, "files"),
    ("dotstate", "<dotstate>", ("*", "taste-dials/*"), 7, "files"),
    ("session-bridge", "state/session-bridge", ("*.json",), 1, "files"),
    ("old-mod", "state", ("mercy-mod.active", "mercy-mod.active.d/*", "resume-lock/*", "restore.spawned"), 1, "files"),
    ("launches", "state", ("launch-caps/*.json", "launch-settings-*.json"), 1, "process"),  # Claude Code reads its settings again when it restarts itself
    ("model-process", "state", ("model-modes/process/*.json",), 1, "process"),
    ("advisory-queue", "state/advisory-queue", ("*.jsonl",), 7, "files"),
    ("live-sessions", "state/live-sessions", ("*.json",), 7, "ledger"),
    ("live-sessions", "state/live-sessions", ("*.stopped",), 7, "files"),
    ("teams", "teams", ("session-*",), 14, "teams"),
    ("plugin-temp", "plugins/cache", ("temp_git_*",), 1, "dirs"),
    ("session-env", "session-env", ("*",), 1, "empty-dirs"),
    ("learning", "state/learning", ("*/observations.jsonl",), 30, "jsonl-rows"),
    ("stub-transcripts", "projects", ("*/*.jsonl",), 2, "stub"),  # about a thousand a day
    ("old-workflows", "workflows", ("*.js", "index.json"), 0, "generated"),
    ("old-workflows", "workflows", (".rendered.json",), 0, "files"),
)
_SAFE_ID = re.compile(r"^[\w.-]+$")
# Real session ids are UUIDs; tests name theirs. Matched on the part before the first dot.
_TEST_SESSION = re.compile(r"^(audit-|ma-(heavy|light)-(live|shadow)-|t\d+-|t-iso-|dryrun-|isg-|verify-hookrt-|doctor-fixture|unknown$"
                           r"|t-[0-9a-f]{32}$|(go|vite|wt)-[0-9a-f]{8}$)|(^|[_-])e2e-")
LOG_NAME = "state-cleanup.log"


def table_text() -> str:
    return "\n".join(f"  {fam:<17} {rel:<27} {days:>3} d  {kind:<11} {', '.join(pats)}" for fam, rel, pats, days, kind in RETENTION)


def _json(f: Path) -> dict:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _dead(ledger: Path) -> bool:
    """True only when the entry says so or its process is gone, for sure when the machine was started again since. An unreadable entry is not dead."""
    d = _json(ledger)
    pid, boot = d.get("pid"), _plat.boot_id()
    if d.get("ended") or (boot and d.get("boot_id") not in (None, boot)):
        return True
    return isinstance(pid, int) and not isinstance(pid, bool) and not _plat.pid_alive(pid)


def _lead_alive(team: Path, base: Path) -> bool:
    lead = _json(team / "config.json").get("leadSessionId")
    if not isinstance(lead, str) or not _SAFE_ID.match(lead):
        return False
    ledger = base / "state" / "live-sessions" / f"{lead}.json"
    return ledger.is_file() and not _dead(ledger)


def _is_stub(f: Path) -> bool:
    try:
        rows = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        return False
    return bool(rows) and all(isinstance(r, dict) and r.get("type") == "ai-title" for r in rows)


def _wanted(p: Path, kind: str, base: Path) -> bool:
    if kind in ("dirs", "empty-dirs", "teams"):
        if not p.is_dir() or p.is_symlink():
            return False
        return not any(p.iterdir()) if kind == "empty-dirs" else kind == "dirs" or not _lead_alive(p, base)
    if not p.is_file():
        return False
    if kind == "ledger":
        return _dead(p)
    if kind == "stub":
        return p.stat().st_size <= _STUB_BYTES and _is_stub(p)
    if kind == "process":
        pid = re.search(r"\d+", p.stem)
        return not (pid and _plat.pid_alive(int(pid[0])))
    if kind == "generated":
        if p.name == "index.json":
            return (p.parent / ".rendered.json").exists()
        return p.read_text(encoding="utf-8", errors="replace").startswith(f"// GENERATED from workflows/src/{p.name}.tpl ")
    return True


def _trim_rows(path: Path, cutoff: float) -> int:
    """Drops JSON rows whose numeric ``ts`` lies before ``cutoff``. Returns how many went."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    except OSError:
        return 0

    def old(line: str) -> bool:
        try:
            ts = json.loads(line).get("ts")
        except (ValueError, AttributeError):
            return False
        return isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts < cutoff

    keep = [line for line in lines if not old(line)]
    if len(keep) == len(lines) or not _plat.atomic_write(path, "".join(keep)):
        return 0
    return len(lines) - len(keep)


def _run_row(row, base: Path, dot: Path, now: float) -> int:
    _fam, rel, pats, days, kind = row
    folder = dot / rel[len("<dotstate>"):].lstrip("/") if rel.startswith("<dotstate>") else base / rel
    cutoff, removed = now - days * _DAY, 0
    if not folder.is_dir():
        return 0
    for p in (p for pat in pats for p in folder.glob(pat)):
        try:
            if kind == "jsonl-rows":
                removed += _trim_rows(p, cutoff)
            elif p.lstat().st_mtime < cutoff and _wanted(p, kind, base):
                if kind == "empty-dirs":
                    p.rmdir()
                elif p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink()
                removed += not p.exists()
        except OSError:
            pass
    return removed


def _odd_files(folder: Path, now: float, counts: dict) -> None:
    """Files of test sessions, and `<data>.json.lock` / `.jsonl.lock` whose data file is gone."""
    if not folder.is_dir():
        return
    for f in folder.iterdir():
        try:
            if not f.is_file() or now - f.stat().st_mtime <= _DAY:
                continue
            family = "test-session" if _TEST_SESSION.search(f.name.split(".", 1)[0]) else ""
            if not family and re.search(r"\.jsonl?\.lock$", f.name) and not f.with_suffix("").exists():
                family = "orphan-lock"
            if family:
                f.unlink()
                counts[family] = counts.get(family, 0) + 1
        except OSError:
            pass


def _rotate(path: Path) -> None:
    """A log over the size limit is put aside as `<name>.1` and begins empty. Shortening it in place would show the open sessions, which follow
    the events of the memory guard with `tail -F`, every line that stayed as a new one."""
    try:
        if path.stat().st_size > _ROTATE_BYTES:
            os.replace(path, path.with_name(path.name + ".1"))
            path.touch()
    except OSError:
        pass


def _clock_is_odd(state: Path, now: float) -> bool:
    """No file here is between an hour and a week old: he was away, or the clock is far off. A later run decides."""
    try:
        return not any(3600 < now - f.stat().st_mtime < 7 * _DAY for f in state.iterdir())
    except OSError:
        return True


def _log_counts(base: Path, counts: dict, now: float) -> None:
    if not counts:
        return
    log = base / "state" / LOG_NAME
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    _plat.append_line(log, (json.dumps({"ts": ts, "total": sum(counts.values()), "purged": counts}, sort_keys=True) + "\n").encode())
    _rotate(log)


def run(base: Path, now: float | None = None, dotstate: Path | None = None) -> dict:
    """Removes what is due under ``base`` and returns {family: count}."""
    now = time.time() if now is None else now
    dot, state, counts = dotstate or base / "hooks" / ".state", base / "state", {}
    if _clock_is_odd(state, now):
        return counts
    for row in RETENTION:
        n = _run_row(row, base, dot, now)
        if n:
            counts[row[0]] = counts.get(row[0], 0) + n
    for folder in (state, state / "advisory-queue", state / "live-sessions", state / "session-bridge", base / "telemetry", dot,
                   base / "hooks" / ".telemetry"):
        _odd_files(folder, now, counts)
    _rotate(state / "oomguard.events")
    _log_counts(base, counts, now)
    return counts


def main() -> int:
    if "--table" in sys.argv[1:]:
        print(table_text())
        return 0
    print("{}")
    if not os.environ.get("CLAUDE_HOOK_DOCTOR"):
        dot = os.environ.get("CLAUDE_HOOK_DOTSTATE_DIR")
        run(_plat.claude_dir(), dotstate=Path(dot) if dot else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
