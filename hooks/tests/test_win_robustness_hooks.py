"""lib/platform.py under Windows rules, part 3: the encoding of what programs print, and Windows paths in git commands."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

import pytest

_HOOKS = pathlib.Path(__file__).resolve().parents[1]
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))

import commit_docs_check as cdc  # noqa: E402
from lib import platform as plat  # noqa: E402


# --------------------------------------------------------------------------- #
# A6-03: run() decodes child output as UTF-8 (not the ANSI code page) in text mode
# --------------------------------------------------------------------------- #
def test_run_decodes_utf8_with_replacement_in_text_mode_only(monkeypatch):
    monkeypatch.setattr(plat, "IS_WINDOWS", True)
    seen: list = []

    def fake(cmd, **kw):
        seen.append(kw)
        if not kw.get("shell"):
            raise OSError(193, "shim")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(subprocess, "run", fake)
    plat.run(["x"])
    assert [(kw.get("encoding"), kw.get("errors")) for kw in seen] == [("utf-8", "replace")] * 2
    seen.clear()
    plat.run(["x"], text=False)
    assert all(kw.get("encoding") is None for kw in seen)


def test_run_survives_utf8_output_under_an_ansi_parent():
    """A fresh Windows box has no machine-wide PYTHONUTF8: the reader thread died on 0x81."""
    parent = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom lib import platform as p\n"
              "r = p.run([sys.executable, '-c', \"import sys; sys.stdout.buffer.write(b'ok \\\\xd0\\\\x81')\"])\n"
              "sys.stdout.buffer.write(repr(r.stdout).encode('ascii', 'backslashreplace'))\n")
    env = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp1252")
    out = subprocess.run([sys.executable, "-X", "utf8=0", "-c", parent, str(_HOOKS)],
                         capture_output=True, env=env, check=False)
    want = repr("ok Ё").encode("ascii", "backslashreplace").decode()
    assert out.stdout.decode("ascii") == want, out.stderr.decode("utf-8", "replace")[-300:]


# --------------------------------------------------------------------------- #
# A4-07: commit_docs_check on Windows paths
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("cmd", [
    r'git -C D:\Projects\x commit -m "y"',
    r"cd D:\Projects\x && git commit -m y",
    r'git -C "D:\Projects\x" commit -m y',
    "git -C D:/Projects/x commit -m y",
    "cd /d/Projects/x && git commit -m y",
])
def test_windows_commit_directories_survive_tokenising(monkeypatch, cmd):
    monkeypatch.setattr(cdc.plat, "IS_WINDOWS", True)
    commits = cdc.git_commits(cmd, "C:/Users/me")
    assert [d for _, d in commits] == ["D:/Projects/x"]


def test_posix_commit_directories_are_untouched(monkeypatch):
    monkeypatch.setattr(cdc.plat, "IS_WINDOWS", False)
    commits = cdc.git_commits("cd /d/Projects/x && git commit -m y", "/home/me")
    assert [d for _, d in commits] == [os.path.normpath("/d/Projects/x")]
    commits = cdc.git_commits(r"git commit -m 'a\b'", "/home/me")
    assert commits[0][0] == ["-m", r"a\b"]
