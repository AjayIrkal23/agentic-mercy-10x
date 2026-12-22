"""importers.py: which files lead to a file, without an index.

One import path can mean many files (`./types`, `@/lib/utils`), so every path is resolved against the file it stands in, with the
`paths` of the nearest tsconfig. What leads to a file, and the kind it gets:

  JavaScript, TypeScript  `import`: import, export from, require and a lazy `import(...)`, also over several lines. `path`: any other quoted
                          path, `new Worker(new URL("./x.ts", import.meta.url))`; `glob`: a pattern of `import.meta.glob` that takes it;
                          `mock`: `vi.mock("x")`, only for files that do nothing else with it
  Python                  `import`, also in brackets; `string`: a dotted name, as in `patch("app.orders.total")`
  Go                      `import` of its package, by the module path in go.mod; `same folder`: a file beside it that uses its names

When nothing does, files of other kinds that name its path are looked for (`named`, `document`): a page, package.json, a Dockerfile.
In doubt a file is named rather than left out.
"""
from __future__ import annotations

import posixpath
import re
from pathlib import Path

from .codesearch import JS, PROSE, TIMEOUT_S, Answer, Hit, _kind, _rel, outline, text
from .import_paths import Aliases, entries, glob_takes, module_of, package_of  # noqa: F401  (package_of is used by codefind)

LIMIT = 200_000
WIDE = 100_000  # characters of a line that are read: one import can hold 60 names, and only machines write longer lines
_QUOTED = re.compile(r"""(['"`])([^'"`\s]+)\1""")
_BEFORE = r"(?:\bfrom|\bimport|\brequire\(|[mM]ock\w*\(|Actual\()\s*\(?\s*"
_DOTS = r"""\.\.?(?:/\.\.)*/?"""  # `from '..'` names no folder at all
_ORDER = ("import", "glob", "path", "string", "same folder", "mock", "named", "document")


def _js_means(spec: str, importer: str, target: str, own: tuple, aliases: Aliases) -> bool:
    """Does the path `spec`, written in `importer`, mean the module `target`? `own`: name, folder and entry files of its package."""
    spec, here = re.sub(r"(?<=.)[?#].*$", "", spec), posixpath.dirname(importer)
    named = module_of(spec) != spec  # with an extension: "/src/main.tsx" is a file, "/health" is the address of a route
    if "${" in spec and not named:  # so is `${BASE}/history`
        return False
    if "/" not in spec and named:  # path.join(__dirname, "worker.js")
        return posixpath.basename(target) == module_of(spec) and (target.startswith(f"{here}/") or not here)
    spec = module_of(spec)
    if spec.startswith(".") or not spec:
        return posixpath.normpath(posixpath.join(here, spec)) == (target or ".")
    if spec.startswith("/"):  # from the root of a web page
        return named and ("/" + target).endswith(spec)
    there = aliases.resolve(spec, importer)
    if there is not None:
        return there == target
    name, home, entry = own
    if name and (spec == name or spec.startswith(name + "/")):  # what a package calls its parts is up to its `exports`
        inside, rest = posixpath.relpath(target or ".", home or "."), spec[len(name) + 1:]
        return posixpath.basename(rest) == posixpath.basename(inside) if rest else inside in (".", "src", "lib") or target in entry
    first, _, tail = spec.partition("/")  # an alias of the bundler, `@/components/Foo`, or a path from a source folder, `components/Foo`
    return bool(tail) and ("/" + target).endswith("/" + (tail if first[0] in "@~#$" else spec))


