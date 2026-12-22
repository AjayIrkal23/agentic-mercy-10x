"""impeccable_engine.py: the page detector that is already on this machine, or None. For hooks/ui-quality-autorun.py; it never downloads.

The skill's own launcher (`skills/impeccable/scripts/impeccable detect`) fetches the version named in `scripts/VERSION` into
`~/.impeccable/bin/<version>/` and writes `<file>.verified` after the check of its hash. A file without that mark is not used here.
"""
from __future__ import annotations

import os
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2] / "skills" / "impeccable"


def version(skill_dir: Path = SKILL_DIR) -> str:
    try:
        return (skill_dir / "scripts" / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def cached_binary(skill_dir: Path = SKILL_DIR) -> Path | None:
    chosen = os.environ.get("IMPECCABLE_BIN")
    if chosen:
        return Path(chosen) if Path(chosen).is_file() else None
    home, name = Path(os.environ.get("IMPECCABLE_HOME") or Path.home() / ".impeccable"), version(skill_dir)
    binary = home / "bin" / name / ("impeccable.exe" if os.name == "nt" else "impeccable")
    return binary if name and binary.is_file() and Path(f"{binary}.verified").is_file() else None
