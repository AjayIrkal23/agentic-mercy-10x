"""lib/mcp_ids and the never-indexed folders: home, outside a repository, this checkout and any copy of the package."""
from __future__ import annotations

import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import mcp_ids  # noqa: E402


def test_a_project_is_found_from_any_folder_inside_it(tmp_path):
    (tmp_path / "p" / ".git").mkdir(parents=True)
    (tmp_path / "p" / "src").mkdir()
    assert mcp_ids.project_root(tmp_path / "p" / "src") == (tmp_path / "p").resolve()


def test_folders_that_are_never_indexed(monkeypatch, tmp_path):
    copy = tmp_path / "copy"
    for rel in (".git/HEAD", "hooks/dispatch.config.json", "installer/manifest.json"):
        (copy / rel).parent.mkdir(parents=True, exist_ok=True)
        (copy / rel).write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # this checkout stays excluded whatever HOME says
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    for path in (tmp_path, Path.home(), "", None, copy, HOOKS):
        assert mcp_ids.project_root(path) is None, path
