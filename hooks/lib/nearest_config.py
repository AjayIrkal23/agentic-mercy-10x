"""nearest_config.py: makes the jcodemunch server read an import path by the tsconfig nearest to the importing file, and by the names of the packages in
its workspace, as the compiler does.

By itself the tool knows neither `baseUrl` nor `@shop/shared`, and of two apps with the same alias only one. So `find_importers`, `get_blast_radius` and
`get_call_hierarchy` found nobody for files in use, and the change of one of them was rated without risk. Its index keeps the paths as they are
written and reads them at every question, so no index has to be built again.

Runs in jcodemunch's own Python, called by jcodemunch_launcher.py.
"""
from __future__ import annotations

import posixpath
from pathlib import Path
from types import SimpleNamespace

from .import_paths import JS, Aliases


class Table(dict):
    """The tool's one table of aliases for a repository, which also knows the tsconfig files. Never taken for an empty one."""

    def __init__(self, table, aliases):
        super().__init__(table)
        self.aliases = aliases

    def __bool__(self):
        return True


class Nearest:
    """Stands in place of two functions of `jcodemunch_mcp.parser.imports`. Raises, and leaves them as they are, when a version works in another way."""

    def __init__(self, imports):
        self.plain, self.tables = (imports._load_tsconfig_aliases, imports._resolve_specifier_uncached), {}
        imports._load_tsconfig_aliases, imports._resolve_specifier_uncached = self.load, self.resolve
        try:
            probe = Table({}, SimpleNamespace(places=lambda *_: [], from_package=lambda *_: [], from_base=lambda spec, importer: [f"app/src/{spec}"]))
            if imports.resolve_specifier("one/two", "app/src/three/four.ts", frozenset({"app/src/one/two.ts"}), probe) != "app/src/one/two.ts":
                raise LookupError("resolve_specifier works in another way")
        except Exception:
            imports._load_tsconfig_aliases, imports._resolve_specifier_uncached = self.plain
            raise

    def load(self, root, *more, **named):
        """The same object as long as nothing changed: the tool remembers its answers by it."""
        plain, have = self.plain[0](root, *more, **named), self.tables.get(root)
        if root and (have is None or have != plain or have.aliases.changed()):
            have = self.tables[root] = Table(plain, Aliases(Path(root)))
        return have or plain

    def resolve(self, spec, importer, files, table=None, *more, **named):
        if isinstance(table, Table) and spec and spec[0] not in "./" and importer.endswith(JS):
            here = posixpath.dirname(importer) or "."
            try:
                places = [p for rule in (table.aliases.places, table.aliases.from_base, table.aliases.from_package) for p in rule(spec, importer)]
            except Exception:  # noqa: BLE001 - the repository may be somebody else's: a strange tsconfig must not take every answer away
                places = ()
            for place in places:
                found = self.plain[1](f"./{posixpath.relpath(place, here)}", importer, files)
                if found:
                    return found
        return self.plain[1](spec, importer, files, table, *more, **named)
