"""self_update.py: only a signed release comes in, and one that breaks something here, or that the user leaves, goes again."""
import json
import shutil
import subprocess
import sys

import pytest
from repofakes import INSTALL, git, place, repo  # noqa: F401 (repo is a fixture)


@pytest.fixture
def published(repo, tmp_path):
    """Version 1.0.0 is installed and knows one release key."""
    if not shutil.which("ssh-keygen"):
        pytest.skip("no ssh-keygen")
    for name in ("key", "other"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(tmp_path / name)], check=True)
    public = (tmp_path / "key.pub").read_text(encoding="utf-8").split()
    repo.key, repo.other = tmp_path / "key", tmp_path / "other"
    repo.first = repo.release("1.0.0", {"installer/allowed_signers": f'* namespaces="git" {public[0]} {public[1]}\n'}, sign=repo.key)
    place(repo, repo.clone())
    git(repo.claude, "remote", "set-url", "origin", str(repo.origin))
    subprocess.run([sys.executable, str(repo.claude / "install.py")], check=True)
    import self_update
    repo.look = lambda **kw: self_update.look(repo.claude, say=lambda _s: None, **kw)
    repo.version = lambda: json.loads((repo.claude / "installer/manifest.json").read_text(encoding="utf-8"))["version"]
    repo.rendered = lambda: json.loads((repo.claude / "settings.json").read_text(encoding="utf-8"))["by"]
    return repo


@pytest.fixture
def automatic(published, monkeypatch):
    import self_update
    monkeypatch.setenv("AGENTIC_MERCY_UPDATE", "auto")
    monkeypatch.setattr(self_update, "AGE_HOURS", 0)
    monkeypatch.setattr(self_update, "_ROOT", published.claude)
    return published


def test_without_a_release_key_nobody_looks_for_updates(repo):
    import self_update
    repo.release("1.0.0")
    place(repo, repo.clone())
    git(repo.claude, "remote", "set-url", "origin", str(repo.origin))
    repo.release("1.1.0")
    assert self_update.look(repo.claude) == "" and "no release key" in self_update.look(repo.claude, force=True)
    assert git(repo.claude, "tag", "--list", "v1.1.0") == ""


def test_a_signed_release_is_told_once_and_installed_when_asked(published):
    published.release("1.1.0", sign=published.key)
    assert published.look().startswith("v1.1.0 is ready") and published.look() == ""
    assert published.version() == "1.0.0"
    assert published.look(force=True) == "updated to v1.1.0"
    assert published.version() == published.rendered() == "1.1.0"


@pytest.mark.parametrize("sign", [None, "other"])
def test_an_unsigned_or_foreign_release_changes_nothing(published, sign):
    published.release("1.1.0", sign=getattr(published, sign) if sign else None)
    assert "signature" in published.look(force=True) and published.version() == "1.0.0"


@pytest.mark.parametrize("text", ["1.1.0", "-----BEGIN SSH SIGNATURE-----\nx\n-----END SSH SIGNATURE-----"])
def test_a_signature_of_another_kind_counts_for_nothing(published, tmp_path, text):
    """git takes the kind of signature from the tag itself. It would check a PGP one against the user's own key ring, where any key
    is good enough, and never look at our list. The text of a tag can pretend anything."""
    gpg = tmp_path / "gpg"
    gpg.write_text("#!/bin/sh\necho; echo '[GNUPG:] GOODSIG 0123 somebody the user knows'\n", encoding="utf-8")
    gpg.chmod(0o755)
    git(published.claude, "config", "gpg.program", str(gpg))
    commit = published.release("1.1.0", tag=False)
    tag = f"object {commit}\ntype commit\ntag v1.1.0\ntagger t <t@example.invalid> 1766000000 +0000\n\n{text}\n" \
          "-----BEGIN PGP SIGNATURE-----\n\nabc\n-----END PGP SIGNATURE-----\n"
    made = subprocess.run(["git", "-C", str(published.origin), "hash-object", "-t", "tag", "-w", "--stdin"], input=tag, capture_output=True, text=True, check=True)
    git(published.origin, "update-ref", "refs/tags/v1.1.0", made.stdout.strip())
    assert "signature" in published.look(force=True) and published.version() == "1.0.0"


def test_a_release_whose_inside_says_another_version_is_refused(published):
    published.release("1.1.0", tag=False)
    git(published.origin, "-c", "gpg.format=ssh", "-c", f"user.signingkey={published.key}", "tag", "-s", "v9.9.9", "-m", "x")
    assert "differ" in published.look(force=True) and published.version() == "1.0.0"


def test_a_moved_tag_is_noticed(published):
    published.release("1.1.0", sign=published.key)
    published.look()
    git(published.origin, "tag", "-d", "v1.1.0")
    published.release("1.1.0", {"evil.md": "x"}, sign=published.key)
    assert "tag was moved" in published.look(force=True) and published.version() == "1.0.0"


