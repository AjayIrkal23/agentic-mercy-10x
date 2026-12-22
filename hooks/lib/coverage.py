"""coverage.py: what the indexes of a repository hold, from stored state, without opening an index.

`lib/index_build.py` writes the numbers after every step (`save`); gates, session start and subagent start read them.
State per repository, `<dotstate>/index/<key>.json`, key "coverage":

  {"jcodemunch": {"on_disk": code files in the repository, "left_out": code files in folders like vendor/, which nobody indexes,
                  "units": {folder: {"repo_id", "indexed", "on_disk", "refused", "head", "built_at"}}},
   "jdocmunch": the same for documents, "graphify": {"head", "built_at"}}

`indexed` counts files of `on_disk` that are really in the index; `refused` those the engine will not take (over 500 KB,
binary, a link). An index is fresh when it was brought up to the present commit and few edits wait. Then the jcodemunch server is
current too: `jcodemunch_launcher.py` makes it read up to 50 changed files before each answer. The two others know what the last run
of the worker brought.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from . import platform as plat
from . import repo_context as rc

SELF_REFRESH_MAX = 50
NAMED = 6  # parts of a large repository that are named with their ids


def state_path(root) -> Path:
    base = os.environ.get("CLAUDE_HOOK_DOTSTATE_DIR") or plat.hooks_dir() / ".state"
    return Path(base) / "index" / f"{rc.repo_key(root)}.json"


def _git_dir(root) -> Path:
    git = Path(root) / ".git"
    if git.is_file():  # a linked worktree or a submodule
        git = (Path(root) / git.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()).resolve()
    return git


def main_checkout(root) -> "Path | None":
    """The main checkout when `root` is a linked worktree of it; None for everything else, also for a submodule and for the
    worktrees of a bare repository, which have no main checkout."""
    try:
        git = _git_dir(root)
        common = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve()
        return common.parent if common.name == ".git" else None
    except (OSError, IndexError, ValueError):
        return None


def head(root) -> str:
    """The commit that is checked out, read from the files of git ("" when unclear). No process: this runs in gates."""
    try:
        git = _git_dir(root)
        ref = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not ref.startswith("ref: "):
            return ref
        ref = ref[5:]
        if ref.endswith(".invalid"):  # the newer `reftable` storage: the names are not in files
            return ""
        common = git / "commondir"
        shared = (git / common.read_text(encoding="utf-8").strip()).resolve() if common.is_file() else git
        for base in (git, shared):
            if (base / ref).is_file():
                return (base / ref).read_text(encoding="utf-8").strip()
        packed = shared / "packed-refs"
        for line in packed.read_text(encoding="utf-8").splitlines() if packed.is_file() else ():
            if line.endswith(" " + ref):
                return line.split(" ", 1)[0]
        return f"no commit on {ref}"
    except (OSError, IndexError, ValueError):
        return ""


def _state(root) -> dict:
    try:
        data = json.loads(state_path(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _index(part: dict, commit: str, pending: int) -> dict:
    units = {k: u for k, u in (part.get("units") or {}).items() if u.get("repo_id")}
    indexed = sum(u.get("indexed", 0) for u in units.values())
    refused = sum(u.get("refused", 0) for u in units.values())
    on_disk = part.get("on_disk", 0)
    return {"repo_ids": [u["repo_id"] for u in units.values()], "indexed": indexed, "on_disk": on_disk, "refused": refused, "left_out": part.get("left_out", 0),
            "complete": bool(units) and indexed + refused >= on_disk,
            "fresh": bool(units) and pending <= SELF_REFRESH_MAX and all(commit and u.get("head") == commit for u in units.values()),
            "units": units}


def coverage(root) -> dict:
    """{"jcodemunch": {...}, "jdocmunch": {...}, "graphify": {...}, "text": {...}}; a part is missing when nothing is known."""
    state = _state(root)
    stored = state.get("coverage") or {}
    commit, pending = head(root), len((state.get("journal") or {}).get("entries") or [])
    out = {name: _index(stored[name], commit, pending) for name in ("jcodemunch", "jdocmunch") if stored.get(name)}
    if stored.get("graphify"):
        there = (Path(root) / "graphify-out" / "graph.json").is_file()
        out["graphify"] = {"project_path": str(root), "complete": there, "fresh": there and stored["graphify"].get("head") == commit}
    out["text"] = {"engine": "rg" if shutil.which("rg") else "grep"}
    return out


def save(root, name: str, part: dict) -> None:
    """Store one part under the lock of the state file."""
    def put(state):
        state = state if isinstance(state, dict) else {}
        state["repo_root"], state["repo_key"] = str(root), rc.repo_key(root)
        state.setdefault("coverage", {})[name] = part
        return state
    plat.locked_update(state_path(root), put)


def codefind() -> str:
    """How a model calls scripts/codefind.py on this machine."""
    script = plat.hooks_dir().parent / "scripts" / "codefind.py"
    try:
        shown = "~/" + script.relative_to(Path.home()).as_posix()
    except ValueError:
        shown = script.as_posix()
    return f"{'py -3' if plat.IS_WINDOWS else 'python3'} {shown}"


def line(root) -> str:
    """What is indexed here and how far to trust it, in a sentence or two; "" when there is no index worth naming."""
    if not root:
        return ""
    main = main_checkout(root)
    if main:
        there = line(main)
        return there and (f"This folder is a worktree. The indexes hold the main checkout {main}, not what is different here; "
                          f"`{codefind()} def|uses|text|map NAME` reads this folder. {there}")
    known = coverage(root)
    said = []
    j = known.get("jcodemunch")
    if j and j["on_disk"]:
        amount, everywhere = _held(j, "code files of this repository"), f"`{codefind()} def|uses|text|map NAME` reads all of them"
        newest = sorted(j["units"].items(), key=lambda kv: -kv[1].get("built_at", 0))
        parts = ", ".join(f'{folder or "all"} (repo="{u["repo_id"]}")' for folder, u in newest[:NAMED])
        parts += f" and {len(newest) - NAMED} more parts" if len(newest) > NAMED else ""
        if not j["units"]:
            said.append(f"This repository has {j['on_disk']:,} code files and no symbol index yet; {everywhere}.")
        elif j["complete"]:
            where = f'repo="{j["repo_ids"][0]}"' if len(newest) == 1 else parts
            said.append(f"The symbol index jcodemunch ({where}) holds {amount}"
                        + ("." if j["fresh"] else "; it is behind the present state, so its server reads what changed before it answers, or says that it did not."))
        else:
            said.append(f'The symbol index jcodemunch holds {amount}. "Not found" there proves nothing about the rest; {everywhere}. Indexed: {parts}.')
    d = known.get("jdocmunch")
    if d and d["indexed"]:
        said.append(f"""jdocmunch ({', '.join(f'repo="{i}"' for i in d["repo_ids"][:NAMED])}) holds {_held(d, "documents")}"""
                    f"{'' if d['fresh'] else ' of an earlier state'}; what this session changes is old or missing there until a later turn.")
    g = known.get("graphify") or {}
    if g.get("complete"):
        said.append(f'graphify has the module graph (project_path="{root}"){"" if g["fresh"] else ", from an earlier commit"}.')
    return " ".join(said)


def _held(part: dict, what: str) -> str:
    more = f", without {part['left_out']:,} in vendor/, attic/, .claude/ and the like" if part["left_out"] else ""
    if part["indexed"] >= part["on_disk"]:
        return f"all {part['on_disk']:,} {what}{more}"
    return f"{part['indexed']:,} of {part['on_disk']:,} {what}{' (the tool refuses the others)' if part['complete'] else ''}{more}"
