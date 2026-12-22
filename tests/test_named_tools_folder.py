"""The folder a user names for our programs (`AGENTIC_MERCY_TOOLS_DIR`) can hold everything else they work with.

Seen on 2026-12-22 by reading: with `D:\\Dev` an ordinary pass took their Git and Go off the PATH and deleted old-looking subfolders of `D:\\Dev\\Git`,
and the uninstaller would have deleted the whole folder with its databases.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_deps import script, tar
from winfakes import ENV, FakeRegistry, sha

ROOT = Path(__file__).resolve().parents[1]
OUR_IDS = ("git", "node", "ollama")  # the user has folders of these names, too
# with every name that the installer uses itself
THEIRS = ["git/bin/bash.exe", "git/cmd/git.exe", "git/etc/profile", "git/mingw64/bin/git.exe", "git/usr/bin/sh.exe", "node/3.0.0/node.exe", "node/18/node.exe",
          "node/20/node.exe", "ollama/app/ollama.exe", "ollama/lib/cuda.dll", "ollama/logs/server.log", "go/bin/go.exe", "PostgreSQL/18/data/base/1/2601",
          "MongoDB/data/collection-0.wt", "bin/rg.exe", "bin/git.exe", "cache/build.zip", "npm/global/x.js", "npm-global/eslint.cmd", "py/ruff/mine/x.py",
          "py/ruff/older/x.py", "py/ruff/oldest/x.py", "python/python.exe", "replaced/letter.txt", ".complete", "notes.txt"]
PATHS = ("git/cmd", "go/bin", "node/20", "node", "npm-global", "bin", "python", "python/Scripts", "PostgreSQL/18/bin")


class Windows:
    """The helpers of this system, answering as Windows where the installer asks which system it is."""
    IS_WINDOWS = True

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)


def seen(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): (p.stat().st_mode, p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else b"") for p in folder.rglob("*")}


@pytest.mark.skipif(os.name != "posix", reason="shell scripts stand in for the programs")
@pytest.mark.parametrize("system", ["linux", "windows"])
def test_nothing_foreign_changes_from_the_install_to_the_uninstall(machine, monkeypatch, system):
    import deps
    import places
    import receipt
    import sources
    import uninstall
    import windows
    for i, name in enumerate(THEIRS):
        (machine.named / name).parent.mkdir(parents=True, exist_ok=True)
        (machine.named / name).write_text(f"theirs {i}", encoding="utf-8")
    receipt.add("tool", "node", paths=[str(machine.named / "node/3.0.0/node.exe")])  # an early copy of version 6 put its own there, too: it is left
    before = seen(machine.named)
    entries = [str(machine.named / p) for p in PATHS] + [r"%USERPROFILE%\AppData\Local\Microsoft\WindowsApps"]
    registry, environ = FakeRegistry({(ENV, "Path"): (";".join(entries), "REG_EXPAND_SZ")}), {"USERPROFILE": str(machine.home), "PATH": ""}
    monkeypatch.setattr(windows.winutil, "which", lambda _name: None)
    if system == "windows":
        for module in (deps, places, sources, uninstall):
            monkeypatch.setattr(module, "plat", Windows(module.plat))

    lock = {}
    monkeypatch.setattr(deps, "load_lock", lambda: lock)
    manifest = {"dependencies": [{"id": name, "source": "lock"} for name in OUR_IDS]}

    def release(version: str) -> bytes:
        blob = tar({f"x/{places.exe(name)}": script(version) for name in OUR_IDS})
        lock.update({name: {"version": version, "url": "https://example.invalid/{version}/{file}", "sha256": {places.platform_key(): sha(blob)},
                            "files": {places.platform_key(): "x-{version}.tar.gz"}} for name in OUR_IDS})
        return blob

    said = []
    for version in ("1.0.0", "2.0.0", "3.0.0", "4.0.0"):  # an install and three updates
        blob = release(version)
        for _twice in range(2):
            said += [deps.ensure_one(d, download=lambda _u, dest, blob=blob, **_k: Path(dest).write_bytes(blob)) for d in manifest["dependencies"]]
            windows.environment(registry, environ)
            said += [text for _id, text in deps.tidy(manifest)]
    assert said.count("INSTALLED 1.0.0") == 3 and said.count("UPDATED 3.0.0 -> 4.0.0") == 3 and said.count("PRESENT 4.0.0") == 3
    assert sum("REMOVED old copies" in s for s in said) == 6  # ours are tidied

    now = [e for e in registry.values[(ENV, "Path")][0].split(";") if not e.startswith((str(machine.tools), str(machine.bin)))]
    assert now == entries and {k: v for k, v in seen(machine.named).items() if not k.startswith(machine.tools.name)} == before

    windows.remove_environment(registry, environ)
    for _what, go in uninstall.programs():
        assert go()
    assert not machine.tools.exists() and seen(machine.named) == before
    assert [e for e in registry.values[(ENV, "Path")][0].split(";") if e != str(machine.bin)] == entries


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_what_somebody_else_put_into_our_folder_stays_and_is_named(machine):
    import places
    import receipt
    import uninstall
    program = machine.tools / "ripgrep" / "15" / "rg"
    program.parent.mkdir(parents=True)
    program.write_text("ours", encoding="utf-8")
    receipt.add("tool", "ripgrep", paths=[str(places.point("rg", program))])
    (machine.tools / "replaced").mkdir()
    (machine.tools / "replaced" / "gh").write_text("theirs, and their own command stands there again", encoding="utf-8")
    (machine.tools / "notes.txt").write_text("theirs", encoding="utf-8")
    steps = uninstall.programs()
    for _what, go in steps:
        assert go()
    named = [what for what, _go in steps if what.startswith("stays:")]
    assert len(named) == 2 and all(p in " ".join(named) for p in ("gh", "notes.txt"))
    assert sorted(p.name for p in machine.tools.rglob("*")) == ["gh", "notes.txt", "replaced"] and not (machine.bin / "rg").is_symlink()


def test_a_folder_named_for_the_first_run_only_is_still_found_the_next_day(machine, monkeypatch):
    """Otherwise the daily run brings everything a second time, and the uninstaller leaves the first copy behind."""
    import places
    import receipt
    from lib import tool_env
    places.note_tools_dir()
    monkeypatch.delenv("AGENTIC_MERCY_TOOLS_DIR")
    assert places.tools_dir() == tool_env._windows_tools() == machine.tools
    receipt.drop("place", "tools")  # nobody named one
    assert machine.named not in places.tools_dir().parents and machine.named not in tool_env._windows_tools().parents


@pytest.mark.skipif(os.name != "posix", reason="install.sh")
def test_every_start_of_the_installer_means_the_same_folder(machine, monkeypatch, tmp_path):
    import winpath
    from lib import tool_env
    monkeypatch.setenv("AGENTIC_MERCY_SANDBOX", "0")
    assert tool_env._windows_tools() == winpath.tools_dir() == machine.tools
    monkeypatch.delenv("AGENTIC_MERCY_TOOLS_DIR")
    assert tool_env._windows_tools() == winpath.tools_dir()
    # install.sh finds the Python it brought earlier, and not one of theirs that lies in the same folder
    repo, few = tmp_path / "clone", tmp_path / "few programs"
    (repo / "installer").mkdir(parents=True)
    few.mkdir()
    for name in ("install.sh", "installer/tools.lock.json"):
        (repo / name).write_bytes((ROOT / name).read_bytes())
    for name in ("bash", "dirname", "uname"):
        (few / name).symlink_to(next(p for p in (Path("/usr/bin", name), Path("/bin", name)) if p.exists()))
    for folder, answer in ((machine.named, "theirs"), (machine.tools, "ours")):
        python = folder / "python" / "cpython-3.14-x" / "bin" / "python3.14"
        python.parent.mkdir(parents=True)
        python.write_text(f'#!/bin/sh\n[ "$1" = -c ] || echo {answer} "$2"\n', encoding="utf-8")
        python.chmod(0o755)
    cp = subprocess.run([str(few / "bash"), str(repo / "install.sh"), "--ci"], capture_output=True, text=True,
                        env={"HOME": str(machine.home), "PATH": str(few), "AGENTIC_MERCY_TOOLS_DIR": str(machine.named)}, timeout=60)
    assert cp.stdout == "ours --ci\n", cp.stderr


if str(ROOT / "installer") not in sys.path:
    sys.path.insert(0, str(ROOT / "installer"))
