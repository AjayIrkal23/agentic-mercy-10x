"""package.py: the first copy of the package, and later versions out of a clone, a zip or a copy without git."""
import os
import shutil
from types import SimpleNamespace

import pytest
from repofakes import git, place, repo  # noqa: F401 (repo is a fixture)


def test_a_first_install_keeps_the_users_files_and_can_be_updated(repo):
    repo.release("1.0.0", {"CLAUDE.md": "ours", "rules/a.md": "a"})
    repo.claude.mkdir(parents=True)
    (repo.claude / "CLAUDE.md").write_text("my own words", encoding="utf-8")
    (repo.claude / "notes.txt").write_text("mine", encoding="utf-8")
    said = place(repo, repo.clone())
    assert (repo.claude / "CLAUDE.md").read_text(encoding="utf-8") == "ours" and (repo.claude / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert [f.read_text(encoding="utf-8") for f in (repo.claude / "backups").rglob("CLAUDE.md")] == ["my own words"]
    assert "kept 1 of your files" in said[0]
    assert git(repo.claude, "status", "--porcelain", "--untracked-files=no") == ""
    repo.release("1.1.0", {"rules/b.md": "b"}, gone=["rules/a.md"])
    place(repo, repo.clone("clone2"))
    assert (repo.claude / "rules/b.md").is_file() and not (repo.claude / "rules/a.md").exists()


@pytest.mark.parametrize("after", [0, 1, 3, "all"])
def test_a_first_copy_that_was_stopped_is_done_by_the_next_run(repo, monkeypatch, after):
    """A power cut, Ctrl+C or a full disk. The next run used to take the half copy for a finished one, ended with 0 and had installed nothing."""
    import landing
    import uninstall
    repo.release("1.0.0", {"CLAUDE.md": "ours", "a.md": "a", "rules/a.md": "a", "hooks/dispatch.py": "x"})
    repo.claude.mkdir(parents=True)
    (repo.claude / "CLAUDE.md").write_text("my own words", encoding="utf-8")
    real, moved = landing.plat.replace_file, []

    def stop(src, dst):
        if len(moved) == after:
            raise KeyboardInterrupt
        moved.append(dst)
        real(src, dst)
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(landing.plat, "replace_file", stop)
        if after == "all":
            m.setattr("package.os.sync", lambda: (_ for _ in ()).throw(KeyboardInterrupt))
        place(repo, repo.clone())
    place(repo, repo.clone("again"))
    assert (repo.claude / "CLAUDE.md").read_text(encoding="utf-8") == "ours" and (repo.claude / "hooks/dispatch.py").is_file()
    assert git(repo.claude, "status", "--porcelain", "--untracked-files=no") == "" and not list(repo.claude.glob(".git-new-*"))
    for _what, go in uninstall.files(repo.claude):
        assert go()
    assert (repo.claude / "CLAUDE.md").read_text(encoding="utf-8") == "my own words"


@pytest.mark.parametrize("linked", [("skills", "hooks", "CLAUDE.md"), ("CLAUDE.md",)])
def test_a_setup_that_is_linked_from_dotfiles_keeps_working_and_comes_back(repo, linked):
    """git puts folders of its own in place of links: their skills were gone, and their Stop hook, whose file was missing, blocked every session."""
    import uninstall
    theirs = {"skills/mine/SKILL.md": "mine", "skills/both/SKILL.md": "mine, too", "skills/both/notes.md": "mine", "hooks/mine.sh": "exit 0", "CLAUDE.md": "my own words"}
    dotfiles = repo.home / "dotfiles" / "claude"

    def untouched():
        return {p.relative_to(dotfiles).as_posix(): p.read_text(encoding="utf-8") for p in dotfiles.rglob("*") if p.is_file()} == theirs
    for name, text in theirs.items():
        (dotfiles / name).parent.mkdir(parents=True, exist_ok=True)
        (dotfiles / name).write_text(text, encoding="utf-8")
    repo.claude.mkdir(parents=True)
    for name in linked:
        (repo.claude / name).symlink_to(f"../dotfiles/claude/{name}")  # as stow does it
    seen = {n: t for n, t in theirs.items() if n.split("/")[0] in linked}
    ours = {"CLAUDE.md": "ours", "skills/ours/SKILL.md": "ours", "skills/both/SKILL.md": "ours", "hooks/dispatch.py": "x"}
    repo.release("1.0.0", ours)
    place(repo, repo.clone())
    repo.release("1.1.0", {"skills/ours/SKILL.md": "ours, better"})
    place(repo, repo.clone("newer"))
    now = {**seen, **ours, "skills/ours/SKILL.md": "ours, better"}
    assert {n: (repo.claude / n).read_text(encoding="utf-8") for n in now} == now and untouched()
    assert git(repo.claude, "status", "--porcelain", "--untracked-files=no") == "" and (repo.claude / "hooks").resolve().parent == repo.claude  # where hooks look for the rest
    for _what, go in uninstall.files(repo.claude):
        assert go()
    assert {n: os.readlink(repo.claude / n) for n in linked} == {n: f"../dotfiles/claude/{n}" for n in linked} and untouched()


def test_a_full_disk_or_a_closed_folder_is_named_before_anything_changes(repo, monkeypatch):
    """git deletes first and then leaves files of 0 bytes: hooks that say nothing, or, when one is missing, sessions in which every prompt is blocked."""
    import landing
    import package
    old = repo.release("1.0.0", {"CLAUDE.md": "ours", "rules/a.md": "a"})
    (repo.claude / "rules").mkdir(parents=True)
    (repo.claude / "CLAUDE.md").write_text("my own words", encoding="utf-8")
    full = SimpleNamespace(free=5 << 20)
    with monkeypatch.context() as m, pytest.raises(package.Refused, match="too full: 20 MB needed, 5 MB free"):
        m.setattr(landing.shutil, "disk_usage", lambda _p: full)
        place(repo, repo.clone())
    (repo.claude / "rules").chmod(0o555)
    with pytest.raises(package.Refused, match="No right to write into .*rules. Nothing was changed"):
        place(repo, repo.clone("c2"))
    (repo.claude / "rules").chmod(0o755)
    assert (repo.claude / "CLAUDE.md").read_text(encoding="utf-8") == "my own words" and not (repo.claude / "install.py").exists()
    place(repo, repo.clone("c3"))
    repo.release("1.1.0", {"CLAUDE.md": "ours, better"})
    with monkeypatch.context() as m, pytest.raises(package.Refused, match="too full"):  # and an update
        m.setattr(landing.shutil, "disk_usage", lambda _p: full)
        place(repo, repo.clone("c4"))
    assert git(repo.claude, "rev-parse", "HEAD") == old and git(repo.claude, "status", "--porcelain", "--untracked-files=no") == ""


def test_edits_and_own_commits_stop_an_update_without_changing_anything(repo):
    import package
    repo.release("1.0.0", {"CLAUDE.md": "ours"})
    place(repo, repo.clone())
    old = git(repo.claude, "rev-parse", "HEAD")
    repo.release("1.1.0", {"CLAUDE.md": "ours, better"})
    (repo.claude / "CLAUDE.md").write_text("edited here", encoding="utf-8")
    with pytest.raises(package.Refused, match="CLAUDE.md"):
        place(repo, repo.clone("c2"))
    assert (repo.claude / "CLAUDE.md").read_text(encoding="utf-8") == "edited here" and git(repo.claude, "rev-parse", "HEAD") == old
    git(repo.claude, "commit", "-aqm", "mine")
    with pytest.raises(package.Refused, match="commits"):
        place(repo, repo.clone("c3"))


def test_an_older_folder_never_replaces_a_newer_installation(repo):
    import package
    repo.release("1.0.0")
    old = repo.clone("old")
    repo.release("2.0.0")
    place(repo, repo.clone("new"))
    with pytest.raises(package.Refused, match="already runs version 2.0.0"):
        place(repo, old)


def test_a_copy_of_an_old_version_without_git_loses_the_files_that_version_left(repo):
    """Agents and skills the new version dropped would otherwise still be offered."""
    repo.release("5.4.0", {"agents/old.md": "old", "agents/edited.md": "old", "library/a/b.md": "old", "CLAUDE.md": "v5"})
    shutil.copytree(repo.clone("v5"), repo.claude, ignore=shutil.ignore_patterns(".git"))
    (repo.claude / "agents/edited.md").write_text("the user's version", encoding="utf-8")
    repo.release("6.0.0", {"CLAUDE.md": "v6"}, gone=["agents/old.md", "agents/edited.md", "library/a/b.md"])
    said = place(repo, repo.clone("v6"))
    assert (repo.claude / "CLAUDE.md").read_text(encoding="utf-8") == "v6" and not (repo.claude / "agents/old.md").exists()
    assert (repo.claude / "agents/edited.md").read_text(encoding="utf-8") == "the user's version"
    assert not said and not (repo.claude / "library").exists()  # nothing of the user's was replaced, and no empty folder is left


@pytest.mark.parametrize("work", [None, "commit", "stash", "branch"])
def test_uninstall_keeps_a_repository_that_holds_the_users_own_work(repo, work):
    import uninstall
    repo.release("1.0.0", {"a.md": "1"}, tag=False)
    place(repo, repo.clone())
    repo.release("1.1.0", {"a.md": "2"}, tag=False)
    place(repo, repo.clone("again"))  # this commit came from a folder: no server and no tag names it here
    if work:
        (repo.claude / "a.md").write_text("mine", encoding="utf-8")
        if work == "stash":
            git(repo.claude, "stash", "-q")
        else:
            git(repo.claude, "switch", "-q", "-c", "side") if work == "branch" else None
            git(repo.claude, "commit", "-q", "-a", "-m", "mine")
            git(repo.claude, "switch", "-q", "main") if work == "branch" else None
    steps = uninstall.files(repo.claude)
    for _what, go in steps:
        assert go()
    assert (repo.claude / ".git").exists() is bool(work) and any("nowhere else" in what for what, _go in steps) is bool(work)
    assert not (repo.claude / "a.md").exists()


def test_an_update_keeps_a_file_of_the_users_where_the_new_version_brings_its_own(repo):
    """A skill they made or installed, which a later version ships under the same name: git wrote over it, and no copy was left."""
    repo.release("1.0.0", {"CLAUDE.md": "ours"})
    repo.claude.mkdir(parents=True)
    place(repo, repo.clone())
    theirs = repo.claude / "skills/board/SKILL.md"
    theirs.parent.mkdir(parents=True)
    theirs.write_text("my own board", encoding="utf-8")
    repo.release("1.1.0", {"skills/board/SKILL.md": "ours now"})
    place(repo, repo.clone("clone2"))
    assert theirs.read_text(encoding="utf-8") == "ours now"
    assert [f.read_text(encoding="utf-8") for f in (repo.claude / "backups").rglob("SKILL.md")] == ["my own board"]


def test_a_downloaded_zip_installs_and_updates_too(repo, tmp_path):
    def unzip(name):
        shutil.copytree(repo.clone("for-" + name), tmp_path / name, ignore=shutil.ignore_patterns(".git"))
        return tmp_path / name
    repo.release("1.0.0", {"a.md": "1", "b.md": "1", "old.md": "1"})
    place(repo, unzip("z1"))
    (repo.claude / "b.md").write_text("mine", encoding="utf-8")
    repo.release("1.1.0", {"a.md": "2", "b.md": "2"}, gone=["old.md"])
    said = place(repo, unzip("z2"))
    assert (repo.claude / "a.md").read_text(encoding="utf-8") == "2" and not (repo.claude / "old.md").exists()
    assert [f.read_text(encoding="utf-8") for f in (repo.claude / "backups").rglob("b.md")] == ["mine"] and said
