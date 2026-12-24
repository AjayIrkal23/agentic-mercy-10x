"""sources.py: how each kind of dependency gets onto the machine: a locked download, a Python environment, npm packages, a Go
module, and the four programs that are special (Node, Claude Code, ollama, Git for Windows). And what only skills and hooks use:
our copy beside one of the user that is too old for them, the note bin/mercy-run reads, the engine of the design check.

Every function of ``KINDS`` installs exactly what the lock says into a version folder of its own, marks the folder complete last,
and returns the commands it made. A failure is an exception; ``deps.ensure_one`` turns it into a row. Pure standard library.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

import deps
import places
import probe
import receipt
import unpack
import winutil
from lib import platform as plat  # deps put hooks/ on sys.path
from safe_fetch import download as _download

_HERE = Path(__file__).resolve().parent


def fetch_archive(tool_id: str, folder: Path, download: Callable = _download) -> Path:
    tool = deps.load_lock()[tool_id]
    key = places.platform_key()
    name = tool["files"][key].format(version=tool["version"])
    dest = folder / Path(name).name
    folder.mkdir(parents=True, exist_ok=True)
    url = tool["url"].format(version=tool["version"], file=name)
    for left in (2, 1, 0):  # a download server that does not answer is common enough; a wrong hash is never tried again
        if winutil.sha256_ok(dest, tool["sha256"][key]):  # also a verified archive of an interrupted run
            return dest
        try:
            download(url, dest, timeout=30, sha256=tool["sha256"][key], require_hash=True)
        except OSError as exc:
            if not left or "checksum" in str(exc) or getattr(exc, "code", 0) in (403, 404):
                raise
            time.sleep(3)
    return dest


def _cache() -> Path:
    return places.tools_dir() / "cache"  # on disk: /tmp may be memory, and some archives are large


def _unpack_lock(dep: dict, download: Callable) -> Path:
    """The locked build in its version folder, not yet a command."""
    folder = places.tools_dir() / dep["id"] / deps.wanted(dep)
    if not places.complete(folder):
        archive = fetch_archive(dep["id"], _cache(), download)
        unpack.take(archive, deps.bins(dep), places.fresh(folder))
        places.finish(folder)
        winutil.drop(archive)
    return folder


def _install_lock(dep: dict, run: Callable, download: Callable) -> list[Path]:
    folder = _unpack_lock(dep, download)
    return [places.point(b, folder / places.exe(b)) for b in deps.bins(dep)]


def _install_node(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import node_js  # noqa: PLC0415
    return node_js.install(dep, run, download)


def _install_pypi(dep: dict, run: Callable, download: Callable) -> list[Path]:
    folder = places.tools_dir() / "py" / dep["id"] / deps.wanted(dep)
    scripts = folder / ("Scripts" if plat.IS_WINDOWS else "bin")
    if not places.complete(folder):
        places.fresh(folder).rmdir()  # uv makes the folder
        _must(run(["uv", "venv", "--quiet", "--python", dep.get("python", deps.PYTHON), str(folder)], timeout=600), "uv venv")
        _must(run(["uv", "pip", "sync", "--quiet", "--require-hashes", "--python", str(scripts / places.exe("python")),
                   str(_HERE / "python" / f"{dep['id']}.txt")], timeout=1800), "uv pip sync")
        places.finish(folder)
    return [places.point(b, scripts / places.exe(b)) for b in deps.bins(dep)]


def _install_npm(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import node_js  # noqa: PLC0415
    folder, node = deps.npm_folder(), node_js.path()
    if not places.complete(folder):
        places.fresh(folder)
        for name in ("package.json", "package-lock.json"):
            (folder / name).write_bytes((_HERE / "node" / name).read_bytes())
        _must(run([*node_js.npm(), "ci", "--ignore-scripts", "--omit=dev", "--no-audit", "--no-fund", "--prefix", str(folder)],
                  timeout=1800, cwd=folder), "npm ci")
        for script in dep.get("scripts", []):  # packages whose own install step fetches their program
            _must(run([node, str(folder / "node_modules" / script)], timeout=600,
                      cwd=(folder / "node_modules" / script).parent), script)
        places.finish(folder)
    return [places.point(name, folder / "node_modules" / entry, node) for name, entry in dep["commands"].items() if deps.our_command(name)]


def _install_go(dep: dict, run: Callable, download: Callable) -> list[Path]:
    folder = places.tools_dir() / dep["id"] / dep["version"]
    if not places.complete(folder):
        places.fresh(folder)
        env = {**os.environ, "GOBIN": str(folder)}
        _must(run([places.which("go") or "go", "install", f"{dep['module']}@v{dep['version']}"], timeout=1800, env=env),
              "go install")
        places.finish(folder)
    return [places.point(b, folder / places.exe(b)) for b in deps.bins(dep)]


def _install_claude(dep: dict, run: Callable, download: Callable) -> list[Path]:
    """Claude Code keeps itself current; we only lift a copy that is older than the package needs."""
    import claude_code  # noqa: PLC0415
    return claude_code.install(dep, run, download)


def _install_ollama(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import ollama_setup  # noqa: PLC0415
    return ollama_setup.install(dep, run, download)


def _install_git(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import windows  # noqa: PLC0415  (systems: windows only)
    return windows.install_git(dep, run, download)


def _must(cp, what: str) -> None:
    if cp.returncode != 0:
        tail = ((cp.stderr or cp.stdout or "").strip().splitlines() or [""])[-1][:120]
        raise OSError(f"{what} rc={cp.returncode} {tail}".strip())


KINDS: dict[str, Callable] = {"lock": _install_lock, "pypi": _install_pypi, "npm": _install_npm, "go": _install_go,
                              "node": _install_node, "claude": _install_claude, "ollama": _install_ollama,
                              "git": _install_git}


def too_old(dep: dict, found: deps.Found) -> bool:
    """A copy that stays the user's command, and that the skills refuse: below ``skill_min``."""
    return bool(dep.get("skill_min") and found.path and not found.ours and found.version) and deps.numbers(found.version) < deps.numbers(dep["skill_min"])


