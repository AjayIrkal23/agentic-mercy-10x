"""vendor_skill.fetch keeps upstream bytes under core.autocrlf=true (Git for Windows' system default).

Without the override, the Windows replica's install re-vendored four skills with CRLF and rewrote their
R10 hashes in hooks/skills-provenance.json (437 dirty files, 2026-11-16).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import vendor_skill as vs  # noqa: E402


def _upstream(path: Path) -> None:
    path.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=path, check=True, capture_output=True)  # noqa: E731
    run("init", "-q", "-b", "main")
    (path / "a.txt").write_bytes(b"one\ntwo\n")
    run("add", "a.txt")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    run("tag", "v1")


def test_fetch_keeps_lf_when_autocrlf_is_true(tmp_path, monkeypatch):
    up = tmp_path / "up"
    _upstream(up)
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[core]\n\tautocrlf = true\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(vs, "CACHE", tmp_path / "cache")
    dest, _sha = vs.fetch(up.as_uri(), "v1")
    assert (dest / "a.txt").read_bytes() == b"one\ntwo\n"
