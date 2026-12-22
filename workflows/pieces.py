#!/usr/bin/env python3
"""pieces.py: cuts work into pieces for the saved workflows, keeps the queue on disk, and merges what the readers wrote.

A workflow script has no file access, so its first agent runs one of these commands and returns the JSON line it prints:

  pieces.py tree     --root R [--run DIR] [--only PATH ...] [--lines 4000] [--max 24]   a repository, for `audit`; with --all for `migrate`
  pieces.py diff     --root R [--run DIR] [--base REF] [--paths P ...]                   a change, for `review`; for `build` what the packages own:
                     [--packages F [--also P ...]]                                       --also names files that belong to it and to no package
  pieces.py packages --file F --root R [--run DIR] [--waves a,b c ...] [--at-once N]     a packages file, for `build`; --spec names its plan
  pieces.py screens  --run DIR --root R                                                  faults a visitor would meet on the changed screens, for `build`
  pieces.py before   --run DIR --root R [--without P ...] --command C                    C on the state before the build, or on the present one without P
  pieces.py merge    --run DIR [--decisions]                                             the readers' files, without duplicates
  pieces.py spec     --root R [--run DIR] [--document F] [--file F]                      how far a specification is, for `spec`

Without --run a folder `<root>/.claude/runs/<utc>-<kind>/` is made. A piece is finished when its output file says so, not when
somebody remembers it: the same command on the same folder returns what is left. What does not fit this run is counted in `later`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pieces_before import before
from pieces_change import diff, screens
from pieces_common import strs, write
from pieces_packages import packages
from pieces_spec import spec
from pieces_tree import WHOLE, files_of, queue, records, tree

RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


# --------------------------------------------------------------------------- merge
def merge_findings(rows: list[dict]) -> list[dict]:
    """One row per problem: the same title in the same file. The strongest severity wins, the other lines join it. Two problems on one line stay two."""
    out: dict[tuple[str, str], dict] = {}
    for r in sorted(rows, key=lambda r: RANK.get(str(r.get("severity")).lower(), 2)):
        line, what = r.get("line"), str(r.get("title") or r.get("detail") or r)
        key = str(r.get("file") or ""), " ".join(re.findall(r"\w+", what.lower()))
        first = out.setdefault(key, {**r, "severity": str(r.get("severity") or "medium").lower(), "also": []})
        if line is not None and line not in (first.get("line"), *first["also"]):
            first["also"].append(line)
    return list(out.values())


def plain(path: str) -> str:
    """`./docs/`, `docs\\` and `docs/*` are the same folder."""
    return path.replace("\\", "/").removeprefix("./").rstrip("*").strip("/")


def undecided(run: Path, rows: list[dict], parts: list[str]) -> list[str]:
    """Files without a decision: for a migration nothing may be forgotten, and a script counts better than a model. A decision for a folder speaks only
    for the files its reader was given: he cannot know those of the others."""
    named: dict[str, set[str]] = {}
    for r in rows:
        named.setdefault(r["part"], set()).update(plain(q) for q in strs(r.get("path")))
    anyone = set().union(*named.values())
    rest = set().union(*(paths for part, paths in named.items() if not files_of(run, part)))
    out = []
    for part in parts:
        own = named.get(part, set()) | rest
        for n, _ in files_of(run, part):
            folders = plain(n).split("/")
            if plain(n) not in anyone and not any("/".join(folders[:k]) in own for k in range(1, len(folders))):
                out.append(n)
    return out


def merge(a) -> dict:
    run = Path(a.run).expanduser().resolve()
    rows, bad, state = [], [], {}
    for f in sorted((run / "findings").glob("*.jsonl")):
        got, done, broken = records(f)
        state[f.stem] = bool(done)
        bad += [f"{f.stem}: {ln}\n" for ln in broken]
        rows += [{**r, "part": f.stem} for r in got]
    write(run / "unreadable.txt", "".join(bad))
    info = {"unfinished": [k for k, done in state.items() if not done], "unread": sum(p["id"] not in state for p in queue(run)), "whole": state.get(WHOLE, False),
            "bad_lines": len(bad), "bad_file": (run / "unreadable.txt").as_posix()}
    if a.decisions:
        out, left = run / "decisions.jsonl", undecided(run, rows, list(state))
        write(run / "undecided.txt", "".join(n + "\n" for n in left))
        kinds = [str(r.get("decision") or "?") for r in rows]
        info.update({"path": out.as_posix(), "decisions": len(rows), "by_kind": {k: kinds.count(k) for k in sorted(set(kinds))},
                     "undecided": len(left), "undecided_file": (run / "undecided.txt").as_posix(),
                     "rest": str(next(i for i in range(9001, 9999) if str(i) not in state))})  # a file of its own for who decides these
    else:
        out, found = run / "findings.jsonl", len(rows)
        rows = merge_findings(rows)
        info.update({"path": out.as_posix(), "reported": found, "after_merge": len(rows),
                     "by_severity": {s: sum(r["severity"] == s for r in rows) for s in RANK}})
    write(out, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return info


# --------------------------------------------------------------------------- command line
def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Pieces, queue and merge for the saved workflows")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("tree", tree), ("diff", diff), ("screens", screens), ("before", before), ("packages", packages), ("merge", merge), ("spec", spec)):
        s = sub.add_parser(name)
        s.set_defaults(fn=fn)
        s.add_argument("--run", required=name in ("merge", "screens", "before"))
        if name == "merge":
            s.add_argument("--decisions", action="store_true")
            continue
        s.add_argument("--root", default=".")
        if name == "screens":
            continue
        if name == "before":
            s.add_argument("--without", nargs="*")
            s.add_argument("--command", required=True)
            continue
        if name == "packages":
            s.add_argument("--file", required=True)
            s.add_argument("--spec")
            s.add_argument("--waves", nargs="*")
            s.add_argument("--at-once", type=int)
            continue
        if name == "spec":
            s.add_argument("--file")
            s.add_argument("--document")
            continue
        s.add_argument("--lines", type=int, default=4000 if name == "tree" else 1500)
        s.add_argument("--max", type=int, default=24 if name == "tree" else 8)
        if name == "tree":
            s.add_argument("--only", nargs="*")
            s.add_argument("--all", action="store_true")
        else:
            s.add_argument("--base")
            s.add_argument("--paths", nargs="*")
            s.add_argument("--packages")
            s.add_argument("--also", nargs="*")
            s.add_argument("--security", choices=("auto", "yes", "no"), default="auto")
    return ap


def main(argv: list[str]) -> int:
    a = parser().parse_args(argv)
    try:
        out = a.fn(a)
    except (OSError, ValueError) as exc:
        out = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
