"""CLAUDE.md and rules/: which rule reaches which file, and whether the names in them exist.

A rule that misses a kind of file fails without a sound: the model writes the file and never sees the rule. The old
patterns matched not one API module, store or hook of a client, because those end in `.ts`.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RULES = sorted((ROOT / "rules").glob("*.md"))
NOT_OURS = {"general-purpose", "apple-touch-icon", "no-cache", "react-native", "theme-color", "vite-plugin-pwa"}


def _braces(pattern: str) -> "list[str]":
    m = re.search(r"\{([^{}]*)\}", pattern)
    if not m:
        return [pattern]
    return [p for part in m.group(1).split(",") for p in _braces(pattern[:m.start()] + part + pattern[m.end():])]


def _regex(pattern: str) -> str:
    """`**/` is any number of folders, `**` anything, `*` anything inside one folder."""
    parts = re.split(r"(\*\*/|\*\*|\*)", pattern)
    return "".join({"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}.get(p, re.escape(p)) for p in parts)


def rules_for(path: str) -> "set[str]":
    out = set()
    for rule in RULES:
        front = rule.read_text(encoding="utf-8").split("\n---", 1)[0]
        patterns = [p for line in re.findall(r'^\s+-\s+"([^"]+)"', front, re.M) for p in _braces(line)]
        if any(re.fullmatch(_regex(p), path) for p in patterns):
            out.add(rule.stem)
    return out


@pytest.mark.parametrize("path, want", [
    ("src/api/orders/list.ts", {"frontend"}),
    ("client/src/store/orders/slice.ts", {"frontend"}),
    ("src/components/orders/board/hooks/useBoard.ts", {"frontend"}),
    ("apps/web/src/pages/orders/index.tsx", {"frontend"}),
    ("server/src/services/orders/list.service.ts", {"backend"}),
    ("apps/api/src/services/orders/create.service.ts", {"backend"}),
    ("apps/api/src/models/orders.model.ts", {"backend"}),
    ("internal/services/orders/list.service.go", {"backend"}),
    ("supabase/functions/send-mail/index.ts", {"backend"}),
    ("home/.claude/hooks/lib/example.py", {"claude-infra"}),
    ("docs/notes.md", set()),
])
def test_a_file_gets_the_rule_of_its_side(path, want):
    assert rules_for(path) == want


def test_skills_agents_and_workflows_named_in_the_rules_exist():
    ours = {p.name for p in (ROOT / "skills").iterdir()} | {p.stem for p in (ROOT / "agents").glob("*.md")}
    named = {(p.name, word) for p in [ROOT / "CLAUDE.md", *RULES]
             for word in re.findall(r"`([a-z][a-z0-9]+(?:-[a-z0-9]+)+)`", p.read_text(encoding="utf-8"))}
    assert named and not {n for n in named if n[1] not in ours | NOT_OURS}
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    flows = {w for sentence in re.findall(r"saved\s+workflow\s[^.:]*", text) for w in re.findall(r"`([a-z]+)`", sentence)}
    assert flows and flows <= {p.stem for p in (ROOT / "workflows").glob("*.js")}
