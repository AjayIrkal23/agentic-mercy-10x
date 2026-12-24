"""jcodemunch_config.py: the keys of ~/.code-index/config.jsonc the package depends on.

With its own defaults jcodemunch offers six menu tools and caps an index at a size below the owner's repositories. The keys
come from manifest.json ``jcodemunch_config.keys``, and ``SEARCH_QUERY`` below: numbers are minimums (a larger cap on the machine stays), lists are
minimum members, a map of texts (also of maps of texts) gets the entries it lacks, everything else must match. Writes go only through
``jcodemunch-mcp config set``, its own validating editor that keeps comments; this module only reads the file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from pathlib import Path

import deps  # noqa: E402  (puts hooks/ on sys.path)
import places  # noqa: E402
from lib import platform as plat  # noqa: E402

NAME = "jcodemunch-config"
_STRING = r'"(?:\\.|[^"\\])*"'
_COMMENTS = re.compile(_STRING + r"|//[^\n]*|/\*.*?\*/", re.S)
_TRAILING_COMMAS = re.compile(_STRING + r"|,(?=\s*[}\]])")
# `compact_schemas` publishes search_symbols without `semantic`, `semantic_only` and `semantic_weight`, so no agent searched by meaning. The full schemas cost
# about 2,000 tokens more in every session and agent; the server takes the three although they are not listed, so this sentence about them is enough (about 60).
SEARCH_QUERY = ("Search query (matches symbol names, signatures, summaries, docstrings). If the code may use other words than yours, add semantic_only=true to "
                "search by meaning, or semantic=true (semantic_weight 0-1) to mix both; the first such search of a repository computes its vectors.")


def config_path() -> Path:
    return Path(os.environ.get("CODE_INDEX_PATH") or Path.home() / ".code-index") / "config.jsonc"


def load_jsonc(text: str) -> dict:
    """Parse JSONC: drop // and /* */ comments and trailing commas, never inside strings."""
    def keep(m):
        return m.group(0) if m.group(0).startswith('"') else ""
    return json.loads(_TRAILING_COMMAS.sub(keep, _COMMENTS.sub(keep, text)))


def required() -> dict:
    keys = (deps.load_manifest().get("jcodemunch_config") or {}).get("keys") or {}
    home = str(Path.home())
    return {"descriptions": {"search_symbols": {"query": SEARCH_QUERY}},
            **{k: [home if x == "{HOME}" else x for x in v] if isinstance(v, list) else v for k, v in keys.items()}}


def _texts(value) -> bool:
    return isinstance(value, str) or isinstance(value, dict) and all(map(_texts, value.values()))


def _filled(want: dict, have: dict) -> dict:
    """``have`` with the texts of ``want`` that it lacks, also inside a map of its own."""
    return {**want, **have, **{k: _filled(v, have[k]) for k, v in want.items() if isinstance(v, dict) and isinstance(have.get(k), dict)}}


def changes(current: dict, want: dict) -> dict:
    """Keys to write: numbers below the minimum, lists and maps of texts that lack something (theirs stays), other values that differ."""
    out = {}
    for key, val in want.items():
        have = current.get(key)
        if isinstance(val, list):
            have = have if isinstance(have, list) else []
            if missing := [x for x in val if x not in have]:
                out[key] = have + missing
        elif isinstance(val, dict) and _texts(val):
            have = have if isinstance(have, dict) else {}
            if (filled := _filled(val, have)) != have:
                out[key] = filled
        elif isinstance(val, int) and not isinstance(val, bool) and isinstance(have, int):
            if have < val:
                out[key] = val
        elif have != val:
            out[key] = val
    return out


def _current(p: Path) -> dict:
    return load_jsonc(p.read_text(encoding="utf-8-sig"))


def home_indexes() -> list[str]:
    """Repo ids of jcodemunch indexes rooted at $HOME, ~/.claude or ~/.codex. Such an
    index captures every folder below it that has no index of its own (identity mode
    "respects existing index"), so per-repo indexes are never created and the
    index-lifecycle probe reports MISSING forever. index-lifecycle never builds these
    (NEVER_INDEX); an old session or a manual index_folder did."""
    home = Path.home().resolve()
    banned = {home, home / ".claude", home / ".codex"}
    out = []
    for db in sorted(config_path().parent.glob("*.db")):
        try:
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            conn.close()
        except sqlite3.Error:
            continue
        root = meta.get("source_root")
        if root and meta.get("repo") and Path(root).resolve() in banned:
            out.append(meta["repo"])
    return out


def gaps(path: Path | None = None) -> list[str] | None:
    """None if the config is absent, else the sorted keys not at the required value
    plus one `home-index:<repo>` entry per index rooted at a NEVER_INDEX dir."""
    p = path or config_path()
    if not p.is_file():
        return None
    homes = [f"home-index:{r}" for r in home_indexes()]
    try:
        return sorted(changes(_current(p), required())) + homes
    except (OSError, ValueError):
        return ["<unparseable config.jsonc>"] + homes


def configure(*, dry_run: bool = False) -> tuple[str, str]:
    exe = places.which("jcodemunch-mcp")
    if not exe:
        return NAME, "SKIP(jcodemunch-mcp not installed)"
    p, said = config_path(), ""
    if not p.is_file():
        if dry_run:
            return NAME, f"WOULD-INIT {p}"
        cp = plat.run([exe, "config", "--init"], timeout=60, stdin_devnull=True)
        said = f"; jcodemunch-mcp config --init ended with {cp.returncode}: {(cp.stderr or '').strip()[-120:]}" if cp.returncode else ""
    try:
        todo = changes(_current(p), required())
    except (OSError, ValueError) as exc:
        return NAME, f"FAIL(read {p}: {type(exc).__name__}{said})"
    homes = home_indexes()
    if not todo and not homes:
        return NAME, "PRESENT (compliant)"
    if dry_run:
        return NAME, f"WOULD-SET {sorted(todo)} WOULD-DELETE {homes}"
    bad = []
    if todo:
        shutil.copy2(p, p.with_name(p.name + ".bak-installer"))  # recoverable copy first
        bad = [k for k, v in todo.items()
               if plat.run([exe, "config", "set", k, json.dumps(v)], timeout=60,
                           stdin_devnull=True).returncode != 0]
    # a regenerable cache, and indexing these dirs is forbidden (NEVER_INDEX)
    bad += [f"delete {r}" for r in homes
            if plat.run([exe, "delete-index", r], timeout=60, stdin_devnull=True).returncode != 0]
    done = sorted(todo) + [f"deleted {r}" for r in homes]
    return NAME, f"FAIL({bad})" if bad else f"OK({done})"
