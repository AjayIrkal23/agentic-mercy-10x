"""`pieces.py packages`: a packages file, checked and turned into waves, and who owns which file. `pieces.py diff` asks for the owners too."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from pieces_before import kept, snapshot
from pieces_common import TOOL_DIR, builders_at_once, changed_names, git, known_base, run_dir, short, strs, top_folder, write
from pieces_spec import document_of

TOOLING = re.compile(r"^(?:scripts?|tools?|bin|ci|\.github)/", re.I)
SERVER_FILE = re.compile(r"\.(?:go|py|java|kt|rb|php|cs|rs|sql|prisma)$", re.I)
HALF = re.compile(r"(?:^|/)(?:(client|frontend|web|ui|mobile)|server|backend)/", re.I)
FRONT = re.compile(r"\.(?:tsx|jsx|vue|svelte|astro|css|scss|less|html)$|(?:^|/)(?:components|pages|hooks|store)/", re.I)
BACK = re.compile(r"(?:^|/)(?:services?|controllers?|routes?|models?|workers?|db)/", re.I)
BUILDERS = ("backend-implementor-specialist", "frontend-implementor-specialist", "implementation-engineer", "frontend-uiux-designer",
            "release-engineer", "media-producer")


def report_name(package_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", package_id) + ".md"


def load_packages(path: Path) -> list[dict]:
    """The entries. One without an id, or a second one with the same, would drop out of the work without a word, so both are errors."""
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("packages") if isinstance(data, dict) else data
    rows = rows if isinstance(rows, list) else []
    ids = [str(p.get("id") or "").strip() if isinstance(p, dict) else "" for p in rows]
    if "" in ids:
        raise ValueError(f"entry {ids.index('') + 1} of {path.name} has no id")
    names = [report_name(i).lower() for i in ids]
    twice = sorted({i for i, n in zip(ids, names) if names.count(n) > 1})
    if twice:
        raise ValueError(f"two packages are called {' and '.join(twice)}")
    return [{**p, "id": i} for p, i in zip(rows, ids)]


def side(path: str) -> str:
    """What a path says about the work: "front", "back", "api" for the folder that a client and a server can both have, "" for nothing."""
    path += "" if "." in path.rsplit("/", 1)[-1] else "/"
    if TOOLING.search(path):
        return ""
    if half := not SERVER_FILE.search(path) and HALF.search(path):
        return "front" if half[1] else "back"
    if SERVER_FILE.search(path) or BACK.search(path) and not FRONT.search(path):
        return "back"
    return "front" if FRONT.search(path) else "api" if "/api/" in f"/{path}".lower() else ""


def builder_for(p: dict) -> str:
    """The agent the entry names, else the one its paths point to."""
    if p.get("agent") in BUILDERS:
        return str(p["agent"])
    sides = [side(q.replace("\\", "/")) for q in strs(p.get("owned_paths"))]
    front, back = sides.count("front"), sides.count("back")
    if not front:
        back += sides.count("api")
    if front == back:
        return "implementation-engineer"
    return "frontend-implementor-specialist" if front > back else "backend-implementor-specialist"


# --------------------------------------------------------------------------- owners
def braces(path: str) -> list[str]:
    """`src/{pay,bill}` is two paths. Git does not know braces: it finds nothing and reports no error."""
    m = re.search(r"\{([^{}]*)\}", path)
    return [q for part in m[1].split(",") for q in braces(path[:m.start()] + part + path[m.end():])] if m else [path]


def from_top(path: str, root: Path, top: Path) -> str:
    """The path as git names it, "" for the whole repository, `../x` when it lies outside."""
    def rel(full: Path) -> str:
        try:
            name = os.path.relpath(os.path.realpath(full), os.path.realpath(top)).replace("\\", "/")
        except ValueError:  # another drive on Windows
            return "../" + path
        return "" if name == "." else name
    first = path.split("/")[0]
    if first and (top / first).exists() and not (root / first).exists():
        root = top  # the session began in `server/`, and the plan names `server/orders` as git does
    name = rel(root / path)
    if outside(name) and path.startswith("/") and not Path(path).exists():
        name = rel(root / path.lstrip("/"))  # `/src/pay` in a plan means the one in the repository
    return name


def outside(own: str) -> bool:
    return own == ".." or own.startswith("../")


def owned(p: dict, root: Path, top: Path) -> list[str]:
    """What an entry owns, as beginnings of paths: `src/pay` is this file or folder, `src/pay*` everything that begins like this, "" the
    whole repository. An entry that names no paths may change anything."""
    out = set()
    for path in (q for raw in strs(p.get("owned_paths")) for q in braces(raw.replace("\\", "/"))):
        head = re.split(r"[*?]", path, maxsplit=1)[0]  # a bracket is no pattern here: `app/[id]/page.tsx` is a real name
        out.add(from_top(head, root, top) + ("*" if head and head != path and not head.endswith("/") else ""))
    return sorted(out) or [""]


def covers(own: str, name: str) -> bool:
    return name.startswith(own[:-1]) if own.endswith("*") else own in ("", name) or name.startswith(own + "/")


def clash(a: list[str], b: list[str]) -> str | None:
    """A path that both own, None when their files are apart. Nobody may write a file that another package writes."""
    both = [max(x, y, key=len) for x in a for y in b if covers(x, y.rstrip("*")) or covers(y, x.rstrip("*"))]
    return (max(both, key=len) or "the whole repository") if both else None


def waves(order: list[list[str]], needs: dict[str, list[str]], owns: dict[str, list[str]], at_once: int) -> tuple[list[list[str]], list[str]]:
    """Groups that can be built side by side: at most `at_once`, after what they depend on, and never two that own the same file.
    `order` holds the groups the caller wants, or one group with everything."""
    left = {i: [d for d in needs[i] if d in needs] for i in needs}
    todo_groups, out, notes = [list(dict.fromkeys(g)) for g in order], [], set()
    while todo_groups:
        todo = [i for i in todo_groups.pop(0) if i in left]
        ready = [i for i in todo if not any(d in left for d in left[i])]
        if todo and not ready:
            if todo_groups:  # what they need comes in a later group
                todo_groups[0] = todo + todo_groups[0]
                continue
            notes.add("these packages wait for each other, or for one that is not built: " + ", ".join(todo))
            ready = todo
        group: list[str] = []
        for i in ready:
            same = next((g for g in group if clash(owns[g], owns[i]) is not None), None)
            if same is not None:
                notes.add(f"{same} and {i} both own {clash(owns[same], owns[i])}: built one after the other")
            elif len(group) < at_once:
                group.append(i)
        for i in group:
            left.pop(i)
        if group:
            out.append(group)
            todo_groups.insert(0, [i for i in todo if i not in group])
    return out, sorted(notes)


# --------------------------------------------------------------------------- the command
def finished(report: Path) -> bool:
    try:
        with open(report, encoding="utf-8", errors="replace") as fh:
            return fh.readline().strip().lower() == "status: done"
    except OSError:
        return False


def older(run: Path) -> set[str]:
    """Files that were changed before the build began, and the plan itself. A review leaves them out unless a package names them."""
    try:
        return set((run / "before.txt").read_text(encoding="utf-8").splitlines())
    except OSError:
        return set()


def begin(run: Path, root: Path, top: Path, plan: list[Path]) -> bool:
    """Writes down where the work starts: the commit, what is changed already, and the state of all files. False in a later run of the same folder, which
    keeps them."""
    if (run / "start.txt").is_file():
        return False
    changed = changed_names(top, known_base(top, "HEAD")) if git(root, "rev-parse", "--git-dir").strip() else set()
    write(run / "before.txt", "".join(n + "\n" for n in sorted(changed | {from_top(str(f), root, top) for f in plan})))
    write(run / "state.txt", snapshot(top) + "\n")
    write(run / "start.txt", (git(root, "rev-parse", "HEAD").strip() or "HEAD") + "\n")
    return True


def packages(a) -> dict:
    root = Path(a.root).expanduser().resolve()
    top = top_folder(root)
    src = (root / Path(a.file).expanduser()).resolve()
    spec = (root / Path(a.spec).expanduser()).resolve() if a.spec else document_of(src.parent, root)
    if spec and not spec.is_file():
        raise ValueError(f"the specification {spec} does not exist")
    entries = {p["id"]: p for p in load_packages(src)}
    run = run_dir(a.run, "build")
    first = begin(run, root, top, [f for f in (src, spec) if f])
    base = (run / "start.txt").read_text(encoding="utf-8").strip()
    since = set() if first or base == "HEAD" else changed_names(top, base) - older(run)

    owns = {i: owned(p, root, top) for i, p in entries.items()}
    needs = {i: strs(p.get("depends_on")) for i, p in entries.items()}
    papers = {from_top(str(f), root, top) for f in (src, spec) if f}
    his = sorted(n for n in older(run) - papers if not TOOL_DIR.match(n) and any(covers(o, n) for own in owns.values() for o in own))
    reports = {i: run / report_name(i) for i in entries}
    done = {i for i, r in reports.items() if finished(r)}
    notes = []
    for i, p in entries.items():
        notes += [f"{i} depends on {d}, which is not in the file" for d in needs[i] if d not in entries]
        notes += [f"{i} owns {o}, which is outside this repository: no review reads it" for o in owns[i] if outside(o)]
        if not strs(p.get("acceptance")):
            notes.append(f"{i} has no acceptance command")
        if not strs(p.get("owned_paths")):
            notes.append(f"{i} names no owned_paths: it is built alone, and the review reads every change")

    room = builders_at_once()
    at_once = min(room, a.at_once or room)
    if (a.at_once or 0) > room:
        notes.append(f"free memory allows {room} builders at once, not {a.at_once}")
    asked = [[i.strip() for i in w.split(",")] for w in a.waves or []]
    if asked:
        named = {i for w in asked for i in w if i}
        notes += [f"the waves name an unknown package: {i}" for i in sorted(named - set(entries))]
        notes += [f"the waves leave out {i}, so it is not built" for i in entries if i not in named and i not in done]
    open_ = {i: needs[i] for i in entries if i not in done}
    order, more = waves(asked or [list(open_)], open_, owns, at_once)
    rows = [{"id": i, "title": str(p.get("title") or i)[:120], "goal": str(p.get("goal") or "")[:400], "depends_on": needs[i], "agent": builder_for(p),
             "report": reports[i].as_posix(), "done": i in done,
             "begun": i not in done and (reports[i].is_file() or any(o and covers(o, n) for n in since for o in owns[i])),
             "owns": owns[i][:40], "apart": [j for j in entries if j != i and clash(owns[i], owns[j]) is not None]} for i, p in entries.items()]
    return {"run": run.as_posix(), "root": root.as_posix(), "file": src.as_posix(), "spec": spec.as_posix() if spec else "", "base": base, "state": kept(run), "open": short(his),
            "count": len(rows), "packages": rows, "waves": order, "at_once": at_once, "notes": short(notes + more)}
