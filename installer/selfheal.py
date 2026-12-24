#!/usr/bin/env python3
"""selfheal.py: one pass that brings a machine to what the package needs, then the doctor; once more if the doctor finds a failure.

Every step looks first and changes only what differs, so the pass is the install, the repair and the update in one, and a
second run over a healthy machine does nothing. A step that fails is a row; the others go on. Order matters in three
places: the user's settings are kept before anything can write them, uv and Node come before what they install, and MCP
servers and plugins come after the programs they start. Pure standard library.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Callable, Iterable

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import deps  # noqa: E402
import places  # noqa: E402
import receipt  # noqa: E402

OFFLINE = "AGENTIC_MERCY_SKIP_BASE_TOOLS"  # tests and machines without a network: no download, no package manager
INSTALL_MIN, DAILY_MIN = 5, 20  # how long a last step may load
Emit = Callable[[str, str, str], None]


def console(kind: str, name: str, status: str) -> None:
    print(f"  [{kind}] {name:28s} {status}")


def pin_config_dir(target: Path) -> None:
    """``CLAUDE_CONFIG_DIR`` only for another folder: set to the default one, Claude Code would look for
    ``~/.claude/.claude.json`` instead of ``~/.claude.json`` and miss every server."""
    if target.resolve() != (Path.home() / ".claude").resolve():
        os.environ["CLAUDE_CONFIG_DIR"] = str(target)
    else:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)


def _came_from(target: Path) -> None:
    """Remember once that version 5 installed this machine: it left no receipt, and its list is known. A receipt that is there
    says nothing: the copy of the package's files, a moment ago, wrote the first rows."""
    import render  # noqa: PLC0415
    import settings_merge  # noqa: PLC0415
    st = target / "settings.json"
    if not st.is_file() or render.base_file(st).is_file():  # version 6 has rendered here before
        return
    try:
        if settings_merge.is_ours(render.read_json(st)):
            receipt.add("came-from", "v5")
    except (OSError, ValueError):
        pass


def _post_steps(manifest: dict, dry: bool, daily: bool) -> Iterable[tuple[str, str]]:
    """A slow line must not hold up an install (170 MB at 75 KB/s, 2026-12-22): after five minutes the browser is left to the daily run, which nobody waits
    for and which is due at once then. ``index_run.run`` ends the whole tree; the download is a grandchild and would go on."""
    import mcps  # noqa: PLC0415
    from lib import index_run  # noqa: PLC0415
    for step in manifest["post_steps"]:
        cmd, env = mcps.fill(step["cmd"], mcps.tokens()), dict(os.environ)
        if dry and step.get("network"):
            yield step["id"], "WOULD-RUN"
            continue
        if step.get("network"):  # not in /tmp: that may be memory, and what an ended download leaves there would stay
            tmp = places.fresh(places.tools_dir() / "cache" / step["id"])
            env.update(dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(tmp)))
        minutes = DAILY_MIN if daily or not step.get("network") else INSTALL_MIN
        code, out, err = index_run.run(cmd, env, minutes * 60)
        if step.get("network"):
            shutil.rmtree(tmp, ignore_errors=True)
        if code == 124 and not daily:
            (plat.state_dir() / "selfheal-daily.json").unlink(missing_ok=True)
            yield step["id"], f"LATER(the download is slow, ended after {minutes} minutes: the next session loads it in the background)"
        else:
            tail = ((err or out).strip().splitlines() or [""])[-1][:120]
            yield step["id"], "OK" if code == 0 else f"WARN(rc={code} {tail})"


