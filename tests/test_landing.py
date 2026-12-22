"""The files of another version come in while sessions are open and start hooks. The git in it is real."""
import os
import threading

import pytest
from repofakes import git, repo  # noqa: F401


@pytest.fixture
def two(repo, tmp_path):  # noqa: F811
    """A checkout with two commits: ``two.root``, ``two.old``, ``two.new``. The second one changes, adds and removes files, sets
    a right, and has a file where the first has a folder and the other way round."""
    repo.root = tmp_path / "checkout"
    git(tmp_path, "init", "-q", "-b", "main", str(repo.root))

    def commit(files, runs=()):
        for name in git(repo.root, "ls-files").splitlines():
            (repo.root / name).unlink()
        for folder in sorted((p for p in repo.root.rglob("*") if p.is_dir() and ".git" not in p.parts), reverse=True):
            folder.rmdir()
        for name, text in files.items():
            (repo.root / name).parent.mkdir(parents=True, exist_ok=True)
            (repo.root / name).write_text(text, encoding="utf-8")
            (repo.root / name).chmod(0o755 if name in runs else 0o644)
        git(repo.root, "add", "-A")
        git(repo.root, "commit", "-q", "-m", "x")
        return git(repo.root, "rev-parse", "HEAD")
    repo.old = commit({"hooks/dispatch.py": "old " * 9000, "tool.sh": "echo", "a/b": "in a folder", "c": "a file", "deep/er/gone": "x"})
    repo.new = commit({"hooks/dispatch.py": "new " * 9999, "tool.sh": "echo", "a": "a file now", "c/d": "in a folder now", "x/y/z": "added"}, runs=["tool.sh"])
    return repo


def test_a_hook_that_starts_meanwhile_always_finds_its_file_whole(two):
    """With git alone the file is missing for a moment in nearly every move. Python then ends with 2, and Claude Code blocks the prompt."""
    import landing
    path, bad, stop = str(two.root / "hooks/dispatch.py"), [], threading.Event()

    def watch():
        while not stop.is_set():
            try:
                if os.stat(path).st_size not in (4 * 9000, 4 * 9999):
                    bad.append("cut short")
            except OSError:
                bad.append("missing")
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    for _ in range(6):
        assert landing.land(two.root, two.old, two.new) == "" and landing.land(two.root, two.new, two.old) == ""
    stop.set()
    watcher.join()
    assert not bad


@pytest.mark.parametrize("refuses", [None, "hooks/dispatch.py", "x/y/z"])
def test_the_result_is_the_commit_also_when_a_file_cannot_be_moved(two, monkeypatch, refuses):
    import landing
    git(two.root, "reset", "-q", "--hard", two.old)
    real = landing.plat.replace_file

    def replace(src, dst):
        if refuses and dst == two.root / refuses:
            raise PermissionError("in use")
        real(src, dst)
    monkeypatch.setattr(landing.plat, "replace_file", replace)
    assert landing.land(two.root, two.new, two.old) == ""
    assert git(two.root, "rev-parse", "HEAD") == two.new and git(two.root, "status", "--porcelain") == ""
    assert (two.root / "a").read_text(encoding="utf-8") == "a file now" and (two.root / "c/d").is_file() and not (two.root / "deep").exists()
    assert os.access(two.root / "tool.sh", os.X_OK) and not list((two.root / ".git").glob("landing-*"))


def test_an_update_that_git_cannot_write_leaves_the_version_before(two, monkeypatch):
    import landing
    import package
    git(two.root, "reset", "-q", "--hard", two.old)
    real = landing.land
    monkeypatch.setattr(landing, "land", lambda root, commit, old="": "disk full" if commit == two.new else real(root, commit, old))
    with pytest.raises(package.Refused, match="disk full"):
        package.forward(two.root, two.new)
    assert git(two.root, "rev-parse", "HEAD") == two.old and git(two.root, "status", "--porcelain") == ""
