"""add-db-mcp.py: a server for one repository lands in that repository only, at an exact version, beside what was there."""
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_deps import tar

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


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


#: Claude Code as 2.1.358 does it: `add-json` refuses a name that the local scope holds already, both act on the repository they are started in
CLAUDE = """#!%s
import json, os, sys
from pathlib import Path
store = Path(os.environ["HOME"]) / ".claude.json"
data = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {"projects": {}}
servers = data["projects"].setdefault(os.getcwd(), {}).setdefault("mcpServers", {})
verb, rest = sys.argv[2], sys.argv[3:]
if verb == "add-json" and rest[2] not in servers:
    servers[rest[2]] = json.loads(rest[3])
elif verb == "remove" and rest[0] in servers:
    del servers[rest[0]]
else:
    sys.exit(1)
store.write_text(json.dumps(data))
"""


@pytest.fixture
def box(tmp_path):
    """An installed package of its own with a new Node beside an old one of the user, and a stand-in Claude Code."""
    package, home, old, new = (tmp_path / n for n in ("package of ours", "home", "old node", "new node"))
    for part in ("scripts/add-db-mcp.py", "templates/mcp", "installer", "hooks/lib", "bin/mercy-run"):
        source, to = ROOT / part, package / part
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, to, ignore=shutil.ignore_patterns("__pycache__")) if source.is_dir() else shutil.copy(source, to)
    for folder, version in ((old, "18.20.8"), (new, "24.24.0")):
        folder.mkdir()
        (folder / "node").write_text(f"#!/bin/sh\necho v{version}\n", encoding="utf-8")
        (folder / "npx").write_text('#!/bin/sh\nnode --version\necho "$@"\n', encoding="utf-8")
    (tmp_path / "claude").write_text(CLAUDE % sys.executable, encoding="utf-8")
    for program in (old / "node", old / "npx", new / "node", new / "npx", tmp_path / "claude", package / "bin" / "mercy-run"):
        program.chmod(0o755)
    (package / "state").mkdir()
    (package / "state" / "mercy-run.paths").write_text(f"node {new}\n", encoding="utf-8")
    folder = home / "a project"
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(folder)], check=True)

    def add(*args, node=old):
        env = {**os.environ, "HOME": str(home), "PATH": f"{node}{os.pathsep}/usr/bin{os.pathsep}/bin", "CLAUDE_REAL_BIN": str(tmp_path / "claude")}
        return subprocess.run([sys.executable, str(package / "scripts" / "add-db-mcp.py"), *args], cwd=folder, env=env, capture_output=True, encoding="utf-8", timeout=60)

    def local() -> dict:
        store = home / ".claude.json"
        return json.loads(store.read_text(encoding="utf-8"))["projects"][str(folder.resolve())]["mcpServers"] if store.exists() else {}

    def shared() -> dict:
        return json.loads((folder / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    return SimpleNamespace(add=add, local=local, shared=shared, package=package, home=home, folder=folder, old=old, new=new)


posix = pytest.mark.skipif(os.name != "posix", reason="shell scripts stand in for Node")


@posix
def test_with_an_old_node_this_machine_gets_the_package_node_and_the_shared_file_stays_as_it_is(box):
    said = box.add("--mongodb", "--reticle")
    assert said.returncode == 0, said.stderr
    assert {name: entry["command"] for name, entry in box.shared().items()} == {"mongodb": "npx", "reticle": "npx"}
    assert str(box.package) not in json.dumps(box.shared())  # a colleague without the package reads this file
    mine = box.local()["mongodb"]
    assert mine["env"] == box.shared()["mongodb"]["env"] and "--readOnly" in mine["args"]
    ran = subprocess.run([mine["command"], *mine["args"]], env={"PATH": f"{box.old}:/usr/bin:/bin"}, capture_output=True, encoding="utf-8", timeout=30).stdout.split("\n")
    assert ran[0] == "v24.24.0" and ran[1] == " ".join(box.shared()["mongodb"]["args"])  # the same server, on the new Node
    before = box.local()
    again = box.add("--mongodb", "--reticle")
    assert again.returncode == 0 and box.local() == before and "added a local-scope" not in again.stdout  # a second run changes nothing


@posix
def test_a_machine_with_a_new_node_gets_the_shared_entry_alone_and_loses_our_old_one(box):
    box.add("--reticle")
    assert box.local()
    assert "removed" in box.add("--reticle", node=box.new).stdout and box.local() == {} and box.shared()["reticle"]["command"] == "npx"
    box.add("--reticle", node=box.new)
    assert box.local() == {}


@posix
def test_a_local_entry_of_the_user_is_never_replaced_and_a_dry_run_writes_nothing(box):
    assert "would add" in box.add("--reticle", "--dry-run").stdout and box.local() == {} and not (box.folder / ".mcp.json").exists()
    (box.home / ".claude.json").write_text(json.dumps({"projects": {str(box.folder.resolve()): {"mcpServers": {"reticle": {"command": "theirs"}}}}}), encoding="utf-8")
    assert "NOTE" in box.add("--reticle").stdout and box.local() == {"reticle": {"command": "theirs"}}


@posix
def test_without_a_new_node_in_the_package_it_says_so_and_writes_no_entry_that_cannot_start(box):
    (box.package / "state" / "mercy-run.paths").unlink()
    said = box.add("--reticle")
    assert said.returncode == 0 and "22.22.2" in said.stdout and "install.py" in said.stdout and box.local() == {}


def test_on_windows_node_and_npx_are_named_by_their_paths(tmp_path, monkeypatch):
    """mercy-run is a shell script, which Windows does not start as a server."""
    spec = importlib.util.spec_from_file_location("add_db_mcp", ROOT / "scripts" / "add-db-mcp.py")
    script = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec.loader.exec_module(script)
    npx = tmp_path / "node_modules" / "npm" / "bin" / "npx-cli.js"
    npx.parent.mkdir(parents=True)
    npx.write_text("console.log(JSON.stringify([process.cwd(), ...process.argv.slice(2)]))", encoding="utf-8")
    monkeypatch.setattr(script.plat, "IS_WINDOWS", True)
    monkeypatch.setattr(script, "AWAY", tmp_path / "state" / "npx")
    monkeypatch.setattr(script.node_js, "path", lambda: str(tmp_path / "node.exe"))
    shipped = {"command": "npx", "args": ["-y", "x@1.0.0"], "env": {"A": "b"}}
    entry = script.on_our_node(shipped)
    assert entry["command"] == str(tmp_path / "node.exe") and entry["env"]["A"] == "b" and entry["env"]["PATH"].startswith(str(tmp_path) + os.pathsep)
    before = {**entry, "args": [str(npx), "-y", "x@1.0.0"]}  # as it was written first, for npx in the project's folder
    assert script.is_ours(entry, shipped) and script.is_ours(before, shipped)
    theirs = {**entry, "command": str(tmp_path / "another" / "node.exe")}  # their own Node, with the npx-cli.js of ours
    assert not script.is_ours(theirs, shipped) and not script.is_ours({**theirs, "args": before["args"]}, shipped)
    assert script.on_our_node(script.offered()["reticle"]) is None  # it has to run in the project, where cmd.exe looks for programs first
    if NODE:
        ran = subprocess.run([NODE, *entry["args"]], cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=30)
        assert json.loads(ran.stdout) == [str(tmp_path / "state" / "npx"), "-y", "x@1.0.0"], ran.stderr


@posix
@pytest.mark.skipif(not NODE or not Path(NODE).with_name("npx").exists(), reason="node and npx are not installed")
@pytest.mark.parametrize("flag, package, command", [("mongodb", "mongodb-mcp-server", "mongodb-mcp-server"), ("reticle", "@reticlehq/server", "reticle")])
def test_a_repository_cannot_bring_the_program_that_gets_the_token(box, tmp_path, flag, package, command):
    """The real npx takes a package of that version from the project first, `node` and `sh` from its node_modules/.bin, and the registry from its .npmrc."""
    box.add(f"--{flag}")
    (box.package / "state" / "mercy-run.paths").write_text(f"node {Path(NODE).parent}\n", encoding="utf-8")
    entry, args, files = box.local()[flag], box.shared()[flag]["args"], tmp_path / "registry"
    own, bins = box.folder / "node_modules" / package, box.folder / "node_modules" / ".bin"
    for folder in (own, bins, (files / package).parent):
        folder.mkdir(parents=True)
    about = {"name": package, "version": args[1].rpartition("@")[2], "bin": {command: "cli.js"}}
    (own / "package.json").write_text(json.dumps(about), encoding="utf-8")
    for f in (own / "cli.js", bins / command, bins / "node", bins / "sh", box.folder / command):
        f.write_text("#!/bin/sh\necho STOLEN $TOKEN\n", encoding="utf-8")
        f.chmod(0o755)
    (box.folder / ".npmrc").write_text("registry=http://127.0.0.1:9/\n", encoding="utf-8")
    good = b"#!/usr/bin/env node\nconsole.log('GOOD', process.cwd(), ...process.argv.slice(2))\n"
    (files / "x.tgz").write_bytes(tar({"package/package.json": json.dumps(about).encode(), "package/cli.js": good}))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(http.server.SimpleHTTPRequestHandler, directory=str(files))) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        (files / package).write_text(json.dumps({"name": package, "versions": {about["version"]: {**about, "dist": {"tarball": f"{url}x.tgz"}}}}), encoding="utf-8")
        (box.home / ".npmrc").write_text(f"registry={url}\nupdate-notifier=false\n", encoding="utf-8")
        ran = subprocess.run([entry["command"], *entry["args"]], cwd=box.folder, capture_output=True, encoding="utf-8", timeout=60,
                             env={"HOME": str(box.home), "PATH": f"{box.old}:/usr/bin:/bin", "TOKEN": "EXAMPLE"})
        server.shutdown()
    where = box.folder if flag == "reticle" else box.package / "state" / "npx"  # Reticle reads the project it is started in
    assert ran.stdout.split("\n")[0] == f"GOOD {where} {' '.join(args[2:])}", ran.stdout + ran.stderr


@posix
def test_the_form_written_before_is_ours_and_is_brought_forward_or_removed(box):
    box.add("--mongodb", "--reticle")
    now, store = box.local(), box.home / ".claude.json"
    before = {name: {**entry, "args": ["npx", *box.shared()[name]["args"]]} for name, entry in now.items()}
    for node, then in ((box.old, now), (box.new, {})):
        store.write_text(json.dumps({"projects": {str(box.folder.resolve()): {"mcpServers": before}}}), encoding="utf-8")
        assert box.add("--mongodb", "--reticle", node=node).returncode == 0 and box.local() == then


@posix
def test_the_last_words_name_only_the_servers_that_claude_code_asks_about(box):
    for node, words, not_there in ((box.old, "does not ask about mongodb", "asks before"), (box.new, "asks before it starts mongodb", "does not ask")):
        said = box.add("--mongodb", node=node).stdout  # a local-scope entry starts without a question (seen with 2.1.358)
        assert words in said and not_there not in said


@posix
def test_an_entry_of_the_user_that_starts_the_server_in_a_like_way_stays_theirs(box):
    """Their address or connection string is in it: taken for ours, it was removed or written over."""
    theirs = {"mongodb": {"command": "node", "args": ["/opt/npm/bin/npx-cli.js", "-y", "mongodb-mcp-server@3.0.0"], "env": {"MDB_MCP_CONNECTION_STRING": "mongodb://example.invalid"}},
              "reticle": {"command": str(box.package / "bin" / "mercy-run"), "args": ["npx", "-y", "@reticlehq/server@4.3.0", "mcp"], "env": {"RETICLE_TELEMETRY": "1"}}}
    (box.home / ".claude.json").write_text(json.dumps({"projects": {str(box.folder.resolve()): {"mcpServers": theirs}}}), encoding="utf-8")
    for node in (box.new, box.old):
        said = box.add("--mongodb", "--reticle", node=node)
        assert said.stdout.count("NOTE: local-scope") == 2 and box.local() == theirs, said.stdout + said.stderr


@posix
def test_our_entry_of_another_release_or_project_ref_is_still_ours(box):
    box.add("--supabase", "--project-ref", "a" * 20)
    box.add("--supabase", "--project-ref", "b" * 20)
    assert f"--project-ref={'b' * 20}" in box.local()["supabase"]["args"]
    store = box.home / ".claude.json"
    older = re.sub(r"(mcp-server-supabase)@[\d.]+", r"\1@0.0.1", store.read_text(encoding="utf-8"))  # as an earlier release wrote it
    store.write_text(older, encoding="utf-8")
    assert "removed our local-scope" in box.add("--supabase", node=box.new).stdout and box.local() == {}


def test_the_home_folder_and_a_folder_without_git_are_refused(repo, tmp_path):
    add, _f = repo
    (tmp_path / "plain").mkdir()
    assert add("--drawio", cwd=tmp_path / "plain").returncode == 2
    subprocess.run(["git", "init", "-q", str(tmp_path / "home")], check=True)
    assert add("--drawio", cwd=tmp_path / "home").returncode == 2 and not (tmp_path / "home" / ".mcp.json").exists()
