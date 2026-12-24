"""settings_file.py: settings.json and settings.user.json around an install: keep, migrate, seed, write.

The rule behind all of it: an install never makes a machine less careful than it was. Whoever had a Claude Code setup
keeps their permission mode, also when that mode is "none set". A machine that ran version 5 keeps its own choices, because
they move into ``settings.user.json`` before the safe template takes over. Pure standard library.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import backups  # noqa: E402
import receipt  # noqa: E402
import render  # noqa: E402
import settings_merge as sm  # noqa: E402

FIRST_COPY = "settings.json.pre-install"
MODES = {"default", "manual", "acceptEdits", "plan", "auto", "dontAsk", "bypassPermissions"}
# version 5's template switched these on for everybody; the new one does not
CHOICES = ("remoteControlAtStartup", "skipDangerousModePermissionPrompt", "agentPushNotifEnabled")


def _read(path: Path) -> dict:
    try:
        return render.read_json(path)
    except (OSError, ValueError):
        return {}


def _save_overlay(target: Path, data: dict) -> bool:
    return render.write_private(target / "settings.user.json", render.dump(data))


def keep_first(target: Path) -> str:
    """A settings.json of the user's own gets one permanent copy before anything of ours touches it."""
    live, copy = target / "settings.json", target / FIRST_COPY
    if not live.is_file() or copy.exists() or sm.is_ours(_read(live)):
        return ""
    if live.is_symlink():
        receipt.add("link", live.name, to=os.readlink(live))
    shutil.copy2(live, copy)
    copy.chmod(0o600)
    return f"OK(your settings.json is kept as {FIRST_COPY})"


def migrate(target: Path) -> list[str]:
    """Version 5 to 6, once: the choices in the live file move to the overlay. Returns what moved.

    Version 5 could switch a stranger to ``bypassPermissions`` without asking (their file named no mode). Their first copy
    shows it; that mode was never their choice and does not move. Two things leave the overlay again: the limits version 5
    wrote there by itself, and a model that the live file no longer names (``/model`` -> Default, which version 5 honoured).
    A machine that moved to 6.0 before the limits left still has them: they leave once there too, noted in the receipt."""
    live = _read(target / "settings.json")
    upgrade = not render.base_file(target / "settings.json").is_file()
    late = receipt.from_v5() and not receipt.get("came-from", "v5").get("limits")
    if not sm.is_ours(live) or not (upgrade or late):
        return []
    over, first, moved = _read(target / "settings.user.json"), _read(target / FIRST_COPY), []
    has_copy = (target / FIRST_COPY).is_file()
    mode = (live.get("permissions") or {}).get("defaultMode")
    imposed = has_copy and mode == "bypassPermissions" and not (first.get("permissions") or {}).get("defaultMode")
    if upgrade and mode and "defaultMode" not in (over.get("permissions") or {}):
        over.setdefault("permissions", {})["defaultMode"] = None if imposed else mode
        moved.append("the permission mode back to what it was before version 5" if imposed else f"permissions.defaultMode={mode}")
    for key in CHOICES if upgrade else ():
        if key in live and key not in over:
            if imposed or (has_copy and key not in first):
                over[key] = None
            else:
                over[key] = live[key]
                moved.append(key)
    env = over.get("env") or {}
    gone = [k for k, v in render.v5_limits().items() if env.get(k) == v]  # a value set by hand differs and stays
    for key in gone:
        del env[key]
    if upgrade and over.get("model") and "model" not in live:
        del over["model"]
        gone.append("model")
    if gone:
        backups.backup(target / "settings.user.json")
        moved.append(f"set by version 5 and taken out: {', '.join(gone)}")
    if moved and not _save_overlay(target, over):
        raise OSError("cannot write settings.user.json")
    if receipt.from_v5():
        receipt.add("came-from", "v5", limits=True)
    return moved


def seed(target: Path, environ=None) -> list[str]:
    """What the person installing said through the environment: another computer's ollama, a permission mode."""
    environ = os.environ if environ is None else environ
    over, said = _read(target / "settings.user.json"), []
    host = str(environ.get("OLLAMA_HOST") or "").strip()
    if host and not (over.get("env") or {}).get("OLLAMA_HOST"):
        over.setdefault("env", {})["OLLAMA_HOST"] = host
        said.append("OLLAMA_HOST")
    mode = str(environ.get("AGENTIC_MERCY_PERMISSION_MODE") or "").strip()
    if mode and mode not in MODES:
        raise ValueError(f"AGENTIC_MERCY_PERMISSION_MODE={mode} is no permission mode ({', '.join(sorted(MODES))})")
    if mode and (over.get("permissions") or {}).get("defaultMode") != mode:
        over.setdefault("permissions", {})["defaultMode"] = mode
        said.append(f"permission mode {mode}")
    if said and not _save_overlay(target, over):
        raise OSError("cannot write settings.user.json")
    return said


def permission_mode(target: Path) -> str:
    """One line for the end of every install: what Claude may do without asking on this machine."""
    mode = (_read(target / "settings.json").get("permissions") or {}).get("defaultMode")
    if not mode:
        return "Permission mode: Claude Code's own default (your settings name none)."
    return f"Permission mode: {mode}. To change it, set permissions.defaultMode in {target / 'settings.user.json'}."


def ensure(target: Path, *, dry_run: bool = False) -> str:
    template, user, out = target / "settings.template.json", target / "settings.user.json", target / "settings.json"
    if dry_run:
        ok, msg = render.check(template, user, out) if out.is_file() else (False, "not rendered yet")
        return "PRESENT" if ok else f"WOULD-RENDER ({msg})"
    return "OK(rendered)" if render.write(template, user, out) else "PRESENT"


def seed_askpass(target: Path) -> str:
    """The owner's opt-in (``LOCAL_SUDO_PASS`` in ``.env``): the tracked example becomes the private helper."""
    src, dst = target / "scripts" / "sudo-askpass.example.sh", target / "scripts" / "sudo-askpass.sh"
    if os.name != "posix" or dst.exists() or not src.is_file():
        return ""
    try:
        lines = (target / ".env").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if not any(ln.strip().removeprefix("export ").strip().partition("=")[0] == "LOCAL_SUDO_PASS"
               and ln.partition("=")[2].strip().strip("'\"") for ln in lines):
        return ""
    shutil.copyfile(src, dst)
    dst.chmod(0o700)
    return "OK(scripts/sudo-askpass.sh)"


def run(target: Path, emit: Callable, *, dry_run: bool = False) -> None:
    """The settings step of an install: every part a row, a failure never stops the rest."""
    def step(name: str, fn: Callable) -> None:
        try:
            said = fn()
            if said:
                emit("settings", name, said if isinstance(said, str) else "OK(" + ", ".join(said) + ")")
        except (OSError, ValueError) as exc:
            emit("settings", name, f"WARN({exc})")
    if not dry_run:
        step("first copy", lambda: keep_first(target))
        step("settings.user.json", lambda: migrate(target) + seed(target))
        step("sudo helper", lambda: seed_askpass(target))
    step("settings.json", lambda: ensure(target, dry_run=dry_run))
