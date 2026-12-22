"""The owner's structure rules change only when he changes them (docs/DIRECTIVES.md row 12).

The bodies (not the frontmatter) of these skills and their references are locked by hash. After he approved a change:
`python3 tests/test_protected_text.py --accept`, and say in the changelog what he approved.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).resolve().parent / "fixtures" / "protected_text.json"
SKILLS = ("api-contract-standards", "backend-api-standards", "backend-error-handling", "backend-performance-standards",
          "backend-standards-always-follow", "frontend-response-handling", "frontend-server-data-patterns",
          "frontend-standards-always-follow", "frontend-structure-standards", "project-reference-linkage",
          "scaffold-standards", "service-layer-standards")


def current() -> dict:
    out = {}
    for name in SKILLS:
        for p in sorted((ROOT / "skills" / name).rglob("*.md")):
            text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
            body = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S) if p.name == "SKILL.md" else text
            out[p.relative_to(ROOT).as_posix()] = hashlib.sha256(body.strip().encode("utf-8")).hexdigest()[:16]
    return out


def test_the_owners_structure_rules_are_unchanged():
    want, got = json.loads(LOCK.read_text(encoding="utf-8")), current()
    changed = sorted(k for k in want.keys() | got.keys() if want.get(k) != got.get(k))
    assert not changed, f"only the owner changes these: {changed}"


if __name__ == "__main__" and "--accept" in sys.argv:
    LOCK.write_text(json.dumps(current(), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"locked {len(current())} files")
