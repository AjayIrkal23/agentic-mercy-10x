"""The skill catalogue: the real one is clean, and scripts/validate_skills.py notices each kind of fault."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("yaml")

import skills_lib as sl  # noqa: E402
import validate_skills as vs  # noqa: E402

SKILLS = ROOT / "skills"
OURS = sorted(set(sl.skill_names()) - set(sl.vendored_sources()))
GOOD = "Checks one thing in the project and reports it. Use when the user asks for that check or a release is near."


def test_the_catalogue_is_clean():
    cp = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_skills.py")], capture_output=True, text=True, timeout=180)
    assert cp.returncode == 0, cp.stdout


def _skill(tmp_path: Path, front: str = "", body: str = "Text.\n", name: str = "one", desc: str = GOOD) -> Path:
    d = tmp_path / "skills" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f'---\nname: {name}\ndescription: "{desc}"\n{front}---\n{body}', encoding="utf-8")
    return d


def test_a_plain_skill_passes(tmp_path):
    assert vs.check_skill(_skill(tmp_path), True, set()) == []


@pytest.mark.parametrize("front, body, desc, says", [
    ("version: 1.0.0\n", "x", GOOD, "keys"),
    ("disable-model-invocation: true\n", "x", GOOD, "keys"),
    ('paths: ["~/x/**"]\n', "x", GOOD, "paths"),
    ("", "x", "Too short.", "text"),
    ("", "x", "x" * (vs.DESC_MAX + 1), "text"),
    ("", "y" * vs.SIZE_MAX, GOOD, "size"),
    ("", "Read `references/none.md`.", GOOD, "links"),
    ("", "Then load `old-skill`.", GOOD, "links"),
])
def test_each_fault_is_named(tmp_path, front, body, desc, says):
    bad = vs.check_skill(_skill(tmp_path, front, body, desc=desc), True, {"old-skill"})
    assert len(bad) == 1 and bad[0].startswith(says + ":"), bad


def test_an_unquoted_colon_in_the_description_is_an_error_and_not_guessed_around(tmp_path):
    d = _skill(tmp_path)
    (d / "SKILL.md").write_text("---\nname: one\ndescription: Checks two things: this and that.\n---\nText\n", encoding="utf-8")
    assert vs.check_skill(d, True, set()) == ["name: the frontmatter cannot be read"]


def test_a_folder_with_another_name_is_an_error(tmp_path):
    d = _skill(tmp_path)
    d.rename(d.with_name("two"))
    assert vs.check_skill(d.with_name("two"), True, set())[0].startswith("name:")


def test_an_agent_cannot_preload_a_skill_that_is_missing_or_bound_to_paths(tmp_path, monkeypatch):
    _skill(tmp_path, 'paths: ["**/*.sql"]\n', name="by-path")
    _skill(tmp_path, name="fine")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "a.md").write_text(
        "---\nname: a\ndescription: x\nskills: [fine, by-path, missing, plugin:thing]\n---\nx\n", encoding="utf-8")
    monkeypatch.setattr(sl, "SKILLS_DIR", tmp_path / "skills")
    bad = vs.check_preloads(tmp_path)
    assert len(bad) == 2 and "by-path" in bad[0] and "missing" in bad[1], bad


def test_the_listing_counts_what_every_session_pays(tmp_path, monkeypatch):
    for name, front in (("listed", ""), ("by-path", 'paths: ["**/*.sql"]\n'), ("short", ""), ("off", "")):
        _skill(tmp_path, front, name=name)
    (tmp_path / "settings.template.json").write_text(
        json.dumps({"skillOverrides": {"short": "name-only", "off": "off"}}), encoding="utf-8")
    monkeypatch.setattr(sl, "SKILLS_DIR", tmp_path / "skills")
    assert vs.listing(tmp_path) == {"listed": len("listed") + 5 + len(GOOD), "short": len("short") + 3}


def test_a_hand_edit_of_a_vendored_skill_is_noticed(tmp_path, monkeypatch):
    d = _skill(tmp_path)
    monkeypatch.setattr(sl, "SKILLS_DIR", tmp_path / "skills")
    prov = {"_meta": {}, "one": {"baselineHash": sl.dir_content_hash(d, ignore=())}}
    assert sl.edited(prov) == []
    (d / "SKILL.md").write_text("changed", encoding="utf-8")
    assert sl.edited(prov) == ["one"]


# --- what our own texts must not do ---------------------------------------------------------------------------
def _md(names):
    for name in names:
        for f in sorted((SKILLS / name).rglob("*.md")):
            yield f.relative_to(ROOT).as_posix(), f, f.read_text(encoding="utf-8")


def test_links_between_the_files_of_our_skills_resolve():
    broken = []
    for rel, f, text in _md(OURS):
        for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)):
            if not re.match(r"^([a-z]+:|/|~|\$)", target) and not (f.parent / target).exists():
                broken.append(f"{rel} -> {target}")
    assert not broken, broken


def test_no_skill_pipes_a_download_into_a_shell():
    hits = [f"{rel}: {line.strip()[:80]}" for rel, f, text in _md(sl.skill_names()) for line in text.splitlines()
            if re.search(r"curl[^\n|`]*\|\s*(?:ba)?sh\b", line)]
    assert not hits, hits


def test_the_reticle_skills_leave_setup_and_servers_to_the_user():
    for name in ("verify-ui-change", "debug-broken-ui", "false-green-tests", "test-error-states", "design-system-compliance"):
        text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
        assert "In this setup" in text and "@latest" not in text, name
        assert not re.search(r"npx \S+ init|in the background yourself|skills/reticle/SKILL", text), name


def test_graphify_does_not_take_our_skill_for_its_own():
    """With a stamp file, an upgraded graphify replaces the edited skill on its first command."""
    assert not (SKILLS / "graphify" / ".graphify_version").exists()


def test_text_taken_from_others_is_named():
    named = (SKILLS / "THIRD-PARTY.md").read_text(encoding="utf-8")
    for name in OURS:
        fm, body, _ = sl.read_frontmatter(SKILLS / name / "SKILL.md")
        if fm.get("license") or re.search(r"\(After |based on", body):
            assert f"`{name}`" in named, f"{name} carries a licence but is missing in skills/THIRD-PARTY.md"
