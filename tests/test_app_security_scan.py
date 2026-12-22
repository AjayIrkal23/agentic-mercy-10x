"""The scan of a whole app: its `python3` for Windows really is one, and the command of the skill switches on what the installer brings."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
import winutil  # noqa: E402

SKILL = ROOT / "skills" / "app-security-scan"
# on Windows Git's own: the `bash` that is found first there starts WSL
BASH = winutil.git_bash(shutil.which("git"), [os.environ.get(winutil.GIT_BASH_VAR)]) if os.name == "nt" else shutil.which("bash")


def _python3(folder: Path, *programs: str) -> subprocess.CompletedProcess:
    """Runs `python3 -c ...` as the scanner does, with our folder first and only these programs behind it. `stub`: what Windows puts there."""
    folder.mkdir()
    real = Path(sys.executable).as_posix()
    for name in programs:
        name, _, stub = name.partition(":")
        text = "echo 'Python was not found; run without arguments to install from the Microsoft Store' >&2; exit 49" if stub else f'exec "{real}" "$@"'
        (folder / name).write_text(f"#!/bin/sh\n{text}\n", encoding="utf-8", newline="\n")
        (folder / name).chmod(0o755)
    script = ('here() { cygpath -u "$1" 2>/dev/null || echo "$1"; }; PATH="$(here "$1"):$(here "$2")"; export PATH; '
              'python3 -c "import sys; print(sys.argv[1:])" "two words" x')
    return subprocess.run([str(BASH), "-c", script, "bash", str(SKILL / "windows"), str(folder)], capture_output=True, text=True, encoding="utf-8", timeout=60)


@pytest.mark.skipif(not BASH, reason="no bash")
@pytest.mark.parametrize("programs", [("python",), ("python:stub", "python3:stub", "py")])
def test_python3_is_the_python_that_works_and_never_the_store(tmp_path, programs):
    cp = _python3(tmp_path / "bin", *programs)
    assert cp.returncode == 0 and cp.stdout.strip() == "['two words', 'x']", cp.stderr


@pytest.mark.skipif(not BASH, reason="no bash")
def test_without_any_python_it_fails_and_says_why(tmp_path):
    cp = _python3(tmp_path / "bin", "python:stub", "python3:stub")
    assert cp.returncode == 127 and "Python 3.9" in cp.stderr


def test_the_command_switches_on_exactly_the_plugin_that_the_installer_brings_switched_off():
    command = re.search(r"```bash\n(.*?)```", (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.S).group(1)
    on = json.loads(re.search(r"--settings '(.*?)'", command, re.S).group(1))["enabledPlugins"]
    off = {p["id"] for p in json.loads((ROOT / "installer" / "manifest.json").read_text(encoding="utf-8"))["plugins"]["install"] if p.get("enabled") is False}
    assert set(on) == off and all(on.values())
