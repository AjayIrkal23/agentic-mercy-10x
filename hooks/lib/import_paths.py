"""import_paths.py: what an import path of JavaScript or TypeScript can mean: modules, packages, the aliases of a tsconfig, globs."""
from __future__ import annotations

import json
import posixpath
import re
from functools import lru_cache
from pathlib import Path

from .codesearch import JS

_END = re.compile(r"(/index)?(\.d)?(\.[cm]?[jt]sx?|\.vue|\.svelte|\.astro|\.mdx)?/?$")
_GLOBS = re.compile(r"""import\.meta\.glob(?:Eager)?\s*(?:<[^()]*>)?\(\s*(\[[^\]]*\]|['"`][^'"`]+['"`])|require\.context\(\s*(['"`][^'"`]+['"`])""")


def module_of(path: str) -> str:
    """A path without its extension and without `/index`: what import lines name."""
    return _END.sub("", path)


def _manifest(root: Path, folder: str) -> dict:
    try:
        data = json.loads((root / folder / "package.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def package_of(root: Path, folder: str) -> tuple:
    """(name, folder) of the nearest package.json at or above `folder`."""
    while True:
        if (root / folder / "package.json").is_file():
            name = _manifest(root, folder).get("name")
            return (name if isinstance(name, str) else ""), folder
        if not folder:
            return "", ""
        folder = posixpath.dirname(folder)


def entries(root: Path, home: str) -> set:
    """The modules that an import of the bare package name means: `main`, `module`, `types` and the `.` of `exports`."""
    data, found = _manifest(root, home), set()
    exports = data.get("exports")
    if isinstance(exports, dict) and any(k.startswith(".") for k in exports):
        exports = exports.get(".")
    todo = [data.get("main"), data.get("module"), data.get("types"), exports]
    while todo:
        value = todo.pop()
        if isinstance(value, dict):
            todo += value.values()
        elif isinstance(value, str) and "*" not in value:
            found.add(module_of(posixpath.normpath(posixpath.join(home, value))))
    return found


class Aliases:
    """The `paths` of the tsconfig files, nearest folder first. Read by pattern: these files have comments and trailing commas."""

    def __init__(self, root: Path):
        self.root = root
        self.of = lru_cache(maxsize=None)(self._of)
        self.exists = lru_cache(maxsize=None)(self._exists)

    def _of(self, folder: str) -> list:
        """[(text before the *, text after it, is there a *, [places])]"""
        found = []
        try:
            configs = [p for p in (self.root / folder).iterdir() if re.fullmatch(r"[tj]sconfig[\w.-]*\.json", p.name)]
        except OSError:
            configs = []
        for config in sorted(configs):
            try:
                body = config.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            base = re.search(r'"baseUrl"\s*:\s*"([^"]+)"', body)
            base = posixpath.join(folder, base.group(1) if base else ".")
            paths = re.search(r'"paths"\s*:\s*\{(.*?)\}', body, re.S)
            for name, places in re.findall(r'"([^"]+)"\s*:\s*\[(.*?)\]', paths.group(1) if paths else "", re.S):
                before, star, after = name.partition("*")
                row = (before, after, bool(star), [posixpath.normpath(posixpath.join(base, p)) for p in re.findall(r'"([^"]+)"', places)])
                if row not in found:
                    found.append(row)
        return found + (self.of(posixpath.dirname(folder)) if folder else [])

    def _exists(self, module: str) -> bool:
        return any((self.root / f"{module}{more}{ext}").is_file() for more in ("", "/index") for ext in (*JS, ".d.ts"))

    def places(self, spec: str, importer: str) -> list:
        """Every path that an alias makes of `spec` in the file `importer`."""
        out = []
        for before, after, star, where in self.of(posixpath.dirname(importer)):
            if spec == before + after if not star else spec.startswith(before) and spec.endswith(after):
                out += [p.replace("*", spec[len(before):len(spec) - len(after)]) for p in where]
        return out

    def resolve(self, spec: str, importer: str) -> "str | None":
        """The module that `spec` means in the file `importer`, None when no alias leads anywhere."""
        places = [module_of(p) for p in self.places(spec, importer)]
        return places[0] if len(places) == 1 else next((p for p in places if self.exists(p)), None)


def _matches(pattern: str, path: str) -> bool:
    """`*` stays inside a folder, `**` does not, `{a,b}` is a choice."""
    signs = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    out = ""
    for part in re.split(r"(\*\*/|\*\*|\*|\?|\{[^}]*\})", pattern):
        choice = "|".join(re.escape(p).replace(r"\*", "[^/]*") for p in part[1:-1].split(",")) if part.startswith("{") else ""
        out += signs.get(part) or (f"(?:{choice})" if choice else re.escape(part))
    return re.fullmatch(out, path) is not None


def glob_takes(body: str, importer: str, file: str, aliases: Aliases) -> bool:
    """Does an `import.meta.glob` or `require.context` in the text `body` of `importer` load `file`?"""
    here = posixpath.dirname(importer)
    for listed, context in _GLOBS.findall(body):
        if context:
            if file.startswith(posixpath.normpath(posixpath.join(here, context[1:-1])) + "/"):
                return True
            continue
        taken = False
        for pattern in re.findall(r"""['"`]([^'"`]+)['"`]""", listed):
            out, pattern = pattern.startswith("!"), pattern.lstrip("!")
            if pattern.startswith("/"):  # the root of the web project, which lies at or above the importer
                paths = [posixpath.join(home, pattern[1:]) for home in _above(here)]
            else:
                paths = [posixpath.normpath(posixpath.join(here, pattern))] if pattern.startswith((".", "*")) else aliases.places(pattern, importer)
            if any(_matches(p, file) for p in paths):
                taken = not out
        if taken:
            return True
    return False


def _above(folder: str) -> list:
    out = [folder]
    while folder:
        folder = posixpath.dirname(folder)
        out.append(folder)
    return out
