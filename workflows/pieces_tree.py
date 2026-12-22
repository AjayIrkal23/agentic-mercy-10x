"""`pieces.py tree`: a repository in pieces for the readers of `audit` and `migrate`, and the queue of these pieces on disk.

What git tracks, or would track, belongs to the repository, whatever its folder is called. A piece holds text. Everything else (pictures, fonts, lock files,
what tools and package managers put there) stands in `others.txt` by folder and kind, so that nothing is missing without a line. With --all, as for
`migrate`, these lines come as pieces of their own: each needs a decision too."""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath

from pieces_common import TOOL_DIR, about_lines, common, cut, git, is_text, run_dir, short, strs, write

WHOLE = "0000"  # the reader of `audit` who looks at the repository as a whole
LINE_OF_OTHERS = 20  # a line for a whole kind of file takes a reader about as long as this much code
RUNS = re.compile(r"(?:[^/]+/)*?\.claude/runs/")
# only for a folder without git, which would know better: filled by programs wherever they lie, and the same beside a manifest. Elsewhere people call source folders like that
MADE = {"node_modules", "__pycache__", "venv", "Pods", "DerivedData", "graphify-out"}
OUTPUT = {"vendor", "dist", "build", "out", "target", "coverage"}
MANIFEST = {"package.json", "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json", "pyproject.toml"}


def every_file(root: Path) -> list[str]:
    """What git tracks or would track; a folder walk outside a repository, where `dist/` stands for a folder that nobody looks into."""
    names = [n for n in git(root, "ls-files", "-co", "--exclude-standard", "-z").split("\0") if n]
    if not names:
        for base, dirs, files in os.walk(root):
            here = Path(base).relative_to(root)
            made = MADE | (OUTPUT if here == Path(".") or MANIFEST.intersection(files) else set())
            closed = {d for d in dirs if d in made or d.startswith(".")}
            names += [(here / f).as_posix() for f in files] + [(here / d).as_posix() + "/" for d in closed]
            dirs[:] = [d for d in dirs if d not in closed]
    return sorted(set(names))


def split(root: Path, only: list[str]) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """([(text file, about how many lines)], [(`folder/*.png`, how many files)])."""
    names = every_file(root)
    wanted = [w for w in (o.replace("\\", "/").removeprefix("./").strip("/") for o in only) if w not in (".", "")]
    copies = tuple(n.removesuffix("modules.txt") for n in names if f"/{n}".endswith("/vendor/modules.txt"))  # Go's copy of other people's packages
    text, first, count = [], {}, Counter()
    for name in names:
        if wanted and not any(name == w or name.startswith(w + "/") for w in wanted):
            continue
        path = PurePosixPath(name)
        if tools := TOOL_DIR.match(name) or RUNS.match(name):
            kind = tools[0]
        elif copies and name.startswith(copies):
            kind = next(c for c in copies if name.startswith(c))
        elif is_text(name) and (lines := about_lines(root / name)):
            text.append((name, lines))
            continue
        elif not os.path.lexists(root / name):  # deleted, and git has not been told yet
            continue
        else:
            kind = name if name.endswith("/") or not path.suffix else (path.parent / f"*{path.suffix.lower()}").as_posix()
        first.setdefault(kind, name)
        count[kind] += 1
    return text, [(kind if n > 1 or kind.endswith("/") else first[kind], n) for kind, n in sorted(count.items())]


def plan_tree(root: Path, run: Path, only: list[str], lines: int, everything: bool) -> None:
    touched = Counter(filter(None, git(root, "log", "-n", "500", "--name-only", "--format=").splitlines()))
    text, others = split(root, only)
    rows = []
    for part in cut(text, lines):
        names = [n for n, _ in part]
        rows.append((sum(touched[n] for n in names), common(names), part))
    rows.sort(key=lambda r: (-r[0], r[1], r[2][0][0]))  # what changes often is read first
    if everything:
        number = dict(others)
        rows += [(0, "", [(kind, number[kind]) for kind, _ in part]) for part in cut([(kind, LINE_OF_OTHERS) for kind in number], lines)]
    write(run / "others.txt", "".join(f"{kind}\t{n}\n" for kind, n in others))
    write(run / "queue.tsv", "id\tfiles\tlines\tchanges\tname\n" + "".join(piece(run, i, part, hot) for i, (hot, _, part) in enumerate(rows, 1)))


