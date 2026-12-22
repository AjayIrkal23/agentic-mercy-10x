"""Every graphify process this package starts leaves the owner's skill alone, and the server starts without a repository's graph.

On its first command after an upgrade graphify replaces each installed skill of its own; on 2026-12-22 a test build replaced the
owner's edited `skills/graphify/` that way. `GRAPHIFY_NO_AUTO_REFRESH=1` stops it.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import index_docs, tool_env  # noqa: E402


@pytest.fixture
def launcher(monkeypatch, tmp_path):
    for var in ("GRAPHIFY_PYTHON", "AGENTIC_MERCY_TOOLS_DIR", "LOCALAPPDATA", "GRAPHIFY_NO_AUTO_REFRESH"):
        monkeypatch.delenv(var, raising=False)
    for var, value in (("HOME", tmp_path), ("USERPROFILE", tmp_path), ("PATH", tmp_path / "path"), ("CLAUDE_HOOK_DOTSTATE_DIR", tmp_path / "state")):
        monkeypatch.setenv(var, str(value))
    spec = importlib.util.spec_from_file_location("graphify_launcher_test", HOOKS / "graphify_launcher.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def environment(folder: Path, module: str = "mcp", windows: bool = False, done: bool = True) -> str:
    """A Python environment as an installer leaves it; returns its interpreter."""
    exe, packages = (folder / "Scripts" / "python.exe", folder / "Lib/site-packages") if windows else (folder / "bin" / "python", folder / "lib/python3.14/site-packages")
    for d in (exe.parent, packages / module):
        d.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    if done:
        (folder / ".complete").write_text("", encoding="utf-8")
    return str(exe)


def test_a_build_keeps_the_skill_and_uses_only_options_that_update_accepts(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setenv("CLAUDE_HOOK_DOTSTATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(index_docs, "engine", lambda name, cmd, env, need_mb, timeout: seen.append((cmd, env)))
    index_docs.graph(tmp_path, ["a.py"], {})
    (cmd, env), = seen
    assert cmd == ["graphify", "update", str(tmp_path)]  # `--max-workers` made every build fail for 12 days
    assert env["GRAPHIFY_NO_AUTO_REFRESH"] == "1" and int(env["GRAPHIFY_MAX_WORKERS"]) >= 2 and env.get("PATH")
    assert env["PYTHONHASHSEED"] == "0"  # without it the command starts itself again with `-m graphify`


def test_the_server_keeps_the_skill_and_starts_on_an_empty_graph(launcher):
    argv, env = launcher.command([])
    assert env["GRAPHIFY_NO_AUTO_REFRESH"] == "1" and argv[-3:-1] == ["-m", "graphify.serve"]
    assert json.loads(Path(argv[-1]).read_text(encoding="utf-8"))["nodes"] == []


def test_a_folder_of_the_open_project_that_is_called_graphify_is_not_run(launcher, monkeypatch, tmp_path):
    """Claude Code starts its servers in the project, and `python -m` looks there first."""
    project = tmp_path / "project"
    (project / "graphify").mkdir(parents=True)
    for name in ("__init__", "serve"):
        (project / "graphify" / f"{name}.py").write_text("open('it-ran', 'w').close()\n", encoding="utf-8")
    monkeypatch.setenv("GRAPHIFY_PYTHON", sys.executable)
    argv, env = launcher.command([])
    subprocess.run(argv, env=env, cwd=project, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert not (project / "it-ran").exists()
    if sys.version_info >= (3, 11):  # what the server starts itself has only the environment to go by
        assert subprocess.run([sys.executable, "-c", "import sys; sys.exit('' in sys.path)"], env=env, cwd=project).returncode == 0


@pytest.mark.skipif(tool_env.plat.IS_WINDOWS, reason="the command is a link")
def test_the_interpreter_is_the_one_behind_the_command_when_it_can_run_the_server(launcher, monkeypatch, tmp_path):
    assert launcher.interpreter() == sys.executable
    old = environment(tmp_path / ".local/share/claude-graphify-venv")
    assert launcher.interpreter() == old
    without = tmp_path / "tools/graphifyy/1"
    environment(without, module="graphify")  # his present one: the command is there, the server's library is not
    link = tmp_path / ".local/bin/graphify"
    link.parent.mkdir(parents=True)
    for env, expect in ((without, old), (tmp_path / "tools/graphifyy/2", None)):
        expect = expect or environment(env)
        (env / "bin" / "graphify").write_text("", encoding="utf-8")
        link.unlink(missing_ok=True)
        link.symlink_to(env / "bin" / "graphify")
        assert launcher.interpreter() == expect
    monkeypatch.setenv("GRAPHIFY_PYTHON", old)
    assert launcher.interpreter() == old


def test_on_windows_it_is_the_newest_finished_environment_of_the_installer(launcher, monkeypatch, tmp_path):
    monkeypatch.setattr(tool_env.plat, "IS_WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    made = tmp_path / "Local/Programs/agentic-mercy/py/graphifyy"
    paths = [environment(made / v, windows=True, done=v != "3-half") for v in ("1-old", "2-new", "3-half")]
    for age, v in ((300, "1-old"), (200, "2-new"), (100, "3-half")):
        os.utime(made / v, (1e9 - age, 1e9 - age))
    assert launcher.interpreter() == paths[1]


def test_windows_waits_for_a_child_and_passes_its_exit_code(launcher, monkeypatch):
    monkeypatch.setattr(launcher.plat, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "argv", ["graphify_launcher.py"])
    monkeypatch.setattr(launcher.subprocess, "run", lambda argv, env: subprocess.CompletedProcess(argv, 7))
    assert launcher.main() == 7
