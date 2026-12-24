"""import_paths.py: what an import path of JavaScript or TypeScript can mean: modules, packages, `paths` and `baseUrl` of a tsconfig, globs."""
from __future__ import annotations

import json
import os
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


def _stamp(file: Path) -> "tuple | None":
    try:
        at = file.stat()  # size and inode too: two writes within one tick of the kernel clock carry one time stamp
        return at.st_mtime_ns, at.st_size, at.st_ino
    except OSError:
        return None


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


def entries(root: Path, home: str, part: str = ".") -> set:
    """The modules that an import of the bare package name means: `main`, `module`, `types` and the `.` of `exports`. For a `part` of the package,
    `./button`, what the line of `exports` says that names it, also with a `*`."""
    data, found, star = _manifest(root, home), set(), ""
    exports = data.get("exports")
    if isinstance(exports, dict) and any(k.startswith(".") for k in exports):
        line = part if part in exports else next((k for k in exports if "*" in k and _matches(k.replace("*", "**"), part)), "")
        star = part[line.index("*"):len(part) - len(line) + line.index("*") + 1] if "*" in line else ""
        exports = exports.get(line)
    elif part != ".":
        exports = None
    todo = [exports, *([data.get("main"), data.get("module"), data.get("types")] if part == "." else [])]
    while todo:
        value = todo.pop()
        if isinstance(value, dict):
            todo += value.values()
        elif isinstance(value, str) and (star or "*" not in value):
            found.add(module_of(posixpath.normpath(posixpath.join(home, value.replace("*", star)))))
    return found


