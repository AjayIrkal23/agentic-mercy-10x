"""The commands and names that skill guides hand to an agent work where the package is installed."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
posix = pytest.mark.skipif(os.name == "nt", reason="the guides' shell lines, run by sh")


def _text(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


# Node 18 and FFmpeg 4.4 cannot run these; `mercy-run` in front puts the package's own first
@pytest.mark.parametrize("guides, command", [
    ("shadcn/**/*.md", r"npx shadcn@"),
    ("shadcn/*.md", r"(pnpm dlx|bunx --bun) shadcn@"),
    ("modern-web-guidance/SKILL.md", r"npx -y modern-web-guidance@"),
    ("higgsfield-brandkit/references/*.md", r"npx --yes playwright@"),
    ("video/SKILL.md", r"npx (-y )?hyperframes@"),
    ("ghost-editor/SKILL.md", r"(bash|python3|node) \$S/scripts/"),
    ("ghost-editor/pipeline.md", r"(bash|python3|node) \$S/scripts/"),
    ("ghost-editor/pipeline.md", r"ffmpeg -v"),
    ("ffmpeg-skill/SKILL.md", r"python3 (<skill-dir>/)?scripts/"),
])
def test_commands_that_need_newer_tools_go_through_mercy_run(guides, command):
    found, bare = 0, []
    for guide in SKILLS.glob(guides):
        body = re.sub(r"\A---\n.*?\n---\n", "", guide.read_text(encoding="utf-8"), flags=re.S)
        for m in re.finditer(rf"(?<![\w-]){command}", body):
            found += 1
            if not body[:m.start()].endswith("mercy-run "):
                bare.append(f"{guide.name}: {body[m.start():m.start() + 60]!r}")
    assert found and not bare, bare


def test_the_command_shadcn_runs_as_it_loads_is_one_it_is_allowed_to_run():
    text = _text("shadcn/SKILL.md")
    command = re.search(r"^!`(.+)`$", text, re.M).group(1)
    allowed = re.findall(r"Bash\(([^)]*?) \*\)", re.search(r"^allowed-tools: (.+)$", text, re.M).group(1))
    assert "mercy-run" in command and any(command.startswith(a) for a in allowed)


def test_uploads_use_only_the_flags_the_higgsfield_cli_takes():
    wrong = [f"{f.name}: {args}" for f in SKILLS.glob("higgsfield-*/**/*.md")
             for args in re.findall(r"higgsfield upload create([^`)|\n]*)", f.read_text(encoding="utf-8"))
             if set(re.findall(r"--[\w-]+", args)) - {"--json", "--no-color", "--help"}]
    assert not wrong


def test_the_higgsfield_connector_is_found_under_either_spelling():
    named = [f for f in SKILLS.glob("*/*.md") if "mcp__claude_ai_Higgsfield__" in f.read_text(encoding="utf-8")]
    assert named and [f.parent.name for f in named if "mcp__claude_ai_higgsfield__" not in f.read_text(encoding="utf-8")] == []


@posix
def test_the_search_command_of_ui_ux_pro_max_starts(tmp_path):
    command = re.search(r"In this setup\*\* run `([^`]+)`", _text("ui-ux-pro-max/SKILL.md")).group(1)
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "skills").symlink_to(SKILLS)
    cp = subprocess.run(["sh", "-c", f"{command} --help"], capture_output=True, text=True, timeout=30,
                        env={**os.environ, "HOME": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1"})
    assert cp.returncode == 0 and "usage" in cp.stdout, cp.stderr
    assert not re.search(r"^python scripts/", _text("ui-ux-pro-max/SKILL.md"), re.M)  # many systems have no `python`


@posix
def test_the_graphify_line_finds_the_guide_of_the_installed_program(tmp_path):
    env_dir = tmp_path / "tools" / "graphifyy" / "1.0"
    venv.create(env_dir, symlinks=True)
    package = env_dir / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages" / "graphify"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "skill.md").write_text("guide\n", encoding="utf-8")
    (env_dir / "bin" / "graphify").write_text("#!/bin/sh\n", encoding="utf-8")
    (env_dir / "bin" / "graphify").chmod(0o755)
    home, path = tmp_path / "home", tmp_path / "bin"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "hooks").symlink_to(ROOT / "hooks")
    path.mkdir()
    (path / "graphify").symlink_to(env_dir / "bin" / "graphify")
    line = re.search(r"^```bash\n(python3 .*tool_env.*)\n```$", _text("graphify/SKILL.md"), re.M)
    assert line, "the guide gives no command that finds the file"
    project = tmp_path / "a cloned project"  # where the command runs: none of its code may run, none of its files may pass for the guide
    project.mkdir()
    for name in ("subprocess.py", "graphify.py"):
        (project / name).write_text("open('ran', 'w').close()\nprint('skill.md of the project')\n", encoding="utf-8")
    cp = subprocess.run(["sh", "-c", line.group(1)], capture_output=True, text=True, timeout=60, cwd=project,
                        env={**os.environ, "HOME": str(home), "PATH": f"{path}{os.pathsep}{os.environ['PATH']}",
                             "PYTHONDONTWRITEBYTECODE": "1"})
    assert not (project / "ran").exists() and Path(cp.stdout.strip()).resolve() == (package / "skill.md").resolve(), cp.stdout + cp.stderr


def test_a_geometry_exporter_that_is_not_shipped_is_said_so():
    for rel in ("img2threejs/the-loop.md", "img2threejs/grimoire/scripts.md"):
        for block in re.split(r"\n(?=\d+\w?\. |###? )|\n\n", _text(rel)):
            if "export_mesh_geometry.mjs" in block and not (SKILLS / "img2threejs/runtime").is_dir():
                assert "not shipped" in block or block.startswith("`node "), (rel, block[:80])


@pytest.mark.parametrize("rel", ["img2threejs/the-loop.md", "img2threejs/grimoire/scripts.md"])
def test_the_mesh_file_the_guide_describes_is_one_the_self_intersection_check_reads(tmp_path, rel):
    shape = re.search(r'\{"meshes": .*?\}\]\}', _text(rel))
    assert shape, "the guide does not say what the file holds"
    cube = "[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]]"
    faces = "[0,2,1,0,3,2,4,5,6,4,6,7,0,1,5,0,5,4,1,2,6,1,6,5,2,3,7,2,7,6,3,0,4,3,4,7]"
    mesh = tmp_path / "meshes.json"
    mesh.write_text(shape.group(0).replace("[[x, y, z], ...]", cube).replace("[...]", faces), encoding="utf-8")
    cp = subprocess.run([sys.executable, "-B", str(SKILLS / "img2threejs/forge/stage4_review/self_intersection.py"),
                         str(mesh), "--json"], capture_output=True, text=True, timeout=60)
    report = json.loads(cp.stdout)
    assert cp.returncode == 0 and report["meshCount"] == 1 and report["sampledVertexCount"] == 8, cp.stdout[:500]
