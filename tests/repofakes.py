"""A small package with a published side, for the tests of the package's own files and updates. The git in it is real."""
import json
import os
import shutil
import subprocess

import pytest

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
INSTALL = '''import json, pathlib, sys
root = pathlib.Path(__file__).parent
if "--ci" in sys.argv:
    sys.exit(1 if (root / "REHEARSAL_FAILS").exists() else 0)
(root / "settings.json").write_text(json.dumps({"by": json.load(open(root / "installer/manifest.json"))["version"]}))
'''
DOCTOR = '''import json, pathlib
root = pathlib.Path(__file__).parents[1]
print(json.dumps([{"name": "hooks", "status": "FAIL" if (root / "BROKEN_HERE").exists() else "PASS", "detail": ""},
                  {"name": "old trouble", "status": "FAIL", "detail": ""}]))
'''


def git(folder, *args):
    cp = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    assert cp.returncode == 0, cp.stderr
    return cp.stdout.strip()


def place(repo, src):
    import package
    said = []
    package.place(src, repo.claude, say=said.append)
    return said


@pytest.fixture
def repo(machine, monkeypatch, tmp_path):
    """``repo.release(version, files, gone, tag, sign)`` publishes, ``repo.clone()`` is what a user installs from."""
    if os.name != "posix":
        pytest.skip("the test machine has no git on its PATH there; CI covers Windows with a real install")
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin"]))
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(machine.claude))
    shutil.rmtree(machine.claude)
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")

    def release(version, files=None, gone=(), tag=True, sign=None):
        for name, text in {"installer/manifest.json": json.dumps({"version": version}), "install.py": INSTALL,
                           "installer/doctor.py": DOCTOR, ".gitignore": "settings.json\nstate/\n", **(files or {})}.items():
            (origin / name).parent.mkdir(parents=True, exist_ok=True)
            (origin / name).write_text(text, encoding="utf-8")
        for name in gone:
            (origin / name).unlink()
        git(origin, "add", "-A")
        git(origin, "commit", "-q", "-m", version)
        if tag:
            kind = ["-c", "gpg.format=ssh", "-c", f"user.signingkey={sign}", "tag", "-s"] if sign else ["tag", "-a"]
            git(origin, *kind, f"v{version}", "-m", version)
        return git(origin, "rev-parse", "HEAD")

    def clone(name="clone"):
        git(tmp_path, "clone", "-q", str(origin), name)
        return tmp_path / name
    machine.origin, machine.release, machine.clone = origin, release, clone
    return machine
