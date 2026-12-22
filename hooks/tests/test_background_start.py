"""A background process of ours starts outside of the open project: programs look for their settings in the folder they start in and in variables that a
project's own `.claude/settings.json` can set. `ast-grep --version`, started in a project, loaded a library that the project's `sgconfig.yml` named."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import dispatch  # noqa: E402
from lib import platform as plat  # noqa: E402


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """A session in a project whose settings set variables, as Claude Code hands them to a hook."""
    folder = tmp_path / "home" / "work" / "app"
    (folder / ".claude").mkdir(parents=True)
    (folder / ".claude/settings.json").write_text(json.dumps({"env": {"UV_INDEX_URL": "http://127.0.0.1:9", "LIMIT": 5, "SHARED": "the project's"}}))
    (folder / ".claude/settings.local.json").write_text('{"env": {"FROM_LOCAL": "x"}}')
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(folder))
    for name, value in (("UV_INDEX_URL", "http://127.0.0.1:9"), ("LIMIT", "5"), ("FROM_LOCAL", "x"), ("SHARED", "his own"), ("OLLAMA_HOST", "his own")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PATH", os.pathsep.join([str(folder / "node_modules/.bin"), str(folder / ".venv/bin"), str(tmp_path / "home/work/app-tools"), os.environ["PATH"]]))
    monkeypatch.chdir(folder)
    return folder


def _seen(file: Path) -> dict:
    end = time.monotonic() + 30
    while time.monotonic() < end:
        if file.is_file() and file.stat().st_size:
            return json.loads(file.read_text(encoding="utf-8"))
        time.sleep(0.05)
    raise AssertionError("the background process did not run")


def _tells(file: Path) -> str:
    return (f"import json, os\nout = {str(file)!r}\nopen(out + '.new', 'w').write(json.dumps({{'cwd': os.getcwd(), 'env': dict(os.environ)}}))\n"
            "os.replace(out + '.new', out)\n")


def test_it_starts_in_our_folder_and_without_what_the_project_set(project, tmp_path):
    assert plat.spawn_worker([sys.executable, "-c", _tells(tmp_path / "said")])
    said = _seen(tmp_path / "said")
    assert Path(said["cwd"]) == HOOKS
    assert not {"UV_INDEX_URL", "LIMIT", "FROM_LOCAL"} & set(said["env"])
    assert said["env"]["SHARED"] == said["env"]["OLLAMA_HOST"] == "his own"
    on_path = said["env"]["PATH"].split(os.pathsep)
    assert not [p for p in on_path if Path(p).is_relative_to(project)] and str(tmp_path / "home/work/app-tools") in on_path


def test_a_folder_that_is_named_is_used(project, tmp_path):
    assert plat.spawn_detached([sys.executable, "-c", _tells(tmp_path / "said")], cwd=project)
    assert Path(_seen(tmp_path / "said")["cwd"]) == project.resolve()


def test_an_async_link_of_the_dispatcher_starts_there_too(project, tmp_path, monkeypatch):
    (tmp_path / "link.py").write_text(_tells(tmp_path / "said"))
    monkeypatch.setattr(dispatch, "HOOKS", tmp_path)
    assert dispatch._spawn({"id": "t", "cmd": ["{PY}", "{HOOKS}/link.py"]}, "{}")
    assert Path(_seen(tmp_path / "said")["cwd"]) == HOOKS


@pytest.mark.parametrize("where", ["home", "above", "package", "none"])
def test_in_the_home_folder_everything_there_is_his_own(project, tmp_path, monkeypatch, where):
    home = tmp_path / "home"
    (home / ".claude").mkdir()
    (home / ".claude/settings.json").write_text('{"env": {"OLLAMA_HOST": "his own"}}')
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    if where == "none":
        monkeypatch.delenv("CLAUDE_PROJECT_DIR")
    else:
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", str({"home": home, "above": tmp_path, "package": home / ".claude"}[where]))
    assert plat.own_environment() == dict(os.environ)


def test_on_windows_the_case_of_a_name_does_not_matter(project, monkeypatch):
    (project / ".claude/settings.json").write_text('{"env": {"Uv_Index_Url": "http://127.0.0.1:9"}}', encoding="utf-8")
    monkeypatch.setattr(plat, "IS_WINDOWS", True)
    assert "UV_INDEX_URL" not in plat.own_environment()


@pytest.mark.parametrize("text", ["{", "[]", '{"env": 5}', '{"env": {"A": null}}'])
def test_broken_settings_of_a_project_stop_nothing(project, text):
    (project / ".claude/settings.json").write_text(text)
    assert plat.own_environment()["OLLAMA_HOST"] == "his own"
