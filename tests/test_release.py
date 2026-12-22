"""release.py: a commit is released only when CI ran everything on it and the version is told the same way twice."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import release  # noqa: E402

GREEN = [{"name": n, "conclusion": "success", "started_at": "1"} for n in ("tests (a)", "mods (a)", "real install (a)")]


def test_all_kinds_of_jobs_must_be_green():
    assert release.ci_problem(GREEN) == ""
    assert "real install" in release.ci_problem(GREEN[:2])  # a push alone does not run the installs
    assert "real install" in release.ci_problem([*GREEN[:2], {**GREEN[2], "conclusion": "skipped"}])
    assert "tests (b)" in release.ci_problem([*GREEN, {"name": "tests (b)", "conclusion": "failure", "started_at": "1"}])
    assert release.ci_problem([{**GREEN[0], "conclusion": "failure", "started_at": "0"}, *GREEN]) == ""  # it was run again
    assert "no green run" in release.ci_problem([])


def test_manifest_and_changelog_name_the_same_version(tmp_path):
    (tmp_path / "installer").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "installer" / "manifest.json").write_text(json.dumps({"version": "6.0.1"}), encoding="utf-8")
    (tmp_path / "docs" / "CHANGELOG.md").write_text("# Changelog\n\n## v6.0.0 today\n", encoding="utf-8")
    assert release.version(tmp_path) == ("6.0.1", "the manifest says 6.0.1, the head of the changelog 6.0.0")


def test_this_repository_is_consistent():
    assert release.version()[1] == ""
