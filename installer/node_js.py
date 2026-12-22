"""node_js.py: Node for our npm tools and servers, without taking over the user's.

They name the Node they run on by its path: the user's when it is new enough, else ours. ``node``, ``npm`` and ``npx`` become commands only on a
machine without any Node: our folder comes first on the PATH, so in front of somebody's nvm every terminal would start ours and ``nvm use`` would
change nothing (tried 2026-12-22). Where ``npm install -g`` puts things stands in our npm's own ``npmrc``; with a ``prefix`` in ``~/.npmrc`` nvm refuses
to work. Pure standard library.
"""
from __future__ import annotations

import glob
import os
import re
from pathlib import Path
from typing import Callable, Iterator

import deps
import places
import probe
import receipt
import unpack
import winutil
from lib import platform as plat  # deps put hooks/ on sys.path

NAMES = ("node", "npm", "npx")
# A start menu, a service, or a shell that loads nvm late shows no Node on the PATH.
KEPT = ("~/.nvm/versions/node/*/bin/node", "~/.local/share/fnm/node-versions/*/installation/bin/node", "~/.volta/tools/image/node/*/bin/node",
        "~/Library/Application Support/fnm/node-versions/*/installation/bin/node", "~/.local/share/mise/installs/node/*/bin/node",
        "~/.asdf/installs/nodejs/*/bin/node", "~/.nodenv/versions/*/bin/node", "/opt/homebrew/bin/node", "/usr/local/bin/node",
        "%APPDATA%/nvm/*/node.exe", "%LOCALAPPDATA%/nvm/*/node.exe", "%APPDATA%/fnm/node-versions/*/installation/node.exe",
        "%LOCALAPPDATA%/Volta/tools/image/node/*/node.exe", "%ProgramFiles%/nodejs/node.exe")
SHIM = re.compile(r"[\\/]shims[\\/]|[\\/]\.?volta[\\/](bin[\\/])?node", re.I)  # runs another version in every project


def _parts(root: Path) -> tuple[Path, Path]:
    """The program and npm's folder in a Node that lies in ``root``."""
    if plat.IS_WINDOWS:
        return root / "node.exe", root / "node_modules" / "npm"
    return root / "bin" / "node", root / "lib" / "node_modules" / "npm"


def _folder() -> Path:
    return places.tools_dir() / "node" / deps.load_lock()["node"]["version"]


def _version(path: str, run: Callable) -> str:
    if SHIM.search(path):
        return ""
    named = re.search(r"[\\/]v?(\d+\.\d+\.\d+)[\\/]", path)
    return named[1] if named else probe.version({}, path, run)


def theirs(run: Callable = plat.run) -> Iterator[tuple[str, str]]:
    """Every Node of the user, (path, version): the one their terminal starts, then what version managers keep, the newest first."""
    first = next((f for f in (places.which("node"), deps.behind("node")) if f and not places.ours(f)), "")
    if first:
        if "fnm_multishells" in first:  # a folder of this one shell, gone after a restart
            first = os.path.realpath(first)
        yield first, _version(first, run)
    kept = [hit for k in KEPT for hit in glob.glob(os.path.expanduser(os.path.expandvars(k))) if hit != first]
    yield from sorted(((k, _version(k, run)) for k in kept), key=lambda row: deps.numbers(row[1]), reverse=True)


def find(dep: dict, run: Callable = plat.run) -> deps.Found:
    """What our tools and servers run on. One of the user's that is too old does not count, and stays."""
    if places.complete(_folder()):
        return deps.Found(str(_parts(_folder())[0]), _folder().name, True)
    for path, version in theirs(run):
        if deps.numbers(version) >= deps.numbers(dep["min"]):
            return deps.Found(path, version, False)
    linked = places.which("node") or ""
    if not places.ours(linked):
        return deps.Found("", "", False)
    return deps.Found(linked, receipt.version_of("node") if plat.IS_WINDOWS else places.our_version(linked), True)


def path() -> str:
    dep = next(d for d in deps.load_manifest()["dependencies"] if d.get("kind") == "node")
    return find(dep).path or str(_parts(_folder())[0])


def npm() -> list[str]:
    """npm as the start of a command line, on that same Node."""
    node = Path(path())
    for script in (_parts(node.parent if plat.IS_WINDOWS else node.parents[1])[1] / "bin" / "npm-cli.js", Path(os.path.realpath(node.with_name("npm")))):
        if script.suffix == ".js" and script.is_file():
            return [str(node), str(script)]
    return [places.which("npm") or "npm"]


def install(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import sources  # noqa: PLC0415
    folder = _folder()
    if not places.complete(folder):
        archive = sources.fetch_archive("node", places.tools_dir() / "cache", download)
        unpack.tree(archive, places.fresh(folder))
        # else `npm install -g` would write into this version's folder; npm fills in the variable
        prefix = r"${APPDATA}\npm" if plat.IS_WINDOWS else "${HOME}/.local"
        (_parts(folder)[1] / "npmrc").write_text(f"prefix={prefix}\n", encoding="utf-8", newline="\n")
        places.finish(folder)
        winutil.drop(archive)
    return commands(run)


def commands(run: Callable = plat.run) -> list[Path]:
    """Ours are commands while the user has no Node, and step back when one came."""
    if next(theirs(run), None):
        for name in NAMES:
            places.unpoint(name)
        return []
    if not places.complete(_folder()):
        return []
    node, npm_folder = _parts(_folder())
    return [places.point("node", node)] + [places.point(n, npm_folder / "bin" / f"{n}-cli.js", str(node)) for n in ("npm", "npx")]
