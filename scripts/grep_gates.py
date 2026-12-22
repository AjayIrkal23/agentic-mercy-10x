#!/usr/bin/env python3
r"""grep_gates.py: finds what breaks this package on another system, and what does not belong in a public repository.

  G1  only hooks/lib/platform.py asks `sys.platform`; everything else asks platform.py
  G2  no home folder of a person in code (/home/<user>/, /Users/<user>/)
  G3  no C:\ in code
  G4  no shell script under hooks/: Windows has no bash for it
  G5  read_text() names its encoding; without one Windows decodes with cp1252 and stops at the first curly quote
  G6  no home folder of a person in a tracked Markdown file, the archive included
  G7  validate_imports.py finds nothing in the agents, skills, hooks and docs

One line per rule; exit 1 when one is broken. CI runs it on every system.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = {"hooks": ("*.py", "*.js"), "scripts": ("*.py",), "installer": ("*.py",), "tests": ("*.py",),
        "mods": ("*.ts", "*.tsx", "*.mts", "*.js", "*.mjs", "*.json"),
        ".": ("install.py", "check.py", "settings.template.json", "installer/manifest.json", "hooks/dispatch.config.json")}
SKIP = {"__pycache__", "node_modules", ".git", "fixtures", ".state", ".telemetry"}
SELF = {"scripts/grep_gates.py", "tests/test_portability_gate.py"}  # they name every pattern
PLATFORM = {"hooks/lib/platform.py"}
HOME = re.compile(r"/home/(?!\.\.\.)[A-Za-z0-9._-]+/|/Users/[A-Za-z0-9._-]+/")
LINE_RULES = (  # what it says, the pattern, the kinds of file, files that may
    ("G1 sys.platform only in hooks/lib/platform.py", re.compile(r"sys\.platform"), {".py"}, PLATFORM),
    ("G2 no home folder of a person", HOME, None, PLATFORM),
    ("G3 no C:\\ in code", re.compile(r"C:\\"), None, PLATFORM),
    ('G5 read_text() with encoding="utf-8"', re.compile(r"\.read_text\(\s*\)"), {".py"}, set()),
)


def _git_ignored(paths: list[Path]) -> set[Path]:
    """What git ignores, such as the type files Claude Code lays into a mod; without git nothing is ignored.
    ``-z``: plain output quotes every Windows and non-ASCII path, and then nothing matches."""
    names = "\0".join(p.relative_to(ROOT).as_posix() for p in paths)
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-z", "--stdin"], input=names, capture_output=True,
                             encoding="utf-8", timeout=15).stdout if names else ""
    except (OSError, subprocess.SubprocessError):
        return set()
    return {(ROOT / name).resolve() for name in out.split("\0") if name}


def _files(kinds: dict[str, tuple[str, ...]]) -> list[Path]:
    found = [p for folder, globs in kinds.items() for glob in globs for p in (ROOT / folder).glob(glob if folder == "." else f"**/{glob}")
             if not SKIP & set(p.relative_to(ROOT).parts)]
    ignored = _git_ignored(found)
    return sorted({p for p in found if p.resolve() not in ignored})


def line_rules() -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {title: [] for title, *_rest in LINE_RULES}
    for p in _files(CODE):
        name = p.relative_to(ROOT).as_posix()
        if name in SELF:
            continue
        rules = [(title, rx) for title, rx, kinds, may in LINE_RULES if (kinds is None or p.suffix in kinds) and name not in may]
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for title, rx in rules:
                if rx.search(line):
                    hits[title].append(f"{name}:{i}: {line.strip()[:160]}")
    return hits


def doc_home_literals(root: Path = ROOT) -> list[str]:
    try:
        names = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "*.md"], capture_output=True, encoding="utf-8",
                               timeout=15).stdout.split("\0")
    except (OSError, subprocess.SubprocessError):
        return []
    return [f"{name}:{i}" for name in names if name and (root / name).is_file()
            for i, line in enumerate((root / name).read_text(encoding="utf-8", errors="replace").splitlines(), 1) if HOME.search(line)]


def unclean_imports() -> list[str]:
    spec = importlib.util.spec_from_file_location("validate_imports", ROOT / "scripts" / "validate_imports.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    found = module.scan([ROOT / name for name in ("agents", "skills", "hooks", "docs")])
    return [f"{f['cls']} {f['file']}:{f['line']} {f['rule']}" for f in found]


def run_gates() -> tuple[list[str], list[str]]:
    """(broken rules with their places, kept rules)"""
    hits = {**line_rules(), "G4 no shell script under hooks/": [p.relative_to(ROOT).as_posix() for p in _files({"hooks": ("*.sh",)})],
            "G6 no home folder of a person in tracked Markdown": doc_home_literals(ROOT),
            "G7 clean agents, skills, hooks and docs (validate_imports.py)": unclean_imports()}
    broken = [title + "\n    " + "\n    ".join(places[:50]) for title, places in sorted(hits.items()) if places]
    return broken, [title for title, places in sorted(hits.items()) if not places]


def main() -> int:
    broken, kept = run_gates()
    print("\n".join([f"  OK  {title}" for title in kept] + [f"  XX  {title}" for title in broken]))
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
