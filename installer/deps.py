#!/usr/bin/env python3
"""deps.py: every program the package needs, at the version it was tested with.

``manifest.json`` ``dependencies`` says what each program is for, where it comes from and which older copy of the user is
good enough (``min``). The versions stand in lock files: ``tools.lock.json`` (downloads), ``python/<id>.txt`` (Python tools
with hashes) and ``node/package-lock.json``. One rule decides, on every run:

    ours, another version than the lock      -> install exactly the lock (also the way back after an update)
    the user's, at least ``min``             -> keep it, whatever is newer stays; ours steps back when it comes later
    the same, below ``skill_min``            -> keep it; ours beside it, not on PATH, for bin/mercy-run only
    the user's, older, or missing            -> install ours; ``bin_dir()`` comes first on PATH

Nothing here raises: every step ends as a row ``(id, status)``. ``python3 installer/deps.py`` prints the plan.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable, Iterator, NamedTuple

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for _p in (str(_HERE), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import places  # noqa: E402
import probe  # noqa: E402
import receipt  # noqa: E402
import winutil  # noqa: E402
from safe_fetch import download as _download  # noqa: E402

PYTHON = "3.14"  # what the tools' own environments run on; graphify accepts nothing newer


def load_manifest() -> dict:
    return json.loads((_HERE / "manifest.json").read_text(encoding="utf-8"))


def load_lock() -> dict:
    return json.loads((_HERE / "tools.lock.json").read_text(encoding="utf-8"))["tools"]


def numbers(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version or "")[:4])


class Found(NamedTuple):
    path: str       # "" when missing
    version: str    # "" when unknown
    ours: bool


def bins(dep: dict) -> list[str]:
    return dep.get("bins") or [dep.get("bin") or dep["id"]]


def find(dep: dict, run: Callable = plat.run) -> Found:
    """The copy a new terminal would start: PATH first, then our own folder (not on this PATH yet)."""
    if dep.get("kind") == "git" and plat.IS_WINDOWS:
        import windows  # noqa: PLC0415
        if places.complete(windows.our_git()):
            return Found(str(windows.our_git() / "cmd" / "git.exe"), windows.our_git().name, True)
        if not windows.usable_git():  # Claude Code's Bash tool needs the bash beside it
            return Found("", "", False)
    if dep.get("kind") == "node":
        import node_js  # noqa: PLC0415
        return node_js.find(dep, run)
    name = bins(dep)[0]
    own = places.bin_dir() / places.exe(name)
    path = places.which(name) or (str(own) if own.is_file() else "")
    if not path or (plat.IS_WINDOWS and winutil.store_stub(path)):
        return Found("", "", False)
    if plat.IS_WINDOWS and Path(path).parent == places.bin_dir():
        return Found(path, receipt.version_of(dep["id"]), True)
    if places.ours(path):
        later = behind(name) if dep.get("min") and dep.get("kind") != "ollama" else ""  # one they installed after ours, which hides it
        if later and numbers(version := probe.version(dep, later, run)) >= numbers(dep["min"]):
            return Found(later, version, False)
        return Found(path, places.our_version(path), True)
    return Found(path, probe.version(dep, path, run), False)


def behind(name: str) -> str:
    """What a terminal would start without our folders: the one of our commands comes first on the PATH, and bin/mercy-run adds more."""
    path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if d and Path(d) != places.bin_dir() and not places.ours(d))
    return shutil.which(name, path=path) or ""


def wanted(dep: dict) -> str:
    """The folder name of the locked version: the version, plus the lock's hash where one file pins many packages."""
    if dep["source"] == "lock":
        return load_lock()[dep["id"]]["version"]
    if dep["source"] == "pypi":
        return f"{dep['version']}-{_digest(_HERE / 'python' / (dep['id'] + '.txt'))}"
    if dep["source"] == "npm":
        return _digest(_HERE / "node" / "package-lock.json")
    return dep.get("version", "")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def home(dep: dict) -> Path:
    """Where our versions of it lie."""
    return places.tools_dir() / {"pypi": f"py/{dep['id']}", "npm": "npm"}.get(dep["source"], dep["id"])


def state(dep: dict, found: Found, run: Callable = plat.run) -> str:
    """``ok``, ``missing``, ``old`` (ours or the user's needs replacing) or ``kept`` (the user's own, good enough)."""
    if not found.path:
        return "missing"
    if found.ours:
        whole = found.version == wanted(dep) and (dep["source"] != "pypi" or places.complete(home(dep) / wanted(dep)))
        return "ok" if whole and not probe.dead(dep, found.path, run) else "old"
    if not found.version:
        return "kept"
    want = numbers(dep.get("version") or (wanted(dep) if dep["source"] == "lock" else ""))
    if want and numbers(found.version) >= want:
        return "ok"
    direct = Path(found.path).parent == places.bin_dir() and not Path(found.path).is_symlink()
    if direct or numbers(found.version) < numbers(dep.get("min") or dep.get("version") or ""):
        return "old"  # a plain file in ~/.local/bin came from an installer script, ours or the tool's
    return "kept"


