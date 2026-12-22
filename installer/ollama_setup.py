#!/usr/bin/env python3
"""ollama_setup.py: the small local models behind the code index (search by meaning, one-line summaries).

``OLLAMA_HOST`` naming another computer (``settings.user.json`` ``env``) means: no program, no server and no model weights
here; missing models are pulled over there. Otherwise the locked release goes into the tools folder, one background
service starts it (systemd user unit, LaunchAgent, or the Windows Run key), and the models are pulled. A server that
already answers is used as it is, whoever started it. Everything is a row; without ollama only these two features are
off. Pure standard library.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Callable, Iterator

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import places  # noqa: E402
import receipt  # noqa: E402
import safe_fetch  # noqa: E402
import winutil  # noqa: E402

UNIT = """[Unit]
Description=ollama (user-space, agentic-mercy)

[Service]
ExecStart="{exe}" serve
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
"""
NEED_GB = 5  # the archive and its contents side by side


def remote() -> bool:
    return not plat.is_loopback_url(plat.ollama_url())


def probe(timeout: float = 3) -> set[str] | None:
    """Names of the models the server has, or None when none answers."""
    try:
        return {m.get("name", "") for m in json.loads(safe_fetch.fetch(plat.ollama_url() + "/api/tags", timeout)).get("models", [])}
    except Exception:  # noqa: BLE001
        return None


def has(model: str, have: set[str]) -> bool:
    return model in have if ":" in model else model in {n.split(":")[0] for n in have}


def install(dep: dict, run: Callable, download: Callable) -> list[Path]:
    """The release into its version folder (called by ``deps``); the service follows in ``setup``."""
    import deps  # noqa: PLC0415
    import sources  # noqa: PLC0415
    folder = places.tools_dir() / "ollama" / deps.wanted(dep)
    if not places.complete(folder):
        free = winutil.free_bytes(places.tools_dir())
        if free < NEED_GB << 30:
            raise OSError(f"needs {NEED_GB} GB free, there are {free >> 30}")
        archive = sources.fetch_archive("ollama", places.tools_dir() / "cache", download)
        import unpack  # noqa: PLC0415
        unpack.tree(archive, places.fresh(folder), strip=0)
        places.finish(folder)
        winutil.drop(archive)
    if plat.IS_WINDOWS:  # its libraries lie beside the .exe: a copy elsewhere would not start
        import windows  # noqa: PLC0415
        windows.autostart_ollama(folder / "ollama.exe")
        return [_shim(folder / "ollama.exe")]
    exe = next(p for p in (folder / "bin" / "ollama", folder / "ollama") if p.is_file())
    return [places.point("ollama", exe)]


def _shim(exe: Path) -> Path:
    out = places.bin_dir() / "ollama.cmd"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f'@"{exe}" %*\r\n', encoding="utf-8", newline="")
    return out


def _systemd(exe: Path, run: Callable, up: bool) -> bool | None:
    """Our user unit. None: no user manager here, or it could not start it. False: the user wrote a unit of their own or
    switched ours off, so nothing may start it. ``up``: a server answers already."""
    unit = Path.home() / ".config" / "systemd" / "user" / "ollama.service"
    wanted = UNIT.format(exe=exe)
    old = unit.read_text(encoding="utf-8", errors="replace") if unit.exists() else ""
    if up and (old == wanted or "agentic-mercy" not in old):
        return True
    if not places.which("systemctl") or run(["systemctl", "--user", "show-environment"], timeout=15).returncode != 0:
        return True if up else None
    if old and "agentic-mercy" not in old:
        return False
    if old != wanted:
        plat.atomic_write(unit, wanted)
        receipt.add("unit", str(unit))
        run(["systemctl", "--user", "daemon-reload"], timeout=30)
    if not old:
        return run(["systemctl", "--user", "enable", "--now", "ollama"], timeout=60).returncode == 0 or None
    if (run(["systemctl", "--user", "is-enabled", "ollama"], timeout=15).stdout or "").strip() != "enabled":
        return False
    return run(["systemctl", "--user", "restart", "ollama"], timeout=60).returncode == 0 or None


def _program(exe: str) -> str:
    """Behind our small ``ollama.cmd`` on Windows stands the real program."""
    folder = places.tools_dir() / "ollama" / receipt.version_of("ollama")
    return str(folder / "ollama.exe") if exe.lower().endswith(".cmd") and (folder / "ollama.exe").is_file() else exe


def ensure_server(run: Callable = plat.run, wait_s: int = 60, sleep: Callable = time.sleep) -> bool:
    """One that answers stays. Only a service of ours that still names an older copy of the program is brought forward."""
    up, exe = probe() is not None, places.which("ollama")
    if not exe:
        return up
    started = True if up else None
    if places.ours(exe) and places.os_name() == "linux":
        started = _systemd(Path(exe).resolve(), run, up)
    elif places.ours(exe) and places.os_name() == "darwin":
        import macos  # noqa: PLC0415
        started = macos.start_ollama(Path(exe).resolve(), run, up=up)
    if started is False:
        return up
    if started is None:
        plat.spawn_detached([_program(exe), "serve"])
    for _ in range(max(1, wait_s)):
        if probe() is not None:
            return True
        sleep(1)
    return False


def pull(model: str, timeout: float = 3600) -> str:
    """Over the API, so it works the same for the server here and for one on another computer."""
    ask = json.dumps({"model": model, "stream": False}).encode()
    try:
        said = str(json.loads(safe_fetch.fetch(plat.ollama_url() + "/api/pull", timeout, ask)).get("status", ""))
        return "INSTALLED" if said == "success" else f"WARN(the server said {said[:60]!r})"
    except Exception as exc:  # noqa: BLE001
        return f"WARN({type(exc).__name__}: {str(exc)[:90]})"


def setup(models: list[str], *, dry_run: bool = False, run: Callable = plat.run) -> Iterator[tuple[str, str]]:
    """The server and its models. Run after ``deps.ensure`` (which skips the program in remote mode)."""
    where = plat.ollama_url()
    if not remote() and not dry_run:
        ensure_server(run)
    have = probe()
    if have is None:
        yield "ollama-models", ("WOULD-PULL " + ", ".join(models) if dry_run and not remote() else
                                f"WARN(no ollama answers at {where}: search by meaning and code summaries are off)")
        return
    for m in models:
        yield m, "PRESENT" if has(m, have) else "WOULD-PULL" if dry_run else pull(m)
