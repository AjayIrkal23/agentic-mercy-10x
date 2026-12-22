#!/usr/bin/env python3
"""
validate_skills.py: checks the skill catalogue. Exit 1 on an error, 2 without PyYAML.

  name        the frontmatter can be read and `name` is the name of the folder
  text        `description` is one line of 80 to 330 characters; it is all the model sees before it picks a skill
  keys        only keys Claude Code knows; `disable-model-invocation: true` is an error, because the owner never
              types a command, so such a skill could never run
  paths       plain glob strings
  size        SKILL.md has at most 20,000 bytes: after a compaction only about 5,000 tokens of a skill come back
  links       files a skill of our own names exist, and it names no skill that was retired
  preload     a skill that an agent lists under `skills:` exists and has no `paths:` (Claude Code skips it otherwise)
  sources     vendored folders are unchanged, at their pin, and carry their licence text or a note why not
  listing     what every session pays: names and descriptions of the skills that are neither bound to paths nor
              set to name-only in the settings

--listing prints the cost of each skill.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import skills_lib as sl

# https://code.claude.com/docs/en/skills, "Frontmatter reference"
NATIVE_KEYS = {
    "name", "description", "when_to_use", "argument-hint", "arguments", "disable-model-invocation", "user-invocable",
    "allowed-tools", "disallowed-tools", "model", "effort", "context", "agent", "background", "hooks", "paths", "shell",
    "metadata", "license", "compatibility",
}
DESC_MIN, DESC_MAX = 80, 330
SIZE_MAX = 20_000
LISTING_MAX = 26_000
_REF = re.compile(r"(?<![\w./-])(?:~/\.claude/skills/)?((?:[\w-]+/)?(?:references|scripts|templates)/[\w./-]+\.\w+)")


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def retired(root: Path) -> set[str]:
    """Folder names in the archive that are no skill any more."""
    old = {p.name for a in (root / "docs" / "archive").glob("*/skills") for p in a.iterdir() if p.is_dir()}
    return {n for n in old - set(sl.skill_names()) if "-" in n}  # `design` or `slides` is also an ordinary word


def check_skill(d: Path, ours: bool, gone: set[str]) -> list[str]:
    fm, body, ok = sl.read_frontmatter(d / "SKILL.md")
    if not ok:
        return ["name: the frontmatter cannot be read"]
    bad = []
    if fm.get("name") != d.name:
        bad.append(f"name: '{fm.get('name')}' is not the name of the folder")
    typed = d.name.startswith("invoke-")  # shortcuts for people who type a command; `invoke` is the skill the model uses
    desc = str(fm.get("description") or "")
    if not typed and not DESC_MIN <= len(desc) + len(str(fm.get("when_to_use") or "")) <= DESC_MAX or "\n" in desc.strip():
        bad.append(f"text: the description has {len(desc)} characters or more than one line")
    if stray := sorted(set(fm) - NATIVE_KEYS):
        bad.append(f"keys: Claude Code does not know {stray}")
    if fm.get("disable-model-invocation") and not typed:
        bad.append("keys: disable-model-invocation means that nobody can start it")
    paths = fm.get("paths") or []
    if not isinstance(paths, list) or any(not isinstance(p, str) or not p.strip() or "~" in p for p in paths):
        bad.append(f"paths: {paths}")
    size = (d / "SKILL.md").stat().st_size
    if size > SIZE_MAX:
        bad.append(f"size: {size} bytes")
    if ours:
        for ref in sorted(set(_REF.findall(body))):
            if not any((base / ref).exists() for base in (d, sl.SKILLS_DIR, sl.CLAUDE_DIR)):
                bad.append(f"links: {ref} does not exist")
        for word in sorted(set(re.findall(r"`([a-z0-9-]+)`", body)) & gone):
            bad.append(f"links: `{word}` was retired")
    return bad


def check_preloads(root: Path) -> list[str]:
    bad = []
    for f in sorted((root / "agents").glob("*.md")):
        fm, _, ok = sl.read_frontmatter(f)
        for name in (fm.get("skills") or []) if ok else []:
            if ":" in name:  # a plugin's skill
                continue
            skill = sl.SKILLS_DIR / name / "SKILL.md"
            if not skill.is_file():
                bad.append(f"preload: {f.name} lists `{name}`, which does not exist")
            elif sl.read_frontmatter(skill)[0].get("paths"):
                bad.append(f"preload: {f.name} lists `{name}`, which has paths")
    return bad


def check_sources() -> list[str]:
    src, prov = sl.vendored_sources(), _json(sl.HOOKS_DIR / "skills-provenance.json")
    bad = [f"sources: {n} was edited by hand; the change belongs in hooks/skills-sources.json" for n in sl.edited(prov)]
    for name, e in src.items():
        d = sl.SKILLS_DIR / name
        if name not in prov or _json(d / ".vendored.json").get("ref") != e["ref"]:
            bad.append(f"sources: {name} is not on disk at its pin; run vendor_skill.py {name}")
        elif not e.get("license"):
            bad.append(f"sources: {name} names no licence")
        elif not any(d.glob("LICENSE*")) and "licence file" not in e.get("notes", "").lower():
            bad.append(f"sources: {name} has no licence text and no note about it")
    return bad


def listing(root: Path) -> dict[str, int]:
    """{skill: characters in the list every session starts with}. Skills bound to paths appear only beside such a file."""
    over = _json(root / "settings.template.json").get("skillOverrides") or {}
    out = {}
    for d in sl.skill_dirs():
        fm, _, _ = sl.read_frontmatter(d / "SKILL.md")
        state = over.get(d.name, "on")
        if fm.get("paths") or fm.get("disable-model-invocation") or state in ("off", "user-invocable-only"):
            continue
        text = 0 if state == "name-only" else len(str(fm.get("description") or "")) + len(str(fm.get("when_to_use") or "")) + 2
        out[d.name] = len(d.name) + 3 + text
    return out


def main() -> int:
    if sl.yaml is None:
        print("PyYAML missing (pip install pyyaml==6.0.3)")
        return 2
    root, ours, gone = sl.CLAUDE_DIR, set(sl.skill_names()) - set(sl.vendored_sources()), retired(sl.CLAUDE_DIR)
    bad = [f"{d.name}: {b}" for d in sl.skill_dirs() for b in check_skill(d, d.name in ours, gone)]
    bad += check_preloads(root) + check_sources()
    cost = listing(root)
    if "--listing" in sys.argv:
        for name, n in sorted(cost.items(), key=lambda x: -x[1]):
            print(f"{n:5} {name}")
    if sum(cost.values()) > LISTING_MAX:
        bad.append(f"listing: {sum(cost.values())} characters, at most {LISTING_MAX}")
    for b in bad:
        print(b)
    print(f"validate_skills: {len(sl.skill_names())} skills, listing {len(cost)} entries and {sum(cost.values())} characters, {len(bad)} errors")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
