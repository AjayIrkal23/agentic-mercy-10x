"""package_map.py: which package of a repository depends on which, from its manifests and its import lines.

Built on demand by one text search, so it is current and needs no graph. A package is a folder with a manifest; inside one
package (`within`) the parts are its direct subfolders. Import paths are understood for JavaScript / TypeScript and Go; for
other languages only what the manifests state.
"""
from __future__ import annotations

import json
import posixpath
import re
from functools import lru_cache
from pathlib import Path

from . import codesearch as cs
from .import_paths import Aliases

MANIFESTS = ("package.json", "go.mod", "Cargo.toml", "pyproject.toml", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json")
_SPEC = re.compile(r"""(?:\bfrom|\bimport|\brequire\()\s*\(?\s*['"]([^'"]+)['"]""")
_NAME = {"go.mod": r"(?m)^module\s+(\S+)", "Cargo.toml": r'(?m)^name\s*=\s*"([^"]+)"', "pyproject.toml": r'(?m)^name\s*=\s*"([^"]+)"'}


def package_of(path: str, folders) -> str:
    """The nearest folder of `folders` that holds `path`; "" is the root."""
    folder = posixpath.dirname(path)
    while folder and folder not in folders:
        folder = posixpath.dirname(folder)
    return folder


def packages(root, timeout: float = cs.TIMEOUT_S) -> tuple:
    """({folder: {"name", "needs": names its manifest lists}}, note)."""
    found, note = cs._rg(root, "", ["--files", *(f"--glob=**/{m}" for m in MANIFESTS)], timeout=timeout, limit=100_000)
    out = {"": {"name": "", "needs": set()}}
    for path in sorted(cs._rel(f) for f in found):
        folder, kind = posixpath.split(path)
        pkg = out.setdefault(folder, {"name": "", "needs": set()})
        try:
            body = (Path(root) / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if kind == "package.json":
            try:
                data = json.loads(body)
                pkg["name"] = data.get("name") or pkg["name"]
                pkg["needs"] |= {d for k in ("dependencies", "devDependencies", "peerDependencies") for d in data.get(k) or {}}
            except (ValueError, AttributeError, TypeError):
                pass
        elif kind in _NAME:
            named = re.search(_NAME[kind], body)
            pkg["name"] = pkg["name"] or (named.group(1) if named else "")
            pkg["needs"] |= set(re.findall(r"[A-Za-z@][\w./@-]+", body)) - {pkg["name"]}
    return out, note


def _target(spec: str, importer: str, names: dict, home: str, aliases: Aliases) -> "str | None":
    """The path, relative to the root, that an import points at; None for a library."""
    if spec.startswith("."):
        return posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))
    there = aliases.resolve(spec, importer)
    if there is not None:
        return there
    if spec.startswith(("@/", "~/")):
        return posixpath.join(home, "src", spec[2:])
    head = "" if spec.startswith("/") else spec
    while head:
        if head in names:
            return posixpath.join(names[head], spec[len(head):].lstrip("/"))
        head = posixpath.dirname(head)
    return None


def build(root, within: "str | None" = None, timeout: float = cs.TIMEOUT_S) -> tuple:
    """({folder: {"name", "uses": sorted folders}}, note)."""
    pkgs, note = packages(root, timeout)
    names, aliases = {p["name"]: folder for folder, p in pkgs.items() if p["name"]}, Aliases(Path(root))

    @lru_cache(maxsize=None)
    def is_folder(path: str) -> bool:
        """An import can name a folder: always in Go, and in JavaScript when no file has that name."""
        return (Path(root) / path).is_dir() and not any((Path(root) / f"{path}{ext}").is_file() for ext in cs.JS)

    def part(path: str) -> str:
        if within is not None:
            inside = path[len(within) + 1:] if within and path.startswith(within + "/") else ("" if within else path)
            if inside:
                return posixpath.join(within, inside.split("/", 1)[0]) if "/" in inside or is_folder(path) else within
        return package_of(path + "/x", pkgs)

    edges: dict = {} if within is not None else {
        folder: {names[n] for n in p["needs"] if n in names and names[n] != folder} for folder, p in pkgs.items()}
    globs = [f"--glob=*{e}" for e in (*cs.JS, ".go")]
    lines, cut = cs._rg(root, r"""(\bfrom|\bimport|\brequire\()\s*\(?\s*['"][^'"]+['"]|^\s*([\w.]+\s+)?"[\w.~-]+/[^"]+"\s*(//.*)?$""",
                        ["--only-matching", "--no-heading", "--with-filename", "--no-line-number", "--null", *globs],
                        (f"./{within}" if within else ".",), timeout, 20_000_000)
    for ln in lines:
        path, _, body = ln.partition("\0")
        path = cs._rel(path)
        go = re.search(r'"([^"]+)"', body) if path.endswith(".go") else None
        spec = _SPEC.search(body)
        spec = go.group(1) if go else spec.group(1) if spec else ""
        target = _target(spec, path, names, package_of(path, pkgs), aliases) if spec else None
        if target is not None and not target.startswith(".."):
            here, there = part(path), part(target)
            edges.setdefault(here, set())
            if here != there:
                edges[here].add(there)
    return ({folder: {"name": pkgs.get(folder, {}).get("name", ""), "uses": sorted(edges[folder])} for folder in sorted(edges)},
            note or cut)
