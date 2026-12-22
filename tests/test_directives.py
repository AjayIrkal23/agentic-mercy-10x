"""docs/DIRECTIVES.md: every standing directive names files that exist. Wording is free: a test that pinned literal
phrases kept outdated sentences alive (audit MW-11)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEAD = ["#", "Directive", "Reason", "Since", "Written in", "Held by", "Review"]


def rows() -> "list[dict]":
    out = []
    for line in (ROOT / "docs" / "DIRECTIVES.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == len(HEAD) and cells[0].isdigit():
            out.append(dict(zip(HEAD, cells)))
    return out


def test_rows_are_complete_and_numbered():
    got = rows()
    assert [int(r["#"]) for r in got] == list(range(1, len(got) + 1)) and len(got) >= 25
    for r in got:
        assert all(r[k] for k in HEAD), r


def test_every_named_file_exists():
    missing = [(r["#"], p) for r in rows() for cell in (r["Written in"], r["Held by"])
               for p in re.findall(r"`([^`]+)`", cell) if not (ROOT / p).exists()]
    assert not missing, missing


def test_the_owners_hard_limits_are_held_by_code():
    """Things that cannot be taken back never rest on the model remembering a sentence."""
    held = {r["#"]: r["Held by"] for r in rows()}
    for number in ("3", "8", "10", "11", "25", "29"):
        assert re.search(r"`(hooks|scripts|\.gitignore)", held[number]), number