def kept(dep: dict, found: deps.Found, dry: bool, run: Callable, download: Callable) -> str:
    """The row of a copy of the user that stays. When the skills refuse it, the locked build is unpacked beside it, on no PATH: only bin/mercy-run
    starts it. ``deps.tidy`` keeps it as the wanted version, and the uninstaller removes the folder of the dependency."""
    yours = f"yours: {found.version or 'unknown version'}"
    if not too_old(dep, found):
        return f"KEPT ({yours})"
    if why := deps.no_build(dep):
        return f"MISSING(the skills need {dep['skill_min']} or newer, {yours}; {why})"
    version = deps.wanted(dep)
    folder = places.tools_dir() / dep["id"] / version
    program = str(folder / places.exe(deps.bins(dep)[0]))
    broken = places.complete(folder) and probe.dead(dep, program, run)
    if places.complete(folder) and not broken:
        return f"KEPT ({yours}; ours {version} beside it for the skills)"
    if dry:
        return f"WOULD-ADD {version} for the skills beside yours ({found.version})"
    try:
        if broken:
            (folder / places.COMPLETE).unlink()
        _unpack_lock(dep, download)
        receipt.add("tool", dep["id"], version=version, folder=version)
        if why := probe.dead(dep, program, run):
            return f"WARN(installed, but it does not start: {why[:160]})"
        return f"KEPT ({yours}; ours {version} installed beside it for the skills)"
    except Exception as exc:  # noqa: BLE001 - as in deps.ensure_one: a row, not a crash
        return f"WARN({type(exc).__name__}: {str(exc)[:160]})"


def note_file() -> Path:
    return plat.claude_dir() / "state" / "mercy-run.paths"


def noted() -> dict[str, str]:
    """What bin/mercy-run looks at: program -> folder."""
    try:
        return dict(line.removeprefix("?").split(" ", 1) for line in note_file().read_text(encoding="utf-8").splitlines() if line[:1] != "=")
    except (OSError, ValueError):
        return {}


