"""turn_types.py: the type check of one package for the finish check (`turn_checks.py`), and for Go whether the callers of a changed package still compile.

tsc looks at the whole package, so its errors are sorted: on a changed line, near the change and seen since the turn began, older, or somebody else's.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from lib import platform as plat, turn_links
from lib.turn_env import Missing, Skip, located, on_changed, package, report, sh, tool, why_not
from lib.turn_links import Turn, names, read

CONFIG_ERROR = re.compile(r"^(?:\S*\.json\(\d+,\d+\): )?error TS\d+: .+", re.M)


def check(root: Path, folder: Path, files: list[Path], lines: dict, cap: float, turn: Turn) -> str:
    go = sorted({"./" + f.parent.relative_to(folder).as_posix() for f in turn.users.files if f.suffix == ".go" and folder in f.parents})
    if go and files[0].suffix == ".go":  # the linter looks at the changed packages, the callers in others have to compile too
        code, out = sh("lint", [tool("go", folder, root, anywhere=True), "build", "-p=2", "-o", os.devnull, *go], folder, cap)
        if code and not located(out, folder):
            raise Skip(f"no result ({why_not(out)})")
        found = _not_theirs(root, located(out, folder), turn)
        return report(f"Go packages in {folder} that use the changed ones do not compile:", folder, found, 0) if found else ""
    config = next((folder / n for n in ("tsconfig.app.json", "tsconfig.json") if (folder / n).is_file()), None)
    if not any(re.search(r"\.[cm]?tsx?$", f.name) for f in files):
        raise Skip("")
    if not config:
        raise Missing("there is no tsconfig.json") if any(package(f, root) == folder for f in files) else Skip("")
    state = plat.state_dir() / "typecheck" / hashlib.sha256(str(config).encode()).hexdigest()[:16]
    state.parent.mkdir(parents=True, exist_ok=True)
    seen, plain = Path(f"{state}.json"), Path(f"{state}.plain")
    cache = [] if plain.exists() else ["--incremental", "--tsBuildInfoFile", f"{state}.tsbuildinfo"]  # doubles the memory: a very large project goes without it
    heap = re.search(r"--max-old-space-size=\d+", read(folder / "package.json"))
    try:
        code, out = sh("types", [tool("tsc", folder, root), "--noEmit", "--pretty", "false", *cache, "-p", str(config)], folder, cap,
                       NODE_OPTIONS=heap[0] if heap else "--max-old-space-size=4096")
    except Skip as why:
        if cache and "memory cap" in str(why):
            plain.touch()
        raise
    found, config_error = located(out, folder), CONFIG_ERROR.search(out)
    if config_error or code and not found:  # with an error in the settings tsc does not look at the code, or looks at it with the wrong rules
        if cache and re.search(r"heap (?:limit|out of memory)", out):
            plain.touch()
        raise Skip(f"no result ({config_error[0][:200] if config_error else why_not(out)})")
    now, known = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), json.loads(read(seen) or "null")
    since = known if isinstance(known, dict) else dict.fromkeys(known or [], "")  # {error: when it was seen first}; a list is the form before 23 December
    hits = on_changed(found, lines)
    near = [f for f in found if f not in hits and since.get(f"{f[0]}: {f[2]}", now) >= turn.since and (f[0] in lines or f[0] in turn.users.files)]
    unsure = known is None and len(found) > len(hits) + len(near)
    if unsure and near:
        turn.notes.append(f"whether type errors beside the changed lines are new (the first check of {folder.name}: {names(f'{os.path.relpath(p, folder)}:{n}' for p, n, _ in near)})")
    new = hits + ([] if unsure else _not_theirs(root, near, turn))
    keep = {f"{p}: {text}": since.get(f"{p}: {text}", "" if unsure else now) for p, n, text in found}
    keep.update({f"{p}: {text}": now if known is None else "open" for p, n, text in new})  # what was reported stays open until it is gone
    plat.atomic_write(seen, json.dumps(keep))
    what = "reports errors, and it is the first one here, so some may be older" if known is None else "reports new errors"
    return report(f"The type check in {folder} {what}:", folder, new, len(found) - len(new)) if new else ""


def _not_theirs(root: Path, found: list[tuple[Path, int, str]], turn: Turn) -> list[tuple[Path, int, str]]:
    theirs = turn_links.theirs(root, turn.ours, turn.since) if found else None
    others = [f for f in found if theirs(f[0])]
    if others:
        turn.notes.append(f"errors in files that somebody else is changing too ({names(f'{os.path.relpath(p, root)}:{n}' for p, n, _ in others)})")
    return [f for f in found if f not in others]


__all__ = ["check"]
