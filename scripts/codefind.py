#!/usr/bin/env python3
"""codefind: find things in a repository of any size, without an index.

  codefind.py text PATTERN [FOLDER]   lines that match a regular expression (-F: plain text, -w: whole word, -i: any case)
  codefind.py def NAME [FOLDER]       where a name is defined, also inside functions and objects ("local")
  codefind.py uses NAME [FOLDER]      imports, calls and mentions of a name, counted per package
  codefind.py uses path/to/file.ts    files that import, load or mock a file
  codefind.py map [PACKAGE] [--json]  which package depends on which; with a package also the folders inside it

The last line says what was covered and what this search cannot see. Exit code 0: found, 1: nothing found in what the last line
names, 2: the answer is incomplete.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import codesearch as cs  # noqa: E402
from lib import coverage, platform as plat  # noqa: E402
from lib import importers as im  # noqa: E402
from lib import package_map as pm  # noqa: E402
from lib.shards import relative, unindexed  # noqa: E402

SHOW = 40           # lines of code printed
TIMEOUT_S = 100.0   # the first search after a restart reads a cold disk; Claude's shell stops at 120 s
LEAD = {"import": "import it", "glob": "load it by a pattern", "path": "name its path", "string": "name its module in a string",
        "same folder": "in its folder use its names", "mock": "only mock it", "named": "of another kind name its path", "document": "documents name its path"}
_JS = ("quoted paths in JavaScript and TypeScript that lead to this file. Not seen: a path put together at run time, a file that a framework "
       "loads by its folder, and a name that an index file passes on (`uses NAME`)")
FILE_HOW = {".py": "import statements, and strings that name the module. Not seen: a name put together at run time",
            ".pyi": "import statements, and strings that name the module. Not seen: a name put together at run time",
            ".go": "imports of its package, and the files of its folder that use names of this file"}


def git_root(start: Path) -> "Path | None":
    return next((d for d in (start, *start.parents) if (d / ".git").exists()), None)


def index_part(root: Path, path: str) -> None:
    """In a repository too large for one index, a looked-up definition gets its part indexed in the background."""
    if unindexed(coverage.coverage(root).get("jcodemunch") or {}, path):
        plat.spawn_detached([plat.python_exe(), str(plat.hooks_dir() / "index-lifecycle.py"), "reprobe", "--root", str(root),
                             "--path", str(root / path)], cwd=str(plat.hooks_dir()))


def show(hits, label=lambda h: "") -> None:
    for h in hits[:SHOW]:
        print(f"{h.path}:{h.line}: {label(h)}{h.text.strip()[:180]}")
    if len(hits) > SHOW:
        print(f"... {len(hits) - SHOW:,} more of {len(hits):,}. A folder as the last argument narrows this.")


def per_package(root: Path, hits) -> None:
    folders, seen = {}, {}

    def package(path: str) -> str:
        folder = path.rpartition("/")[0]
        if folder not in seen:
            has = any((root / folder / m).is_file() for m in pm.MANIFESTS)
            seen[folder] = folder if has or not folder else package(folder)
        return seen[folder]
    for h in hits:
        folders.setdefault(package(h.path), []).append(h)
    if len(folders) > 1:
        print("per package:")
        for folder, group in sorted(folders.items(), key=lambda kv: -len(kv[1]))[:20]:
            name = im.package_of(root, folder)[0]
            kinds = ", ".join(f"{n} {k}" for k, n in Counter(h.kind for h in group).most_common())
            print(f"  {folder or '(root)'}{f' [{name}]' if name else ''}: {len({h.path for h in group})} files, {kinds}")
        if len(folders) > 20:
            print(f"  ... and {len(folders) - 20} more packages")


def do_map(root: Path, wanted: str, as_json: bool) -> tuple:
    parts, note = pm.build(root, timeout=TIMEOUT_S)
    if as_json:
        print(json.dumps({"packages": parts, "complete": not note}))
        return 0, None
    label = lambda f: f"{f or '(root)'}{' [' + parts[f]['name'] + ']' if parts.get(f, {}).get('name') else ''}"  # noqa: E731
    if not wanted:
        for f, p in list(parts.items())[:200]:
            print(f"{label(f)} uses: {', '.join(label(u) for u in p['uses']) or 'no other package'}")
        if len(parts) > 200:
            print(f"... {len(parts) - 200} more packages; name one to see it")
        return (2 if note else 0 if parts else 1), note
    rel = relative(root, root / wanted)
    folder = next((f for f, p in parts.items() if p["name"] == wanted), rel if rel is not None and (root / rel).is_dir() else None)
    if folder is None:
        print(f"{wanted}: no package or folder of that name")
        return 1, note
    print(label(folder))
    if folder in parts:
        print(f"  uses: {', '.join(label(u) for u in parts[folder]['uses']) or 'no other package'}")
        print(f"  used by: {', '.join(label(f) for f, p in parts.items() if folder in p['uses']) or 'no other package'}")
    inside, cut = pm.build(root, folder, TIMEOUT_S)
    for f, p in list(inside.items())[:60]:
        if f.startswith(f"{folder}/" if folder else "") and f != folder:
            print(f"  {f} uses: {', '.join(u or '(root)' for u in p['uses'][:25]) or 'nothing else here'}{' ...' if len(p['uses']) > 25 else ''}")
    return (2 if note or cut else 0), note or cut


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("text", "def", "uses", "map"))
    ap.add_argument("name", nargs="?", default="")
    ap.add_argument("folder", nargs="?", default="")
    for flag, name in (("-F", "fixed"), ("-w", "word"), ("-i", "ignore_case")):
        ap.add_argument(flag, dest=name, action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    here = Path.cwd()
    root = git_root(here)
    if root is None:
        print(f"{here} is not inside a git repository; `rg` searches a plain folder")
        return 2
    if a.what != "map" and not a.name:
        ap.error("a name or pattern is needed")
    folder = ""
    if a.folder:
        folder = next((r for r in (relative(root, here / a.folder), relative(root, root / a.folder)) if r and (root / r).exists()), None)
        if folder is None:
            print(f"{a.folder}: no such folder in {root}")
            return 2
    paths = (f"./{folder}",) if folder else (".",)
    if a.what == "map":
        rc, note = do_map(root, a.name, a.json)
        if a.json:
            return rc
        how = "manifests, and import lines of JavaScript, TypeScript and Go"
    else:
        file = next((r for r in (relative(root, here / a.name), relative(root, root / a.name)) if r and (root / r).is_file()), None)
        gone = ""
        if a.what == "uses" and not file and re.search(r"[\\/][^\\/]*\.\w+$", a.name):  # moved, deleted, or a wrong path
            file, gone = relative(root, root / a.name), " (no such file now)"
        if a.what == "text":
            found = cs.text(root, a.name, word=a.word, fixed=a.fixed, ignore_case=a.ignore_case, paths=paths, timeout=TIMEOUT_S)
            how = "text search"
            show(found.hits)
        elif a.what == "def":
            found = cs.definitions(root, a.name, TIMEOUT_S, paths)
            how = "text search, then parsing of the files that hold the name"
            show(found.hits, lambda h: f"{h.kind}{' in ' + h.parent if h.parent else ''}: ")
            rest = len(set(found.files) - {h.path for h in found.hits})
            if found.hits and rest:
                print(f"{rest:,} more files hold the name; `uses {a.name}` lists them.")
            if len(found.hits) == 1:
                index_part(root, found.hits[0].path)
        elif file:
            found = im.importers(root, file, TIMEOUT_S)
            how = FILE_HOW.get(Path(file).suffix, _JS)
            kinds = Counter(h.kind for h in found.hits)
            print(f"{file}{gone}: " + (", ".join(f"{n:,} files {LEAD[k]}" if k != "document" else f"{n:,} {LEAD[k]}" for k, n in kinds.items())
                                 or ("nothing found that leads to it" if found.complete else "not known")))
            show(found.hits, lambda h: f"{h.kind}: ")
        else:
            found = cs.uses(root, a.name, TIMEOUT_S, paths)
            how = "text search by name: another thing of the same name counts too, a use under a renamed import does not"
            per_package(root, found.hits)
            order = {"definition": 0, "import": 1, "call": 2, "mention": 3, "comment": 4}
            show(sorted(found.hits, key=lambda h: (order.get(h.kind, 5), h.path, h.line)), lambda h: f"{h.kind}: ")
        note, rc = found.note, 0 if found.hits and found.complete else 2 if not found.complete or gone else 1
        if rc == 1 and found.files:  # a language the parser does not know, or a name made at run time
            print(f"{a.name}: no definition recognised; {len(found.files):,} files hold the name: {', '.join(found.files[:5])}")
        elif rc == 1 and not file:
            print(f"{a.name}: not found")
    where = f"all text files {f'in {folder} ' if folder else ''}that no ignore rule of git matches"
    print(f"covered: only part of {where}: {note}" if note else f"covered: {where} ({how})")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