class Aliases:
    """`paths` and `baseUrl` of the tsconfig files, nearest folder first, with what each one `extends` inside the repository. Read by pattern: these
    files have comments and trailing commas."""

    def __init__(self, root: Path):
        self.root = root
        self.read: dict = {}  # {tsconfig or package.json: its time stamp}
        self.configs: dict = {}
        self.of = lru_cache(maxsize=None)(self._of)
        self.exists = lru_cache(maxsize=None)(self._exists)
        self.packages = lru_cache(maxsize=None)(self._packages)
        self.installed = lru_cache(maxsize=None)(self._installed)
        self.entries = lru_cache(maxsize=None)(lambda home, part: sorted(entries(root, home, part)))

    def _config(self, file: str) -> tuple:
        """([(text before the *, text after it, is there a *, [places])], the folder of `baseUrl` or None) of one tsconfig."""
        if file in self.configs:
            return self.configs[file]
        self.configs[file], self.read[file] = ([], None), _stamp(self.root / file)  # until it is read: two can extend each other
        try:
            body = (self.root / file).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return self.configs[file]
        here, taken, base = posixpath.dirname(file), [], None
        extends = re.search(r'"extends"\s*:\s*(\[[^\]]*\]|"[^"]*")', body)
        for ref in re.findall(r'"(\.[^"]*)"', extends.group(1) if extends else ""):
            other = posixpath.normpath(posixpath.join(here, ref if ref.endswith(".json") else ref + ".json"))
            if not other.startswith(".."):
                rows, its = self._config(other)
                taken, base = taken + [r for r in rows if r not in taken], base if its is None else its
        own = re.search(r'"baseUrl"\s*:\s*"([^"]+)"', body)
        base = posixpath.normpath(posixpath.join(here, own.group(1))) if own else base
        paths, rows = re.search(r'"paths"\s*:\s*\{(.*?)\}', body, re.S), []
        for name, places in re.findall(r'"([^"]+)"\s*:\s*\[(.*?)\]', paths.group(1) if paths else "", re.S):
            before, star, after = name.partition("*")
            where = [posixpath.normpath(posixpath.join(here if base is None else base, p)) for p in re.findall(r'"([^"]+)"', places)]
            rows.append((before, after, bool(star), where))
        self.configs[file] = rows + taken, base
        return self.configs[file]

    def _of(self, folder: str) -> tuple:
        """The rows and the `baseUrl` folders that hold for the files of `folder`."""
        rows, bases = [], []
        try:
            names = sorted(p.name for p in (self.root / folder).iterdir() if re.fullmatch(r"[tj]sconfig[\w.-]*\.json", p.name))
        except OSError:
            names = []
        for name in names:
            more, base = self._config(posixpath.join(folder, name))
            rows += [r for r in more if r not in rows]
            bases += [base] if base is not None and base not in bases else []
        if not folder:
            return rows, bases
        above = self.of(posixpath.dirname(folder))
        return (rows + above[0], [*bases, *(b for b in above[1] if b not in bases)]) if rows or bases else above

    def _exists(self, module: str) -> bool:
        return any((self.root / f"{module}{more}{ext}").is_file() for more in ("", "/index") for ext in (*JS, ".d.ts"))

    def _packages(self, folder: str) -> dict:
        """{name: folder} of the packages in the workspace around `folder`: the nearest package.json with `workspaces`, or pnpm-workspace.yaml."""
        said = _manifest(self.root, folder).get("workspaces")
        said = said.get("packages") if isinstance(said, dict) else said
        try:
            body = "" if said else (self.root / folder / "pnpm-workspace.yaml").read_text(encoding="utf-8", errors="replace")
            said = said or re.findall(r"""(?m)^\s+-\s*['"]?([^'"#\s]+)""", body.partition("packages:")[2])
        except OSError:
            pass
        if not said:
            return self.packages(posixpath.dirname(folder)) if folder else {}
        found: dict = {}
        self.read[posixpath.join(folder, "package.json")] = _stamp(self.root / folder / "package.json")
        for pattern in [p for p in said if isinstance(p, str) and not p.startswith(("!", "/", ".."))][:50] if isinstance(said, list) else []:
            for one in dict.fromkeys((pattern.replace("**", "*"), pattern.replace("**", "*/*"))):
                for file in sorted((self.root / folder).glob(posixpath.normpath(one) + "/package.json")):
                    home = file.parent.relative_to(self.root).as_posix()
                    if "node_modules" not in file.parts[len(self.root.parts):]:
                        for seen in (f"{home}/package.json", posixpath.dirname(home)):  # the folder above gets a new stamp with a new package
                            self.read[seen] = _stamp(self.root / seen)
                        found.setdefault(_manifest(self.root, home).get("name") or "", home)
        return found

    def _installed(self, folder: str, name: str, home: str) -> bool:
        """Is `name` a real dependency for the files of `folder`? Then node_modules has a folder of its own, and no link into the workspace."""
        for above in _above(folder):
            there = self.root / above / "node_modules" / name
            if there.exists():
                return os.path.realpath(there) != os.path.realpath(self.root / home)
        return False

    def from_package(self, spec: str, importer: str) -> list:
        """The modules that `spec` means when it names a package of the workspace, or a part of one: what its package.json says, then the sources of
        a package that names only its build."""
        here, name = posixpath.dirname(importer), "/".join(spec.split("/")[:2 if spec.startswith("@") else 1])
        home, rest = self.packages(here).get(name), spec[len(name) + 1:]
        if home is None or self.installed(here, name, home):
            return []
        return [*self.entries(home, f"./{rest}" if rest else "."), *(posixpath.join(home, inside, rest).rstrip("/") for inside in ("src", ""))]

    def changed(self) -> bool:
        """Is one of the files that say what a path means not the one that was read?"""
        return any(_stamp(self.root / file) != stamp for file, stamp in self.read.items())

    def places(self, spec: str, importer: str) -> list:
        """Every path that an alias makes of `spec` in the file `importer`."""
        out = []
        for before, after, star, where in self.of(posixpath.dirname(importer))[0]:
            if spec == before + after if not star else spec.startswith(before) and spec.endswith(after):
                out += [p.replace("*", spec[len(before):len(spec) - len(after)]) for p in where]
        return out

    def from_base(self, spec: str, importer: str) -> list:
        """The paths that `spec` means when it starts at a `baseUrl`. A library has such a name too, so it counts only when the file is there."""
        return [posixpath.normpath(posixpath.join(base, spec)) for base in self.of(posixpath.dirname(importer))[1]]

    def resolve(self, spec: str, importer: str) -> "str | None":
        """The module that `spec` means in the file `importer`, None when neither an alias nor `baseUrl` leads anywhere."""
        places = [module_of(p) for p in self.places(spec, importer)]
        if len(places) == 1:  # also when the file is gone
            return places[0]
        return next((p for p in (*places, *map(module_of, self.from_base(spec, importer))) if self.exists(p)), None)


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