def not_here(dep: dict) -> str:
    """"" when this dependency belongs on this machine, else the reason why not."""
    if places.os_name() not in dep.get("systems", ["linux", "darwin", "windows"]):
        return f"not on {places.os_name()}"
    if why := (dep.get("not_for") or {}).get(places.platform_key()):
        return why
    if dep.get("only_if") and not places.which(dep["only_if"]):
        return f"no {dep['only_if']} here"
    if dep.get("kind") == "ollama":
        import ollama_setup  # noqa: PLC0415
        if ollama_setup.remote():
            return f"uses {plat.ollama_url()}"
        if not places.which("ollama") and ollama_setup.probe() is not None:
            return "a server already answers"
    return ""


def no_build(dep: dict) -> str:
    """"" when we can install it here, else what the user would have to do or why nobody can."""
    if dep["source"] != "lock":
        return ""
    tool, key = load_lock()[dep["id"]], places.platform_key()
    return "" if key in tool["files"] else (tool.get("missing") or {}).get(key, f"no build for {key}")


def npm_folder() -> Path:
    return places.tools_dir() / "npm" / _digest(_HERE / "node" / "package-lock.json")


def our_command(name: str) -> bool:
    """The user has none of their own under this name (theirs stays, whatever its version)."""
    found = places.which(name)
    return not found or places.ours(found)


def _npm_state(dep: dict) -> str:
    """npm tools count as one: the folder of this lock file, with every command leading there on a Node that is new enough."""
    import node_js  # noqa: PLC0415
    folder, node = npm_folder(), node_js.path()
    if not places.complete(folder):
        return "missing"
    for name, entry in dep["commands"].items():
        start, text = places.starter(name, folder / "node_modules" / entry, node)
        if not our_command(name):
            continue
        if not places.which(name) or not start.is_file() or start.read_bytes() != text.encode():
            return "old"
    return "ok"


def ensure_one(dep: dict, *, dry_run: bool = False, run: Callable = plat.run, download: Callable = _download) -> str:
    if why := not_here(dep):
        return f"SKIP({why})"
    found = Found("", "", True) if dep["source"] == "npm" else find(dep, run)
    st = _npm_state(dep) if dep["source"] == "npm" else state(dep, found, run)
    if dep.get("kind") == "node" and st in ("ok", "kept") and not dry_run:
        import node_js  # noqa: PLC0415
        node_js.commands(run)
    elif st in ("ok", "kept") and not found.ours and not dry_run:
        for name in bins(dep):
            places.unpoint(name)
    if st == "ok":
        return f"PRESENT {found.version}".rstrip()
    if st == "kept":
        import sources  # noqa: PLC0415
        return sources.kept(dep, found, dry_run, run, download)
    if why := no_build(dep):
        return f"MISSING({why})" if not found.path else f"KEPT (yours: {found.version}; {why})"
    want = dep.get("version") or (load_lock()[dep["id"]]["version"] if dep["source"] == "lock" else wanted(dep))
    how, change = "INSTALL", str(want)
    if found.ours and found.version == wanted(dep):
        change += ", the old copy could not start"
    elif found.path:
        how, change = "UPDATE", f"{found.version or '?'} -> {want}"
    if dry_run:
        return f"WOULD-{how} {change}"
    try:
        import sources  # noqa: PLC0415
        if "could not start" in change:
            (home(dep) / wanted(dep) / places.COMPLETE).unlink(missing_ok=True)  # or its folder counts as finished
        links = sources.KINDS[dep.get("kind") or dep["source"]](dep, run, download)
        places.put_on_path()
        receipt.add("tool", dep["id"], version=str(want), folder=wanted(dep), paths=[str(p) for p in links])
        if links and (why := probe.dead(dep, str(links[0]), run)):
            return f"WARN(installed, but it does not start: {why[:160]})"
        return f"{how}{'D' if how == 'UPDATE' else 'ED'} {change}"
    except Exception as exc:  # noqa: BLE001 - offline, a bad archive or a full disk is a row, not a crash
        return f"WARN({type(exc).__name__}: {str(exc)[:160]})"


def ensure(*, dry_run: bool = False, only: set[str] | None = None, run: Callable = plat.run,
           download: Callable = _download) -> Iterator[tuple[str, str]]:
    """All dependencies, in manifest order (uv and node come before what needs them), each row when it is done."""
    places.put_on_path()
    for d in load_manifest()["dependencies"]:
        if not only or d["id"] in only:
            yield d["id"], ensure_one(d, dry_run=dry_run, run=run, download=download)
    if not dry_run:
        import sources  # noqa: PLC0415
        sources.note_for_skills(run)  # where bin/mercy-run finds what this pass brought


def tidy(manifest: dict) -> list[tuple[str, str]]:
    """Versions nobody needs any more; the present one and the one before stay (open sessions, the way back)."""
    return [(d["id"], f"REMOVED old copies: {', '.join(gone)}") for d in manifest["dependencies"] if (gone := places.prune(home(d), {wanted(d)}))]


if __name__ == "__main__":
    places.leave_project()
    for _id, _status in ensure(dry_run=True):
        print(f"  {_id:18s} {_status}")
