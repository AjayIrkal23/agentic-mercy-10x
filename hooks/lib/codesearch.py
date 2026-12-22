"""codesearch.py: find text, definitions, uses and importers in a repository of any size, without an index.

ripgrep finds the files, `ast-grep outline` tells a definition from a mention. Nothing is stored, so nothing is stale.
Every function returns an `Answer`. `complete=False` means "unknown" (no tool, no time, too many hits) and `note` says why:
a caller must never read an empty incomplete answer as "nobody uses this". Used by `scripts/codefind.py` and the hooks.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import platform as plat

_OWN_CONFIG = Path(__file__).with_name("ast-grep.yml")
TIMEOUT_S = 20.0
LIMIT = 5000  # lines read from one search; more is reported, never cut in silence
LATE = "ran out of time"
JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte", ".astro", ".mdx")
PROSE = (".md", ".mdx", ".markdown", ".rst", ".adoc", ".txt")
_DEF = r"\b(function|const|let|var|class|interface|type|enum|def|func|fn|fun|struct|trait|record|namespace)\s+(?:\([^)]*\)\s*)?"
# Members of an object, CommonJS, and a function value in Go: an outline leaves them out.
_MEMBER = (r"^\s*(?:async\s+|get\s+|set\s+)*{0}\s*\([^;]*\)\s*(?::[^;=]+)?\{{\s*$", r"^\s*{0}\s*[:=]\s*(?:async\s*)?(?:function\b|\([^;]*=>|\w+\s*=>)",
           r"\.{0}\s*=\s*(?:async\s*)?(?:function\b|\(|\w+\s*=>|class\b)", r"\b{0}\s*:=\s*func\b")


@dataclass(frozen=True)
class Hit:
    path: str  # relative to the root, with forward slashes
    line: int
    text: str
    kind: str = ""
    parent: str = ""


@dataclass
class Answer:
    hits: list = field(default_factory=list)
    complete: bool = True
    note: str = ""
    files: list = field(default_factory=list)  # of `definitions`: every file that holds the name


@lru_cache(maxsize=1)
def rg() -> str:
    return shutil.which("rg") or ""


@lru_cache(maxsize=1)
def ast_grep() -> str:
    """An ast-grep that knows `outline` (0.44 and later), else ""."""
    exe = shutil.which("ast-grep") or ""
    probe = [exe, "outline", "--config", str(_OWN_CONFIG), "--help"]  # it reads the settings of its folder even for this
    return exe if exe and plat.run(probe, cwd=_OWN_CONFIG.parent, timeout=10, stdin_devnull=True).returncode == 0 else ""


def _stream(cmd: list, cwd, timeout: float, limit: int = LIMIT) -> tuple:
    """(lines, note): stdout until the end, `limit` lines or `timeout` seconds; note "" only when it ran to the end."""
    late = threading.Event()
    lines: list = []
    with tempfile.TemporaryFile() as err:  # a pipe that nobody reads would stop a program with many warnings
        try:
            proc = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                                    encoding="utf-8", errors="replace", **plat.no_window_kwargs())
        except OSError as exc:
            return [], f"cannot start {Path(cmd[0]).name}: {exc}"
        timer = threading.Timer(max(timeout, 0), lambda: (late.set(), proc.kill()))
        timer.start()
        try:
            for ln in proc.stdout:
                if len(lines) >= limit:
                    proc.kill()
                    return lines, f"more than {limit} lines, the rest was not read"
                lines.append(ln.rstrip("\r\n"))
            rc = proc.wait()
        finally:
            timer.cancel()
            proc.stdout.close()
            proc.wait()
        err.seek(0)
        said = err.read(2000).decode("utf-8", "replace").strip().splitlines()
    if late.is_set():
        return lines, LATE
    return lines, "" if rc in (0, 1) else (said or [f"exit code {rc}"])[0][:300]


def _rg(root, pattern: str, args=(), paths=(".",), timeout: float = TIMEOUT_S, limit: int = LIMIT) -> tuple:
    if not rg():
        return [], "ripgrep (rg) is not installed"
    return _stream([rg(), "--no-config", "--no-messages", "--no-ignore-dot", "--color=never", "--hidden", "--glob=!.git",
                    "--glob=!.claude/worktrees", *args, "-e", pattern, "--", *paths], root, timeout, limit)


def _rel(path: str) -> str:
    return path.replace("\\", "/").removeprefix("./")


def text(root, pattern: str, *, word=False, fixed=False, ignore_case=False, paths=(".",), globs=(),
         timeout: float = TIMEOUT_S, limit: int = LIMIT, columns: int = 400) -> Answer:
    """Every line that matches, sorted by file and line; the text of a line ends after `columns`."""
    args = ["--line-number", "--no-heading", "--with-filename", "--null", f"--max-columns={columns}", "--max-columns-preview"]
    args += [f for on, f in ((word, "--word-regexp"), (fixed, "--fixed-strings"), (ignore_case, "--ignore-case"),
                             (globs, "--text")) if on]  # among source files: one with a NUL byte in a string is no picture
    lines, note = _rg(root, pattern, args + [f"--glob={g}" for g in globs], paths, timeout, limit)
    hits = []
    for ln in lines:
        path, _, rest = ln.partition("\0")
        no, _, body = rest.partition(":")
        if no.isdigit():
            hits.append(Hit(_rel(path), int(no), body))
    return Answer(sorted(hits, key=lambda h: (h.path, h.line)), not note, note)


def files_with(root, name: str, timeout: float = TIMEOUT_S, paths=(".",)) -> tuple:
    """(files that hold the whole word, note)."""
    lines, note = _rg(root, name, ["--files-with-matches", "--word-regexp", "--fixed-strings"], paths, timeout, 2_000_000)
    return sorted(_rel(ln) for ln in lines), note


def outline(root, files: list, timeout: float = TIMEOUT_S, items: str = "structure") -> tuple:
    """(one dict per file as `ast-grep outline` prints it, note). About 3,000 files a second."""
    if not ast_grep():
        return [], "ast-grep with `outline` is not installed"
    out: list = []
    end = time.monotonic() + timeout
    for i in range(0, len(files), 200):  # a Windows command line holds 32,767 characters
        lines, note = _stream([ast_grep(), "outline", "--config", str(_OWN_CONFIG), "--items", items, "--view", "expanded", "--json=stream",
                               *(f"./{f}" for f in files[i:i + 200])], root, end - time.monotonic(), 10**6)
        for ln in lines:
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            out.append({**row, "path": _rel(row.get("path", ""))})
        if note:
            return out, f"{note}, {len(files) - i:,} of {len(files):,} files that hold the name were not parsed" if note == LATE else note
    return out, ""


def definitions(root, name: str, timeout: float = TIMEOUT_S, paths=(".",)) -> Answer:
    """Where `name` is defined: first the top-level names and class members, then, as `local ...`, lines that define it inside a
    function or an object. `files` holds every file with the name: the ones without a hit use it, or define it in another way."""
    end = time.monotonic() + timeout
    seen = text(root, name, word=True, fixed=True, paths=paths, timeout=timeout, limit=200_000)
    files, note = sorted({h.path for h in seen.hits}), seen.note
    if note and note != LATE:  # a word that stands nearly everywhere: all files, and the lines as far as they were read
        files, note = files_with(root, name, end - time.monotonic(), paths)
        note = note or seen.note
    rows, parse_note = outline(root, files, end - time.monotonic()) if files else ([], "")
    word = re.compile(_DEF + re.escape(name) + r"\b")
    member = re.compile("|".join(form.format(re.escape(name)) for form in _MEMBER))
    lines: dict = {}  # {path: {line: (the word before the name, or "member", the text)}}
    for h in seen.hits:
        found = word.search(h.text) or (member.search(h.text) if h.path.endswith(JS + (".go",)) else None)
        if found and not h.path.endswith(PROSE) and _kind(name, h.text, h.path) != "comment":
            lines.setdefault(h.path, {})[h.line] = (found.group(1) if found.re is word else "member", h.text.strip())
    hits = []
    for row in rows:
        here = lines.get(row["path"], {})
        for item in row.get("items", ()):
            for part, parent in [(item, ""), *((m, item.get("name", "")) for m in item.get("members", ()))]:
                if part.get("name") == name and not part.get("isImport"):
                    begin, last = part["range"]["start"]["line"] + 1, part["range"]["end"]["line"] + 1
                    line = min((n for n in here if begin <= n <= last), default=begin)  # below its decorators
                    here.pop(line, None)
                    hits.append(Hit(row["path"], line, part.get("signature") or name, part.get("symbolType", ""), parent))
    parsed = {row["path"] for row in rows}  # in the others it is not known whether a line stands inside a function
    hits += [Hit(path, line, body, f"local {word}" if path in parsed else word) for path, found in lines.items() for line, (word, body) in found.items()]
    note = note or parse_note or seen.note
    return Answer(sorted(hits, key=lambda h: (h.kind.startswith("local "), h.path, h.line)), not note, note, files)


def _kind(name: str, line: str, path: str) -> str:
    n, s = re.escape(name), line.strip()
    if s.startswith(("//", "/*", "*", "<!--")) or (s.startswith("#") and not path.endswith((".c", ".h", ".cpp", ".cs"))):
        return "comment"
    if re.match(r"(import|from|using|use|#include|export\s+(type\s+)?[{*])\b|export\s*[{*]", s) or re.search(r"\brequire\(", s):
        return "import"
    if re.search(_DEF + n + r"\b", s):
        return "definition"
    if re.search(rf"\b{n}\s*(<[^()]*>)?\(|<{n}\b|\bnew\s+{n}\b", s):
        return "call"
    return "import?" if re.fullmatch(rf"(type\s+)?{n}(\s+as\s+\w+)?,?", s) else "mention"


def uses(root, name: str, timeout: float = TIMEOUT_S, paths=(".",)) -> Answer:
    """Every line that names `name`, sorted into definition, import, call, comment and mention."""
    found = text(root, name, word=True, fixed=True, paths=paths, timeout=timeout, limit=200_000)
    blocks: dict = {}
    hits = []
    for h in found.hits:
        kind = _kind(name, h.text, h.path)
        if kind == "import?":  # a line of its own: inside `import {` ... `} from`, or an object
            if h.path not in blocks:
                try:
                    body = (Path(root) / h.path).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    body = ""
                blocks[h.path] = bool(re.search(rf"\b(?:import|export)\s[^;'\"]*\b{re.escape(name)}\b[^;'\"]*\bfrom\b", body))
            kind = "import" if blocks[h.path] else "mention"
        hits.append(Hit(h.path, h.line, h.text, kind))
    return Answer(hits, found.complete, found.note)


__all__ = ["Answer", "Hit", "JS", "rg", "ast_grep", "text", "files_with", "outline", "definitions", "uses"]
