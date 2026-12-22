"""sources.py: how each kind of dependency gets onto the machine: a locked download, a Python environment, npm packages, a Go
module, and the four programs that are special (Node, Claude Code, ollama, Git for Windows).

Every function installs exactly what the lock says into a version folder of its own, marks the folder complete last, and
returns the commands it made. A failure is an exception; ``deps.ensure_one`` turns it into a row. Pure standard library.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable

import deps
import places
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


def _install_lock(dep: dict, run: Callable, download: Callable) -> list[Path]:
    folder = places.tools_dir() / dep["id"] / deps.wanted(dep)
    if not places.complete(folder):
        archive = fetch_archive(dep["id"], _cache(), download)
        unpack.take(archive, deps.bins(dep), places.fresh(folder))
        places.finish(folder)
        winutil.drop(archive)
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