class _Bodies(dict):
    """Texts of files by path, read once."""

    def __init__(self, root: Path):
        super().__init__()
        self.root = root

    def __missing__(self, path: str) -> str:
        try:
            self[path] = (self.root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            self[path] = ""
        return self[path]


def _js(root: Path, file: str, timeout: float) -> Answer:
    folder, base = posixpath.split(file)
    index = posixpath.splitext(base)[0] == "index"
    target = module_of(file) if folder or not index else ""
    name, home = package_of(root, folder)
    own, aliases, bodies = (name, home, entries(root, home) if name else ()), Aliases(root), _Bodies(root)
    words = {posixpath.basename(target)} | ({"index"} if index else set()) | ({name} if name and (index or target in own[2]) else set())
    ends = "|".join(re.escape(w) for w in sorted(words) if w)
    pattern = rf"""['"`]([^'"`\s]*/)?({ends})(/index)?(\.\w+)*([?#][^'"`\s]*)?['"`]|\bimport\.meta\.glob|\brequire\.context\("""
    if index:
        pattern += rf"""|{_BEFORE}['"`]{_DOTS}['"`]"""
    found = text(root, pattern, globs=[f"*{e}" for e in (*JS, ".html")], timeout=timeout, limit=LIMIT, columns=WIDE)
    hits = []
    for h in found.hits:
        if ("import.meta.glob" in h.text or "require.context" in h.text) and glob_takes(bodies[h.path], h.path, file, aliases):
            hits.append(Hit(h.path, h.line, h.text, "glob"))
        for m in _QUOTED.finditer(h.text):
            before = h.text[:m.start()]
            if re.match(r"\s*(//|\*|/\*(?!.*\*/)|<!--)", before) or (m.group(1) == "`" and "/" not in m.group(2)):
                continue  # a comment, and `name.ts` in the middle of one
            if re.fullmatch(_DOTS, m.group(2)) and not re.search(_BEFORE + "$", before):
                continue  # split(".")
            if _js_means(m.group(2), h.path, target, own, aliases):
                if not before.strip():  # the call began on a line above
                    before = "\n".join(bodies[h.path].split("\n")[max(0, h.line - 4):h.line - 1]) + "\n"
                before = re.sub(r"/\*.*?\*/", "", before, flags=re.S)
                mock = re.search(r"(?:[mM]ock\w*|Actual)\s*(?:<.*>)?\(\s*$", before)
                hits.append(Hit(h.path, h.line, h.text, "mock" if mock else "import" if re.search(_BEFORE + "$", before) else "path"))
    return Answer(hits, found.complete, found.note)


def _py_means(line: str, importer: str, target: str) -> bool:
    """Does a Python import statement, written on one line, mean the module `target`?"""
    m = re.match(r"\s*(?:from\s+(\.*)([\w.]*)\s+)?import\s+(.*)", line)
    if not m:
        return False
    dots, module, names = m.group(1) or "", (m.group(2) or "").replace(".", "/"), re.findall(r"(?:^|,)\s*\(?\s*([\w.]+)", m.group(3))
    if dots:
        folder = posixpath.dirname(importer)
        for _ in dots[1:]:
            folder = posixpath.dirname(folder)
        base = posixpath.join(folder, module).rstrip("/")
        return target in (base, *(posixpath.join(base, n) for n in names))
    paths = [module, *(f"{module}/{n}" for n in names)] if module else [n.replace(".", "/") for n in names]
    return any(("/" + target).endswith("/" + p) for p in paths)


def _py(root: Path, file: str, timeout: float) -> Answer:
    folder, base = posixpath.split(file)
    target = folder if base.startswith("__init__.") else posixpath.join(folder, posixpath.splitext(base)[0])
    mod, bodies = re.escape(posixpath.basename(target)), _Bodies(root)
    own_line = rf"^\s*(?:\w+(?:\s+as\s+\w+)?\s*,\s*)*{mod}(?:\s+as\s+\w+)?\s*(?:[,)#\\].*)?$"  # inside `from x import (`
    pattern = rf"""^\s*(from\s+([\w.]*\.)?{mod}\s+import\b|(from\s+[\w.]+\s+)?import\s(.*\W)?{mod}(\W|$))|{own_line}|['"](\w+\.)+{mod}(\.\w+)*['"]"""
    if target == folder:
        pattern += r"|^\s*from\s+\.+\s+import\b"  # names no folder at all
    found = text(root, pattern, globs=["*.py", "*.pyi"], timeout=timeout, limit=LIMIT, columns=WIDE)
    hits = []
    for h in found.hits:
        if _py_means(h.text, h.path, target):
            hits.append(Hit(h.path, h.line, h.text, "import"))
        elif re.match(own_line, h.text):
            plain = re.sub(r"#[^\n]*", "", bodies[h.path])
            for m in re.finditer(r"^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]*(?:\(([^)]*)\)|((?:[^\n\\]|\\\r?\n)*))", plain, re.M):
                names = " ".join((m.group(2) or m.group(3) or "").replace("\\", " ").split())
                if _py_means(f"from {m.group(1)} import {names}", h.path, target):
                    hits.append(Hit(h.path, plain.count("\n", 0, m.start()) + 1, f"from {m.group(1)} import {names}", "import"))
        for dotted in re.findall(r"""['"]((?:\w+\.)+\w+)['"]""", h.text):
            parts = dotted.split(".")
            if any(("/" + target).endswith("/" + "/".join(parts[:n])) for n in range(2, len(parts) + 1)):
                hits.append(Hit(h.path, h.line, h.text, "string"))
    return Answer(hits, found.complete, found.note)


def _go(root: Path, file: str, timeout: float) -> Answer:
    folder, bodies = posixpath.dirname(file), _Bodies(root)
    home, module = folder, re.search(r"(?m)^module\s+\"?([^\s\"]+)", bodies[posixpath.join(folder, "go.mod")])
    while home and not module:
        home = posixpath.dirname(home)
        module = re.search(r"(?m)^module\s+\"?([^\s\"]+)", bodies[posixpath.join(home, "go.mod")])
    if module:
        path = module.group(1) if home == folder else f"{module.group(1)}/{posixpath.relpath(folder, home or '.')}"
        found = text(root, f'"{path}"', fixed=True, globs=["*.go"], timeout=timeout, limit=LIMIT)
    else:
        found = text(root, rf'"([^"]*/)?{re.escape(posixpath.basename(folder))}"', globs=["*.go"], timeout=timeout, limit=LIMIT)
    hits = [Hit(h.path, h.line, h.text, "import") for h in found.hits]
    rows, note = outline(root, [file], timeout)
    names = {i["name"] for row in rows for i in row.get("items", ()) if i.get("name")} - {"main", "init", "_"}
    beside = [f"./{posixpath.join(folder, p.name)}" for p in sorted((root / folder).glob("*.go")) if p.name != posixpath.basename(file)]
    if names and beside:
        near = text(root, rf"\b({'|'.join(map(re.escape, sorted(names)))})\b", paths=beside, timeout=timeout, limit=LIMIT)
        hits += [Hit(h.path, h.line, h.text, "same folder") for h in near.hits if _kind("", h.text, h.path) != "comment"]
        note = note or near.note
    note = found.note or note
    return Answer(hits, not note, note)


def _named(root: Path, file: str, timeout: float) -> Answer:
    """Files of any kind in which the path of `file` stands, from their own folder, from the root, or its last two parts."""
    base = re.escape(posixpath.basename(file))
    found = text(root, rf"(^|[^\w.-]){base}([^\w-]|$)", timeout=timeout, limit=LIMIT)
    hits = []
    for h in found.hits:
        for path in re.findall(rf"[\w@~.\-/]*{base}(?![\w-])", h.text):
            short = re.sub(r"^(?:[@~]?/|\./|\.\./)+", "", path)
            if file in (short, posixpath.normpath(posixpath.join(posixpath.dirname(h.path), path))) or ("/" in short and f"/{file}".endswith("/" + short)):
                hits.append(Hit(h.path, h.line, h.text, "document" if h.path.endswith(PROSE) else "named"))
    return Answer(hits, found.complete, found.note)


def importers(root, file: str, timeout: float = TIMEOUT_S) -> Answer:
    """Files that lead to `file` (relative to the root), each once, with its strongest kind."""
    root, file = Path(root), _rel(str(file))
    ext = posixpath.splitext(file)[1]
    look = _js if ext in JS else _py if ext in (".py", ".pyi") else _go if ext == ".go" else None
    if look is None:
        return Answer([], False, f"imports of {ext or 'this kind of'} files are not understood here; `text` finds its name")
    found = look(root, file, timeout)
    if not [h for h in found.hits if h.path != file]:
        more = _named(root, file, timeout)
        found = Answer(more.hits, found.complete and more.complete, found.note or more.note)
    best: dict = {}
    for h in sorted(found.hits, key=lambda h: (_ORDER.index(h.kind), h.path, h.line)):
        if h.path != file:
            best.setdefault(h.path, h)
    return Answer(list(best.values()), found.complete, found.note)
