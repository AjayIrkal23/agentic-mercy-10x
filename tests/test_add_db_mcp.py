"""add-db-mcp.py: a server for one repository lands in that repository only, at an exact version, beside what was there."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "home" / "a project"
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    env = {**os.environ, "HOME": str(tmp_path / "home"), "USERPROFILE": str(tmp_path / "home")}

    def add(*args, cwd=folder):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "add-db-mcp.py"), *args], cwd=cwd, env=env,
                              capture_output=True, encoding="utf-8", timeout=60)
    folder_file = folder / ".mcp.json"
    return add, folder_file


def test_reticle_and_drawio_come_only_when_named_and_keep_the_neighbours(repo):
    add, f = repo
    assert add().returncode == 1 and not f.exists()
    f.write_text(json.dumps({"mcpServers": {"theirs": {"command": "x"}}}), encoding="utf-8")
    assert add("--drawio", "--reticle", "--dry-run").returncode == 0 and "drawio" not in f.read_text(encoding="utf-8")
    assert add("--drawio", "--reticle").returncode == 0
    servers = json.loads(f.read_text(encoding="utf-8"))["mcpServers"]
    assert set(servers) == {"theirs", "drawio", "reticle"} and servers["theirs"] == {"command": "x"}
    assert all(re.search(r"@\d+\.\d+\.\d+( |$)", " ".join(servers[n]["args"])) for n in ("drawio", "reticle"))


def test_a_database_is_found_by_its_driver_and_read_only(repo):
    add, f = repo
    (f.parent / "package.json").write_text('{"dependencies": {"mongoose": "9.0.0"}}', encoding="utf-8")
    said = add()
    servers = json.loads(f.read_text(encoding="utf-8"))["mcpServers"]
    assert set(servers) == {"mongodb"} and "--readOnly" in servers["mongodb"]["args"]
    assert servers["mongodb"]["env"]["MDB_MCP_CONNECTION_STRING"] == "${MDB_MCP_CONNECTION_STRING}" and "MDB_MCP_CONNECTION_STRING" in said.stdout


def test_the_home_folder_and_a_folder_without_git_are_refused(repo, tmp_path):
    add, _f = repo
    (tmp_path / "plain").mkdir()
    assert add("--drawio", cwd=tmp_path / "plain").returncode == 2
    subprocess.run(["git", "init", "-q", str(tmp_path / "home")], check=True)
    assert add("--drawio", cwd=tmp_path / "home").returncode == 2 and not (tmp_path / "home" / ".mcp.json").exists()
