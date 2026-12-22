"""node_js.py: our npm tools get a Node that is new enough, and nobody's own `node` changes.

Before 2026-12-22 a terminal of somebody with nvm and Node 20 started ours after the install, `nvm use` changed nothing, and the `prefix` we wrote into
`~/.npmrc` made nvm refuse to work. A session without nvm on its PATH did the same to a machine whose Node was new enough.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest
from test_deps import tar
from winfakes import sha

pytestmark = pytest.mark.skipif(os.name != "posix", reason="shell scripts stand in for Node")
VERSION = "24.24.0"


def node(version: str) -> bytes:
    """A program that says which Node it is and what it was asked to run."""
    return f'#!/bin/sh\n[ "$1" = --version ] && echo v{version} || echo {version} "$@"\n'.encode()


@pytest.fixture
def world(machine, monkeypatch):
    import deps
    import node_js
    import places
    npm = "node/lib/node_modules/npm/bin/"
    blob = tar({"node/bin/node": node(VERSION), npm + "npm-cli.js": b"npm", npm + "npx-cli.js": b"npx"})
    lock = {"node": {"version": VERSION, "url": "https://example.invalid/{file}", "sha256": {places.platform_key(): sha(blob)},
                     "files": {places.platform_key(): "node.tar.gz"}}}
    monkeypatch.setattr(deps, "load_lock", lambda: lock)
    monkeypatch.setattr(node_js, "KEPT", [k for k in node_js.KEPT if k.startswith("~")])  # not what this computer has
    dep = next(d for d in deps.load_manifest()["dependencies"] if d["id"] == "node")
    machine.downloads = []

    def download(url, dest, **_kw):
        machine.downloads.append(url)
        Path(dest).write_bytes(blob)
    machine.ensure = lambda **kw: deps.ensure_one(dep, download=download, **kw)

    def have(where: str, version: str, on_path: bool = True) -> Path:
        program = machine.home / where
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_bytes(node(version))
        program.chmod(0o755)
        if on_path:  # behind ours, as our block in the shell's start file puts it
            monkeypatch.setenv("PATH", f"{os.environ['PATH']}{os.pathsep}{program.parent}")
        return program
    machine.have = have
    machine.says = lambda *command: subprocess.run(command, capture_output=True, text=True).stdout.strip()
    return machine


def test_a_machine_without_node_gets_the_commands_and_keeps_its_npm_settings(world):
    (world.home / ".npmrc").write_text("registry=x\n", encoding="utf-8")
    assert world.ensure() == f"INSTALLED {VERSION}" and world.ensure() == f"PRESENT {VERSION}" and len(world.downloads) == 1
    assert world.says("node", "--version") == f"v{VERSION}"
    said = world.says("npm", "install", "a b")
    assert said.startswith(VERSION) and said.endswith("npm-cli.js install a b") and "npx-cli.js" in world.says("npx")
    assert (world.home / ".npmrc").read_text(encoding="utf-8") == "registry=x\n"
    assert "prefix=${HOME}/.local\n" == next(world.tools.rglob("npmrc")).read_text(encoding="utf-8")


@pytest.mark.parametrize("on_path", [True, False])
def test_an_older_node_of_the_user_stays_their_node(world, on_path):
    import mcps
    theirs = world.have(".nvm/versions/node/v20.11.0/bin/node", "20.11.0", on_path)
    assert world.ensure() == f"INSTALLED {VERSION}"
    assert not [n for n in ("node", "npm", "npx") if os.path.lexists(world.bin / n)] and not (world.home / ".npmrc").exists()
    ours = mcps.tokens()["NODE"]
    assert world.says(ours, "x.js") == f"{VERSION} x.js" and theirs.read_bytes() == node("20.11.0")
    assert world.ensure() == f"PRESENT {VERSION}" and len(world.downloads) == 1


@pytest.mark.parametrize("on_path", [True, False])
@pytest.mark.parametrize("where", [".nvm/versions/node/v22.22.2/bin/node", ".local/share/fnm/node-versions/v22.22.2/installation/bin/node"])
def test_a_node_that_is_new_enough_is_used_and_nothing_is_downloaded(world, where, on_path):
    """A session that a service started does not see nvm; ours must not take its place then."""
    import node_js
    world.have(".nvm/versions/node/v18.0.0/bin/node", "18.0.0", False)
    theirs = world.have(where, "22.22.2", on_path)
    assert world.ensure() == "KEPT (yours: 22.22.2)" and not world.downloads and not list(world.bin.iterdir())
    assert node_js.path() == str(theirs)


def test_ours_steps_back_when_the_user_installs_one(world):
    world.ensure()
    world.have(".nvm/versions/node/v24.30.0/bin/node", "24.30.0")
    assert world.ensure() == f"PRESENT {VERSION}" and not list(world.bin.iterdir())
    assert world.says("node", "--version") == "v24.30.0"


def test_a_path_that_dies_or_changes_its_version_is_not_written_down(world):
    import node_js
    real = world.have(".local/share/fnm/node-versions/v24.1.0/installation/bin/node", "24.1.0", False)
    shell = world.home / "run" / "fnm_multishells" / "12_34"  # fnm: a folder of one shell
    shell.parent.mkdir(parents=True)
    shell.symlink_to(real.parents[1])
    os.environ["PATH"] = f"{shell / 'bin'}"
    assert node_js.path() == str(real)
    os.environ["PATH"] = str(world.have(".volta/bin/node", "24.2.0", False).parent)  # volta: another version in every project
    assert node_js.path() == str(real)


def test_an_npm_tool_runs_on_the_right_node_and_outlives_it(world, monkeypatch):
    import deps
    from winfakes import Runs
    theirs = world.have(".nvm/versions/node/v24.18.0/bin/node", "24.18.0", False)
    world.have("old/node", "18.0.0")
    dep = {"id": "npm-tools", "source": "npm", "commands": {"pyright": "pyright/index.js"}}

    def npm_ci(argv):
        if "ci" in argv:
            script = deps.npm_folder() / "node_modules" / "pyright" / "index.js"
            script.parent.mkdir(parents=True)
            script.write_text("", encoding="utf-8")
    assert deps.ensure_one(dep, run=Runs(effect=npm_ci)).startswith("INSTALLED") and deps.ensure_one(dep, run=Runs()) == "PRESENT"
    assert world.says("pyright", "--stdio", "a b").split(" ", 1)[0] == "24.18.0" and world.says("pyright", "a b").endswith("index.js a b")
    theirs.unlink()  # nvm uninstall
    assert world.says("pyright", "x").startswith("18.0.0 ")
    world.ensure()  # and the next pass puts it right
    assert deps.ensure_one(dep, run=Runs()).startswith("INSTALLED") and world.says("pyright", "x").startswith(f"{VERSION} ")


def test_the_floor_is_what_our_packages_ask_for():
    """`min` in the manifest against `engines` in the lock file, so that a raised package cannot be forgotten."""
    import deps
    here = Path(deps.__file__).parent
    packages = json.loads((here / "node" / "package-lock.json").read_text(encoding="utf-8"))["packages"].values()
    asked = [p["engines"]["node"] for p in packages if isinstance(p.get("engines"), dict) and "node" in p["engines"]]
    floor = max(deps.numbers(a.rpartition(">=")[2]) for a in asked)
    assert deps.numbers(next(d for d in deps.load_manifest()["dependencies"] if d["id"] == "node")["min"]) >= floor
