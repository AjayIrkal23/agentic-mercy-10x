#!/usr/bin/env python3
"""after-write.py: PostToolUse facts about a file that was just written. Each is said once.

- An import of a package that the project does not list yet: context7 has its current documentation. Models know the common
  packages of a project; what was just added is where an outdated API slips in.
- The first migration or SQL file of a session: where the checklist is.
- A placeholder or stock image address in a page: the owner wants generated assets.

It also notes, without a word, that this session keeps a task list (`lib/task_items.py`).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte")
PAGES = (".tsx", ".jsx", ".vue", ".svelte", ".html", ".astro", ".mdx", ".css", ".scss")
MANIFESTS = {"js": ("package.json",), "py": ("pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.cfg"), "go": ("go.mod",)}
JS_IMPORT = re.compile(r"""(?:\bfrom\s+|\bimport\s+|\brequire\(\s*|\bimport\(\s*)['"]([@a-z][^'"\s]*)['"]""")
PY_IMPORT = re.compile(r"^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import\b|import\s+([A-Za-z_]\w*))", re.M)
PATHS = ("tsconfig*.json", "jsconfig*.json", "*.config.*")  # hold the short names for paths, such as `@shared/*`
GO_IMPORT = re.compile(r'^\s*(?:import\s+)?(?:[\w.]+\s+)?"((?:[a-z0-9-]+\.)+[a-z]{2,}/[\w./-]+)"\s*(?://.*)?$', re.M)
NODE = frozenset("assert buffer child_process crypto dns events fs http https net os path process querystring readline stream timers tls url "
                 "util worker_threads zlib vscode bun".split())
STOCK = re.compile(r"https?://(?:[\w.-]*\.)?(?:placeholder\.com|placehold\.co|picsum\.photos|loremflickr\.com|dummyimage\.com|unsplash\.com"
                   r"|pexels\.com|pixabay\.com)\b", re.I)


def _texts(args: dict) -> tuple[str, str]:
    """(text written, text it replaced)."""
    edits = [args, *(e for e in args.get("edits") or [] if isinstance(e, dict))]
    return ("\n".join(str(e.get(k) or "") for e in edits for k in ("content", "new_string", "new_source")),
            "\n".join(str(e.get("old_string") or "") for e in edits))


def imported(text: str, language: str) -> set[str]:
    if language == "js":
        names = {"/".join(m.split("/")[: 2 if m.startswith("@") else 1]) for m in JS_IMPORT.findall(text)}
        return {n for n in names if n not in NODE and ":" not in n and not n.startswith("@/") and n != "@"}
    if language == "py":
        known = set(sys.stdlib_module_names) | {"__future__"}
        return {a or b for a, b in PY_IMPORT.findall(text)} - known
    return {"/".join(m.split("/")[:3]) for m in GO_IMPORT.findall(text)}


def unlisted(names: set[str], path: Path, language: str) -> list[str]:
    """Those that no manifest above the file names and that are no part of the project itself: a folder, a module, a short name for a path, another package of it."""
    listed, found, root = "", False, None
    for folder in path.parents if names else ():
        for manifest in (folder / m for m in MANIFESTS[language]):
            if manifest.is_file():
                found, listed = True, listed + manifest.read_text(encoding="utf-8", errors="replace").lower()
        names = {n for n in names if not (folder / n).is_dir() and not (folder / f"{n}.py").is_file()
                 and not (folder / "src" / n).is_dir()}
        if names and language == "js":
            short = "".join(f.read_text(encoding="utf-8", errors="replace") for shape in PATHS for f in folder.glob(shape) if f.is_file())
            names = {n for n in names if not re.search(rf"[\"']{re.escape(n.split('/')[0])}[/\"']", short)}
        if (folder / ".git").exists():
            root = folder
            break
    if not found:
        return []
    heads = {n: ["/".join(n.split("/")[:i]) for i in range(2, n.count("/") + 1)] for n in names} if language == "go" else {}  # a part of a listed module
    new = [n for n in names if not any(x in listed for x in (n.lower(), n.lower().replace("_", "-"), *map(str.lower, heads.get(n, ()))))]
    return sorted(n for n in new if root is None or not _elsewhere(root, n, language))


def _elsewhere(root: Path, name: str, language: str) -> bool:
    """Another package of this repository, or a module in a folder that is no parent of the file."""
    from lib import safe_git
    if language == "js":
        return safe_git.run(root, "grep", "--untracked", "-qF", f'"{name}"', "--", "package.json", "*/package.json", timeout=2).returncode == 0
    return language == "py" and bool((safe_git.run(root, "ls-files", "-co", "--exclude-standard", "--", f"{name}.py", f"*/{name}.py", f"*/{name}/__init__.py", timeout=2).stdout or "").strip())


def facts(path: Path, args: dict, first) -> list[str]:
    new, old = _texts(args)
    name, out = path.name.lower(), []
    language = "js" if name.endswith(JS) else "py" if name.endswith(".py") else "go" if name.endswith(".go") else ""
    if language:
        added = [n for n in unlisted(imported(new, language) - imported(old, language), path, language) if first(f"library {n}")]
        if added:
            out.append(f"{', '.join(added[:3])}: imported here and not in the project's dependency list yet. context7 has the current "
                       "documentation, which may differ from what the model learned.")
    if (name.endswith(".sql") or "migrations" in path.parts) and first("sql"):
        out.append("The skill `postgres-patterns` holds the checklist for migrations: reversible steps, indexes on big tables without a "
                   "lock, no rewrite of a big table, row-level security on new tables, backfill in batches.")
    if name.endswith(PAGES) and STOCK.search(new) and not STOCK.search(old) and first("stock image"):
        out.append("This page now points to a placeholder or stock image. The owner wants generated assets (Higgsfield or OpenArt).")
    return out


def main() -> int:
    payload = json.load(sys.stdin)
    args = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    target = str(args.get("file_path") or args.get("notebook_path") or "")
    if not target:
        return 0
    from lib import gate_state
    session, path = str(payload.get("session_id") or ""), Path(payload.get("cwd") or ".", Path(target).expanduser())
    if path.name == "items.json":
        from lib import task_items
        task_items.remember(session, path)
    said = facts(path, args, lambda key: gate_state.first_time(session, "after-write", key))
    if said:
        print(json.dumps({"additionalContext": "\n".join(said)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