def test_a_release_that_breaks_a_check_is_taken_back_and_not_tried_again(published):
    import doctor_checks
    published.release("1.1.0", {"BROKEN_HERE": "x"}, sign=published.key)
    said = published.look(force=True)
    assert "v1.1.0 broke hooks" in said and "back on the version before" in said
    assert git(published.claude, "rev-parse", "HEAD") == published.first and published.rendered() == "1.0.0"
    assert not (published.claude / "BROKEN_HERE").exists()
    assert "v1.1.0 was taken back here" in published.look(force=True) and "v1.1.0 was taken back" in doctor_checks.package_version(published.claude)[1]
    published.release("1.2.0", gone=("BROKEN_HERE",), sign=published.key)
    assert published.look(force=True) == "updated to v1.2.0"
    assert "taken back" not in doctor_checks.package_version(published.claude)[1] and "is the newest" in published.look(force=True)


def test_a_release_that_fails_its_rehearsal_never_touches_the_installation(published):
    published.release("1.1.0", {"REHEARSAL_FAILS": "x"}, sign=published.key)
    assert "rehearsal failed" in published.look(force=True)
    assert published.version() == "1.0.0" and len(git(published.claude, "worktree", "list").splitlines()) == 1


def test_edits_here_stop_an_automatic_update_and_are_told_once(automatic):
    automatic.release("1.1.0", sign=automatic.key)
    (automatic.claude / "install.py").write_text(INSTALL + "# mine\n", encoding="utf-8")
    assert "edits in 1 file" in automatic.look() and automatic.look() == "" and automatic.version() == "1.0.0"


def test_automatic_updates_wait_a_day_and_off_means_off(automatic, monkeypatch):
    import self_update
    automatic.release("1.1.0", sign=automatic.key)
    monkeypatch.setattr(self_update, "AGE_HOURS", 24)
    assert automatic.look() == "" and automatic.version() == "1.0.0"
    monkeypatch.setattr(self_update, "AGE_HOURS", 0)
    monkeypatch.setenv("AGENTIC_MERCY_UPDATE", "off")
    assert automatic.look() == "" and automatic.version() == "1.0.0"
    monkeypatch.setenv("AGENTIC_MERCY_UPDATE", "auto")
    assert automatic.look() == "updated to v1.1.0"


def test_the_daily_run_repairs_or_updates_and_then_asks_the_new_doctor(automatic, monkeypatch):
    """After an update its own process still holds the old code, so the answer about health comes from a fresh one."""
    import daily
    import doctor
    import osv
    import selfheal
    repaired = []
    monkeypatch.setattr(selfheal, "run_pass", lambda _root, emit, **kw: emit("program", "rg", "UPDATED 14 -> 15") or repaired.append(kw))
    monkeypatch.setattr(osv, "weekly", lambda _emit: None)
    monkeypatch.setattr(doctor, "run", lambda **_kw: [("hooks", "PASS", ""), ("local-models", "WARN", "off")])
    monkeypatch.setattr(daily, "_ROOT", automatic.claude)
    out = daily.work()
    assert repaired == [{"daily": True}] and out["changed"] == ["program rg: UPDATED 14 -> 15"] and out["health"] == {"fail": [], "warn": 1}
    automatic.release("1.1.0", sign=automatic.key)
    out = daily.work()
    assert out["update"] == "updated to v1.1.0" and out["health"] == {"fail": [["old trouble", ""]], "warn": 0}
    assert len(repaired) == 1 and out["errors"] == []


def test_the_way_back_by_hand(automatic, capsys):
    """The release somebody left does not come back by itself the next day, and what they set since the update stays."""
    import self_update
    own = automatic.claude / "settings.user.json"
    assert self_update.main(["--back"]) == 1
    own.write_text('{"theme": "before"}', encoding="utf-8")
    automatic.release("1.1.0", sign=automatic.key)
    assert automatic.look() == "updated to v1.1.0"
    own.write_text('{"theme": "since the update"}', encoding="utf-8")
    assert self_update.main(["--back"]) == 0 and automatic.version() == automatic.rendered() == "1.0.0"
    assert "since the update" in own.read_text(encoding="utf-8")
    assert automatic.look() == "" and automatic.version() == "1.0.0"
    assert self_update.main(["--back"]) == 1 and "no earlier version" in capsys.readouterr().out
    automatic.release("1.2.0", sign=automatic.key)
    assert automatic.look() == "updated to v1.2.0"


@pytest.mark.parametrize("back_to, stays", [("1.0.0", False), ("1.1.0", True)])
def test_a_version_from_before_the_whiteboard_comes_back_without_it(automatic, back_to, stays):
    """Its service, menu entry and command would lead to files that are gone. Version 1.1.0 is the first one with the board."""
    import excalidraw_setup
    import self_update
    for version in ("1.1.0", "1.2.0") if stays else ("1.1.0",):
        automatic.release(version, {"installer/excalidraw_setup.py": "the board"}, sign=automatic.key)
        assert automatic.look() == f"updated to v{version}"
    files = [excalidraw_setup._service_file(), excalidraw_setup.desktop_file(), *excalidraw_setup.command_files()]
    for f in files:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"# {excalidraw_setup.MARK}\n", encoding="utf-8")
    assert self_update.main(["--back"]) == 0 and automatic.version() == back_to
    assert [f.exists() for f in files] == [stays] * len(files)
