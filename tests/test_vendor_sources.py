"""scripts/vendor_skill.py: our changes to a copied skill, files put into a skill of our own, and the upstream check.
The upstream here is a small git repository made by the test, so nothing goes over the network."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("yaml")

import skills_lib as sl  # noqa: E402
import vendor_skill as vs  # noqa: E402

BODY = "# Guide\n\nStart.\n\n## Big part\n\nLong text.\n\n### Detail\n\nMore.\n\n## End\n\nLast.\n"


class Upstream:
    def __init__(self, path: Path):
        self.path = path
        path.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        self.write("skills/one/SKILL.md", f"---\nname: one\ndescription: old\nversion: 1\n---\n{BODY}")
        self.write("skills/one/extra.md", "extra\n")
        self.write("other/file.txt", "x\n")
        self.write("LICENSE", "MIT\n")

    def git(self, *a: str) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.path, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, rel: str, text: str) -> str:
        f = self.path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-qm", rel)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def box(tmp_path, monkeypatch):
    up = Upstream(tmp_path / "up")
    (tmp_path / "home" / "skills").mkdir(parents=True)
    monkeypatch.setattr(vs, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(sl, "SKILLS_DIR", tmp_path / "home" / "skills")
    return up, tmp_path / "home" / "skills", {"repo": up.path.as_uri(), "ref": up.git("rev-parse", "HEAD"), "subpath": "skills/one"}


def test_all_kinds_of_change_are_applied(box):
    _, skills, entry = box
    vs.vendor("one", {**entry, "prune": ["extra.md"], "license_files": ["LICENSE"],
                      "patches": [{"file": "SKILL.md", "find": "Start.", "replace": "Begin."}],
                      "frontmatter_overrides": {"version": None, "description": "New: with a colon"},
                      "prepend_body": "> Note.", "append_body": "## Ours\n\nAdded."})
    fm, body, ok = sl.read_frontmatter(skills / "one" / "SKILL.md")
    assert ok and fm == {"name": "one", "description": "New: with a colon"}
    assert body.index("> Note.") < body.index("Begin.") < body.index("Last.") < body.index("## Ours")
    assert sorted(p.name for p in (skills / "one").iterdir()) == [".vendored.json", "LICENSE", "SKILL.md"]


def test_a_patch_without_its_target_stops_and_keeps_the_old_copy(box):
    _, skills, entry = box
    vs.vendor("one", entry)
    with pytest.raises(ValueError, match="patch target not found"):
        vs.vendor("one", {**entry, "patches": [{"file": "SKILL.md", "find": "gone upstream", "replace": ""}]})
    assert "Start." in (skills / "one" / "SKILL.md").read_text(encoding="utf-8")


def test_a_split_moves_one_part_and_leaves_a_pointer(box):
    _, skills, entry = box
    vs.vendor("one", {**entry, "split": [{"at": "## Big part", "until": "## End", "to": "big.md"}]})
    text = (skills / "one" / "SKILL.md").read_text(encoding="utf-8")
    assert "Long text." not in text and "Last." in text and "Read `big.md` for this part (Detail)." in text
    assert (skills / "one" / "big.md").read_text(encoding="utf-8") == "## Big part\n\nLong text.\n\n### Detail\n\nMore.\n"
    with pytest.raises(ValueError, match="split heading not found"):
        vs.vendor("one", {**entry, "split": [{"at": "## Big part", "until": "## Gone", "to": "big.md"}]})


def test_an_entry_with_a_slash_puts_files_into_our_own_skill(box):
    _, skills, entry = box
    (skills / "ours").mkdir()
    (skills / "ours" / "SKILL.md").write_text("ours\n", encoding="utf-8")
    vs.vendor("ours/references/one", {**entry, "sparse": True, "rename": {"SKILL.md": "one.md"}, "license_files": ["LICENSE"]})
    assert (skills / "ours" / "SKILL.md").read_text(encoding="utf-8") == "ours\n"
    assert sorted(p.name for p in (skills / "ours" / "references" / "one").iterdir()) == \
        [".vendored.json", "LICENSE", "extra.md", "one.md"]
    assert sl.skill_names() == ["ours"]


def test_a_sparse_copy_keeps_the_root_files_where_cone_mode_is_not_the_default(box, tmp_path, monkeypatch):
    """git before 2.37, or one set that way. A clone an earlier run left behind without cone mode is not used again."""
    _, skills, entry = box
    old_default = tmp_path / "gitconfig"
    old_default.write_text("[core]\n\tsparseCheckoutCone = false\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(old_default))
    left = vs.CACHE / f"{vs._slug(entry['repo'], entry['ref'])}-{vs.hashlib.sha256(b'skills/one').hexdigest()[:8]}"
    (left / ".git").mkdir(parents=True)  # what the version before this one named its clone; nothing usable in it
    vs.vendor("one", {**entry, "sparse": True, "license_files": ["LICENSE"]})
    assert (skills / "one" / "LICENSE").read_text(encoding="utf-8") == "MIT\n"


@pytest.mark.parametrize("change, says", [
    (("other/file.txt", "y\n"), "MOVED(repo)"),
    (("skills/one/extra.md", "changed\n"), "BEHIND"),
    (("skills/one/agents/a.yaml", "pruned here\n"), "MOVED(repo)"),
])
def test_the_check_looks_at_the_skills_own_folder(box, change, says):
    up, _, entry = box
    assert vs.upstream_state(entry, entry["ref"]) == "OK"
    assert vs.upstream_state({**entry, "prune": ["agents"]}, up.write(*change)) == says


def test_the_check_says_when_upstream_dropped_the_folder_or_cannot_be_asked(box, tmp_path):
    up, _, entry = box
    up.git("rm", "-rq", "skills/one")
    up.git("commit", "-qm", "gone")
    assert vs.upstream_state(entry, up.git("rev-parse", "HEAD")) == "GONE"
    assert vs.upstream_state({**entry, "repo": (tmp_path / "nowhere").as_uri()}, "a" * 40) == "?"


def test_only_a_fresh_copy_gets_a_new_hash_so_a_hand_edit_stays_visible(box, tmp_path, monkeypatch):
    _, skills, entry = box
    monkeypatch.setattr(sl, "HOOKS_DIR", tmp_path)
    prov = lambda: json.loads((tmp_path / "skills-provenance.json").read_text(encoding="utf-8"))  # noqa: E731
    both = {"one": entry, "two": entry}
    for name in both:
        vs.vendor(name, entry)
    vs.write_provenance(both, set(both))
    assert sl.edited(prov()) == []
    (skills / "one" / "extra.md").write_text("by hand\n", encoding="utf-8")
    vs.write_provenance(both, {"two"})
    assert sl.edited(prov()) == ["one"]
    vs.vendor("one", entry)
    vs.write_provenance(both, {"one"})
    assert sl.edited(prov()) == [] and (skills / "one" / "extra.md").read_text(encoding="utf-8") == "extra\n"


# --- the real list ----------------------------------------------------------------------------------------------
def test_every_shared_text_is_defined_and_every_source_is_registered():
    sources = vs.load_sources()  # raises KeyError for an unknown @name
    assert all(not str(e.get("prepend_body", "")).startswith("@") for e in sources.values())
    prov = json.loads((ROOT / "hooks" / "skills-provenance.json").read_text(encoding="utf-8"))
    assert set(prov) - {"_meta"} == set(sources)
    assert all(e["ref"].startswith("v") or len(e["ref"]) == 40 for e in sources.values()), "a pin is a tag or a full commit id"


def test_no_links_in_the_skill_tree():
    assert [p for p in (ROOT / "skills").rglob("*") if p.is_symlink()] == []  # Windows cannot check them out
