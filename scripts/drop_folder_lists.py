#!/usr/bin/env python3
"""drop_folder_lists.py: takes the generated list of folders out of the root `CLAUDE.md` of your projects.

Versions up to 5 kept a list of all folders with a note of their own between two markers (`dox:index`) in the root file and wrote it again and again.
Claude Code finds the note of a folder by itself, so the list only costs room in every session. This version never writes one.

  drop_folder_lists.py FOLDER ... [--skip NAME ...]            look first: what would go, project by project
  drop_folder_lists.py FOLDER ... [--skip NAME ...] --apply    take it out; nothing is committed

FOLDER holds the projects (they may lie up to four folders deeper). `--skip` leaves out a project by the name of its folder; a copy of this package is always
left out. One piece is cut: the block with its markers, the blank lines beside it, and the heading right above it when nothing else stands under that heading.
Every other byte stays. A block with a line that the generator did not write is left alone and named. The notes of the folders themselves stay.
`--apply` keeps each file as it was in `backups/folder-lists-<time>/` of this package.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import code_files, platform as plat, safe_git  # noqa: E402

START, END = b"<!-- dox:index:start -->", b"<!-- dox:index:end -->"
FOLDER = re.compile(rb" *- \[`(.+)/`\]\(\1/CLAUDE\.md\)")
OTHER = re.compile(rb"<!-- dox auto-syncs this block from the tree on disk; edit directories, not these lines(?: -->|\.)"
                   rb"| +One nested line per directory that has a local CLAUDE\.md\. -->"
                   rb"|_No child directories documented yet\._|_\xe2\x80\xa6 \+\d+ more documented dir\(s\) not listed \(cap \d+\)\._|")
HEADING = re.compile(rb"(#{1,6})[ \t]+\S")
DEEP = 5
NOT_IN = frozenset({"node_modules", "vendor", "dist", "build"})


class LeftAlone(Exception):
    """str() says why this file is not touched."""


def cut(old: bytes) -> tuple[bytes, bytes, int]:
    """(the file without the list, the piece that went, how many folders it named)."""
    lines = old.splitlines(keepends=True)
    starts, ends = ([i for i, line in enumerate(lines) if mark in line] for mark in (START, END))
    if len(starts) != 1 or len(ends) != 1 or starts[0] > ends[0] or lines[starts[0]].strip() != START or lines[ends[0]].strip() != END:
        raise LeftAlone("the two markers are not a pair on lines of their own")
    top, last = starts[0], ends[0]
    folders = 0
    for number in range(top + 1, last):
        text = lines[number].rstrip()
        if FOLDER.fullmatch(text):
            folders += 1
        elif not OTHER.fullmatch(text):
            raise LeftAlone(f"line {number + 1} was not generated: {text.decode('utf-8', 'replace')[:100]!r}")

    def blank(i: int) -> bool:
        return not lines[i].strip()

    end = last + 1
    while end < len(lines) and blank(end):
        end += 1
    above = top - 1
    while above >= 0 and blank(above):
        above -= 1
    own = HEADING.match(lines[above]) if above >= 0 else None
    follows = HEADING.match(lines[end]) if end < len(lines) else None
    if own and (end == len(lines) or follows and len(follows[1]) <= len(own[1])):
        top = above
    while end == len(lines) and top and blank(top - 1):  # nothing follows: the file ends with its last line of text
        top -= 1
    return b"".join(lines[:top] + lines[end:]), b"".join(lines[top:end]), folders


def notes(roots: list[Path]) -> list[Path]:
    """Every `CLAUDE.md` with the marker below the folders, sorted."""
    found = set()
    for root in roots:
        for folder, inside, files in os.walk(root):
            depth = len(Path(folder).relative_to(root).parts)
            inside[:] = [] if depth >= DEEP - 1 else [d for d in inside if not d.startswith(".") and d not in NOT_IN]
            note = Path(folder) / "CLAUDE.md"
            if "CLAUDE.md" in files and START in note.read_bytes():
                found.add(note)
    return sorted(found)


def in_git(note: Path) -> str:
    """What git says about the file before we touch it: "", "with uncommitted changes" or "not in git"."""
    said = safe_git.run(note.parent, "status", "--porcelain", "--", note.name)
    if said.returncode or said.stdout.startswith("??"):
        return "not in git"
    return "with uncommitted changes" if said.stdout.strip() else ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+", type=lambda s: Path(s).expanduser().resolve())
    parser.add_argument("--skip", action="append", default=[], metavar="NAME")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    keep = plat.claude_dir() / "backups" / time.strftime("folder-lists-%Y%m%d-%H%M%S")
    done = characters = 0
    used, trouble = set(), False
    for note in notes(args.folders):
        root = next(r for r in args.folders if r in note.parents)
        parts = note.parent.relative_to(root).parts
        name = f"{root.name}/{'/'.join(parts)}" if parts else root.name
        named = next((s for s in args.skip if s in (root.name, *parts)), None)
        if named or code_files.is_package_checkout(note.parent):
            used.add(named)
            print(f"left out    {name}")
            continue
        old = note.read_bytes()
        try:
            new, gone, folders = cut(old)
        except LeftAlone as why:
            print(f"LEFT ALONE  {name}: {why}")
            trouble = True
            continue
        state = in_git(note)
        if args.apply:
            safe = keep / f"{name.replace('/', '__')}.md"
            safe.parent.mkdir(parents=True, exist_ok=True)
            safe.write_bytes(old)
            if note.read_bytes() != old:
                print(f"LEFT ALONE  {name}: somebody is writing it at this moment")
                trouble = True
                continue
            note.write_bytes(new)  # in place: owner, mode and a link stay as they are
        size = len(gone.decode("utf-8", "replace"))
        heading = gone.lstrip().splitlines()[0]
        what = f"a list of {folders} folder{'s' * (folders > 1)}" if folders else "an empty list"
        what += f" and its heading \"{heading.decode('utf-8', 'replace').lstrip('# ')}\"" if HEADING.match(heading) else ""
        print(f"{'taken out ' if args.apply else 'would go  '}  {name}: {size:,} characters, {what}{f'; {state} before' if state else ''}")
        done, characters = done + 1, characters + size
    for name in sorted(set(args.skip) - used):
        print(f"--skip {name}: no project of that name has such a list")
    print(f"{done} files, {characters:,} characters{'' if args.apply else ' would go; nothing was changed, --apply does it'}."
          + (f" The files as they were: {keep}" if args.apply and done else ""))
    return 1 if trouble else 0


if __name__ == "__main__":
    raise SystemExit(main())