def _alone(node: Path) -> Path:
    """The user's node, npm and npx in a folder with nothing else: beside theirs can lie a python3 and an old ffmpeg (/usr/bin, /opt/homebrew/bin), which
    would win over an active virtualenv and over ours. The uninstaller removes it with bin/."""
    (folder := places.tools_dir() / "bin" / "for-skills").mkdir(parents=True, exist_ok=True)
    if plat.IS_WINDOWS:  # links need special rights there, and npm's own scripts look for npm beside themselves
        places._point_windows(folder, "node", node)
        for name in ("npm", "npx"):
            script = node.parent / "node_modules" / "npm" / "bin" / f"{name}-cli.js"
            (folder / name).write_text(f'#!/bin/sh\nexec {shlex.quote(node.as_posix())} {shlex.quote(script.as_posix())} "$@"\n', encoding="utf-8", newline="\n")
            (folder / f"{name}.cmd").write_text(places.starter(name, script, str(node))[1], encoding="utf-8", newline="")
    else:
        for name in ("node", "npm", "npx"):  # node resolves a link to a script, so npx finds its npm
            (part := folder / f".{name}.new").unlink(missing_ok=True)
            part.symlink_to(node.with_name(name))
            os.replace(part, folder / name)
    return folder


def note_for_skills(run: Callable = plat.run) -> None:
    """One ``<program> <folder>`` line for each program the skills must not just take from the PATH: the Node our tools run on, and our FFmpeg unless
    the user's is new enough. A folder that could not be filled is noted all the same, so that mercy-run says so and never starts an old program;
    after a raised version that did not load, our folder of the last pass stays. `?`: the user's own, which may go; `=`: what mercy-run shows of it."""
    import node_js  # noqa: PLC0415
    have, folders = {d["id"]: d for d in deps.load_manifest()["dependencies"]}, {}
    if "node" in have:
        node = Path(node_js.path())
        folders["node"] = (node.resolve() if places.ours(node) or places.ours(node.parent) else node).parent  # the second: a pass inside mercy-run
    if (dep := have.get("ffmpeg")) and not deps.not_here(dep) and not deps.no_build(dep):
        found = deps.find(dep, run)
        if found.ours:
            folders["ffmpeg"] = Path(found.path).resolve().parent
        elif not found.path or too_old(dep, found):
            folders["ffmpeg"] = places.tools_dir() / dep["id"] / deps.wanted(dep)
    before = noted()
    for name, folder in folders.items():
        if not (folder / places.exe(name)).is_file() and (old := before.get(name)) and places.ours(old):
            folders[name] = old
    (note := note_file()).parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{'' if places.ours(folder) else '?'}{name} {folder}\n" for name, folder in folders.items()]
    if "node" in folders and not places.ours(folders["node"]):
        lines.insert(0, f"= {_alone(folders['node'] / places.exe('node'))}\n")
    (part := note.with_name(f".{note.name}.new")).write_text("".join(lines), encoding="utf-8", newline="\n")  # sh reads it
    plat.replace_file(part, note)


def design_engine() -> int:
    """The engine of the skill impeccable, fetched by the skill's own launcher, which checks its hash. hooks/ui-quality-autorun.py only uses one
    that is already there, so after an install or an upgrade the check was off without a word."""
    from lib import impeccable_engine  # noqa: PLC0415
    skill = plat.claude_dir() / "skills" / "impeccable"
    if impeccable_engine.cached_binary(skill):
        return 0
    launcher = skill / "scripts" / ("impeccable.cmd" if plat.IS_WINDOWS else "impeccable")
    command = [str(launcher), "engine-probe"] if plat.IS_WINDOWS else ["sh", str(launcher), "engine-probe"]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", check=False)
    if impeccable_engine.cached_binary(skill):
        return 0
    why = [line for line in done.stderr.splitlines() if line.startswith("impeccable:")]
    print(why[0] if why else "the launcher started another copy; the design check needs the one in ~/.impeccable/bin", file=sys.stderr)
    return done.returncode or 1


if __name__ == "__main__":
    places.leave_project()
    raise SystemExit(design_engine())