def piece(run: Path, i: int, part: list[tuple[str, int]], changes: int) -> str:
    """Writes the list of files of a piece. Returns its line for the queue."""
    write(run / "parts" / f"{i:04d}.txt", "".join(f"{n}\t{k}\n" for n, k in part))
    return f"{i:04d}\t{len(part)}\t{sum(k for _, k in part)}\t{changes}\t{common([n for n, _ in part])}\n"


def queue(run: Path) -> list[dict]:
    try:
        rows = [ln.split("\t") for ln in (run / "queue.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    except OSError:
        return []
    return [{"id": c[0], "files": int(c[1]), "lines": int(c[2]), "name": c[4]} for c in rows if len(c) >= 5]


def listed(path: Path) -> list[tuple[str, int]]:
    """The rows of a file with a name and a number in each line; none when there is no such file."""
    try:
        rows = [ln.split("\t") for ln in path.read_text(encoding="utf-8").splitlines()]
    except OSError:
        return []
    return [(c[0], int(c[1])) for c in rows if len(c) == 2]


def files_of(run: Path, part: str) -> list[tuple[str, int]]:
    """The files of a piece; none for the reader of the whole and for the one who decides what others forgot."""
    return listed(run / "parts" / f"{part}.txt")


def records(path: Path) -> tuple[list[dict], dict | None, list[str]]:
    """(rows, the last row, unreadable lines) of one reader's JSONL file. The reader ends the file with {"done": true}; without it the last row is None."""
    rows, done, bad = [], None, []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return rows, done, bad
    for ln in filter(str.strip, text.splitlines()):
        try:
            row = json.loads(ln)
        except ValueError:
            bad.append(ln)
            continue
        if isinstance(row, dict) and row.get("done") is True:
            done = row
        elif isinstance(row, dict):
            rows.append(row)
    return rows, done, bad


def queue_unopened(run: Path, lines: int) -> None:
    """Files that a finished reader names as not opened come back as new pieces. Once in a newer piece, only that one counts."""
    last: dict[str, tuple[int, bool]] = {}
    parts = queue(run)
    for p in parts:
        done = records(run / "findings" / f"{p['id']}.jsonl")[1]
        unread = strs((done or {}).get("not_read"))
        last.update({n: (k, any(n in u for u in unread)) for n, k in files_of(run, p["id"])})
    again = cut(sorted((n, k) for n, (k, unopened) in last.items() if unopened), lines)
    with open(run / "queue.tsv", "a", encoding="utf-8", newline="\n") as fh:
        fh.writelines(piece(run, i, part, 0) for i, part in enumerate(again, len(parts) + 1))


def tree(a) -> dict:
    root = Path(a.root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"{root} is not a folder")
    run, lines = run_dir(a.run, "migrate" if a.all else "audit"), max(200, a.lines)
    if (run / "queue.tsv").is_file():
        queue_unopened(run, lines)
    else:
        plan_tree(root, run, a.only or [], lines, a.all)
    parts, findings = queue(run), run / "findings"
    left = [p for p in parts if not records(findings / f"{p['id']}.jsonl")[1]]
    now, later = left[: max(1, a.max)], left[max(1, a.max):]
    return {"run": run.as_posix(), "root": root.as_posix(), "parts": len(parts), "finished": len(parts) - len(left),
            "files": sum(p["files"] for p in parts), "lines": sum(p["lines"] for p in parts), "now": now, "count": len(now),
            "whole": bool(records(findings / f"{WHOLE}.jsonl")[1]), "later": len(later), "later_names": short([p["name"] for p in later], 8),
            "others": sum(n for _, n in listed(run / "others.txt")), "others_file": (run / "others.txt").as_posix()}
