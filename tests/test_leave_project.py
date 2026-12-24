"""The installer, the doctor and the daily run start no program in the folder they were started in. That folder may be a project of somebody else, and programs
read settings there: `ast-grep --version` loaded a library that the project's `sgconfig.yml` named."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "installer"


@pytest.mark.skipif(os.name == "nt", reason="the stand-ins are shell scripts")
def test_programs_are_asked_for_their_version_outside_of_the_project(tmp_path):
    home, project, programs, log = tmp_path / "home", tmp_path / "home/app", tmp_path / "programs", tmp_path / "log"
    for d in (project, programs):
        d.mkdir(parents=True)
    for dep in json.loads((INSTALLER / "manifest.json").read_text(encoding="utf-8"))["dependencies"]:
        for name in dep.get("bins") or [dep.get("bin") or dep["id"]]:
            (programs / name).write_text(f"#!/bin/sh\necho \"{name} $PWD\" >> '{log}'\necho 0.0.1\n")
            (programs / name).chmod(0o755)
    done = subprocess.run([sys.executable, str(INSTALLER / "deps.py")], cwd=project, capture_output=True, text=True, timeout=60,
                          env={"PATH": f"{programs}:/usr/bin:/bin", "HOME": str(home), "OLLAMA_HOST": "http://127.0.0.1:9"})
    assert done.returncode == 0, done.stderr
    started = [line.split(" ", 1) for line in log.read_text(encoding="utf-8").splitlines()]
    assert "ast-grep" in {name for name, _ in started}
    assert {folder for _, folder in started} == {str(home)}


#: entries that start no program that reads settings in its folder, with the reason
_STAYS = {"render.py": "starts nothing, and takes paths", "detect.py": "says what is there", "unpack.py": "the installer starts it", "oomguard_setup.py": "systemctl and loginctl",
          "doctor_oomguard.py": "systemctl",
          "excalidraw_run.py": "the whiteboard's command line reads and writes files where it is called; env() sets what a .env there could change"}


def test_every_entry_leaves_the_project_first():
    entries = [ROOT / "install.py", ROOT / "check.py", *(f for f in sorted(INSTALLER.glob("*.py")) if '__name__ == "__main__"' in f.read_text(encoding="utf-8"))]
    late = [f.name for f in entries if f.name not in _STAYS
            and not re.search(r'(?:__name__ == "__main__":\n(?:    import places[^\n]*\n)?|import places[^\n]*\n\n)\s*places\.leave_project\(\)', f.read_text(encoding="utf-8"))]
    assert len(entries) > 8 and not late, f"these start programs in the folder they were called from: {late}"


def test_a_home_folder_that_is_not_there_yet_is_no_error(tmp_path):
    code = "import sys, os; sys.path.insert(0, sys.argv[1]); import places; places.leave_project(); print(os.getcwd())"
    done = subprocess.run([sys.executable, "-c", code, str(INSTALLER)], cwd=tmp_path, capture_output=True, text=True,
                          env={**os.environ, "HOME": str(tmp_path / "gone"), "USERPROFILE": str(tmp_path / "gone")})
    assert Path(done.stdout.strip()) == INSTALLER, done.stderr
