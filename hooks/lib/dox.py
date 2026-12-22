"""dox.py: the folder notes (`CLAUDE.md`) of a project. Nothing here creates or changes one, also not the root file: the list of
folders that earlier versions kept there goes only on the owner's word, with `scripts/drop_folder_lists.py`."""
from __future__ import annotations

from pathlib import Path

LONGEST = 6000


def long_note(root: Path, file: Path) -> str:
    """One fact about the note that governs `file`, or "". The root file is his own and is left out."""
    folder = file.parent
    while folder != root and root in folder.parents:
        note = folder / "CLAUDE.md"
        if note.is_file():
            try:
                size = len(note.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                return ""
            return "" if size <= LONGEST else (
                f"{note.relative_to(root).as_posix()} holds {size:,} characters, and every agent that works in this folder reads all of "
                f"them. {LONGEST:,} is the aim; the skill `dox-doc-tree` says what stays when a note is condensed.")
        folder = folder.parent
    return ""