def run_pass(target: Path, emit: Emit, *, ci: bool = False, daily: bool = False) -> list[str]:
    """All steps once. Returns the closing list for the user. The daily run never calls a package manager of the system."""
    import doctor_host  # noqa: PLC0415
    import excalidraw_setup  # noqa: PLC0415
    import jcodemunch_config  # noqa: PLC0415
    import macos  # noqa: PLC0415
    import mcps  # noqa: PLC0415
    import ollama_setup  # noqa: PLC0415
    import oomguard_setup  # noqa: PLC0415
    import ostools  # noqa: PLC0415
    import outside  # noqa: PLC0415
    import plugins  # noqa: PLC0415
    import settings_file  # noqa: PLC0415
    import shellpath  # noqa: PLC0415
    manifest, offline = deps.load_manifest(), bool(os.environ.get(OFFLINE))
    dry = ci or offline
    system, sudo = places.os_name(), [None]

    def step(kind: str, fn: Callable[[], Iterable]) -> None:
        try:
            for name, status in fn():
                emit(kind, name, status)
        except Exception as exc:  # noqa: BLE001 - one broken step must not cost the user the others
            emit(kind, kind, f"WARN({type(exc).__name__}: {str(exc)[:160]})")

    def os_tools() -> list[tuple[str, str]]:
        if system == "darwin":
            return macos.brew_tools(manifest, dry_run=dry, say=lambda ln: emit("system", "brew", ln))
        rows, sudo[0] = ostools.install_os_tools(manifest, dry_run=dry, say=lambda ln: emit("system", "apt", ln.strip()))
        return rows

    def windows_env() -> list[tuple[str, str]]:
        import windows  # noqa: PLC0415
        return windows.environment() or [("user environment", "OK")]

    # graphify replaces a skill folder that carries its stamp, on the first command after an upgrade: ours is not its copy
    os.environ["GRAPHIFY_NO_AUTO_REFRESH"] = "1"
    (target / "skills" / "graphify" / ".graphify_version").unlink(missing_ok=True)
    _came_from(target)
    if not dry:
        places.note_tools_dir()
    settings_file.run(target, emit)  # inside the package folder: also under --ci
    if system != "windows" and not daily:
        step("system", os_tools)
    step("program", lambda: deps.ensure(dry_run=dry))
    if system == "windows" and not dry:
        step("path", windows_env)
    elif system != "windows":
        step("path", lambda: shellpath.ensure(dry_run=ci))
    step("config", lambda: outside.old_lines(dry_run=ci))
    if not offline:
        step("models", lambda: ollama_setup.setup(manifest["ollama_models"], dry_run=ci))
    step("whiteboard", lambda: excalidraw_setup.ensure(dry_run=dry))  # before the servers: its server needs its command and service
    step("server", lambda: mcps.ensure(dry_run=dry))
    step("plugin", lambda: plugins.ensure(manifest, dry_run=dry))
    step("config", lambda: [jcodemunch_config.configure(dry_run=ci)])
    step("step", lambda: _post_steps(manifest, dry, daily))
    if system == "linux":
        step("memory guard", lambda: [tuple(r.partition(": ")[::2]) for r in oomguard_setup.ensure(ci)])
    settings_file.run(target, emit)  # `claude plugin` writes into settings.json, and the plan tier is known now
    if system != "windows":
        step("file", lambda: doctor_host.make_private(target, dry_run=ci))
    if not dry:
        step("cleanup", lambda: outside.leftovers(manifest) + deps.tidy(manifest))
    return ostools.checklist(manifest, sudo[0], extra=[settings_file.permission_mode(target)])


def install(target: Path, emit: Emit = console, *, ci: bool = False) -> dict:
    """``{success, fails, rows, todo}``: success means the doctor has no FAIL."""
    import doctor  # noqa: PLC0415
    target = Path(target)
    pin_config_dir(target)
    fails: list[str] = []
    for attempt in (1, 2):
        todo = run_pass(target, emit, ci=ci)
        rows = doctor.run(ci=ci)
        for name, status, detail in rows:
            emit("doctor", name, f"{status}: {detail}")
        found = sorted(r[0] for r in rows if r[1] == "FAIL")
        if not found or found == fails or ci:
            break
        fails = found
        emit("repair", "again", f"the doctor found {', '.join(found)}; one more pass")
    if found and not ci:
        todo = ["Not everything is there; the lines with WARN say why. Start the installer again when that is solved: it goes on from there.", *todo]
    return {"success": not found, "fails": found, "rows": rows, "todo": todo}


if __name__ == "__main__":
    places.leave_project()
    raise SystemExit(0 if install(plat.claude_dir(), ci="--ci" in sys.argv[1:])["success"] else 1)
