#!/usr/bin/env python3
"""render.py: ``settings.template.json`` + this machine + the private ``settings.user.json`` = ``settings.json``.

Layers, later ones win: the template (tracked, safe for anybody), limits from this machine's memory, the model keys of the
plan tier, the user's overlay (``null`` there removes a key). The result is merged into the existing file
(``settings_merge``), so nothing the user or Claude Code wrote is lost, and written atomically with a dated backup.

Tokens in the template: ``{{PYTHON}}`` (absolute interpreter), ``{{CLAUDE_DIR}}``, ``{{MOD_DIRS}}`` (enabled mods),
``{{CLAUDE_TMP}}`` (Claude Code's own temp folder, which the playwright server may write to). Hooks use the exec form
(``command`` + ``args``), so no shell reads these paths; only the status line is a shell command, and it quotes them.

    render.py                       write settings.json
    render.py --check               exit 1 when a render would change it
    render.py --dry-run             print the result
    --template / --user / --out     other files (tests, CI, a preview for another machine)
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for _p in (str(_HERE), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import backups  # noqa: E402
import detect  # noqa: E402
import plugins  # noqa: E402
import settings_merge as sm  # noqa: E402

TMPDIR, DISK = "CLAUDE_CODE_TMPDIR", "/var/tmp"  # noqa: S108

def disk_for_temp() -> dict[str, str]:
    """``/tmp`` can be memory: one scratch folder of Claude Code held 2.4 GB of it on 2026-12-22. An open session keeps the
    folder it started with, later ones take this. A hook sees our own value in its environment; any other is the user's."""
    if detect.os_name() != "linux" or os.environ.get(TMPDIR, DISK) != DISK or not detect.in_memory(tempfile.gettempdir()) \
            or detect.in_memory(DISK) or not os.access(DISK, os.W_OK):
        return {}
    return {TMPDIR: DISK}


def claude_tmp(base: str | None = None) -> str:
    """Claude Code's own folder in ``base``, by default ``/tmp`` on a Mac (not ``$TMPDIR``), else the system's place."""
    base = base or os.environ.get(TMPDIR) or ("/tmp" if detect.os_name() == "darwin" else tempfile.gettempdir())
    leaf = "claude" if plat.IS_WINDOWS else f"claude-{os.getuid()}"
    return (Path(base) / leaf).as_posix()


def mod_dirs(root: Path) -> str:
    try:
        enabled = json.loads((root / "installer" / "manifest.json").read_text(encoding="utf-8"))["mods"]["enabled"]
    except (OSError, ValueError, KeyError):
        return ""
    dirs = [root / "mods" / m for m in enabled]
    return os.pathsep.join(d.as_posix() for d in dirs if (d / ".claude-plugin" / "plugin.json").is_file())


def tokens(root: Path = _ROOT, tmp: str | None = None) -> dict[str, str]:
    return {"PYTHON": detect.python(), "CLAUDE_DIR": root.as_posix(), "MOD_DIRS": mod_dirs(root), "CLAUDE_TMP": claude_tmp(tmp)}


def _fill(value, subs: dict[str, str]):
    if isinstance(value, dict):
        return {k: _fill(v, subs) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, subs) for v in value]
    if isinstance(value, str):
        for name, text in subs.items():
            value = value.replace("{{" + name + "}}", text)
    return value


def machine_limits(total_mb: int, cores: int = 0) -> dict[str, str]:
    """Shell commands of all sessions share one cap (Linux): a third of the memory, at least 4 GB, never more than half.
    With 85 percent, a 30 GB computer crashed on 2026-12-22. Agents cost what they start: one per 3.7 GB and per two processor
    threads (0: unknown), and never more than 32, which is where the rate limits of an account come first."""
    if total_mb <= 0:
        return {}
    cap = max(total_mb // 3, min(4096, total_mb // 2))  # bin/claude and bin/claude-tmux repeat this rule per session
    agents = max(2, min(32, total_mb // 3800, cores // 2 if cores else 32))
    limit = {"CLAUDE_CODE_TOOL_MEMORY_LIMIT": f"{cap}M"} if detect.os_name() == "linux" else {}
    return {**limit, "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": str(agents), "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": str(agents)}


def v5_limits() -> dict[str, str]:
    """What version 5 wrote into ``settings.user.json`` by itself, on Linux, for this machine. Left there it beats ``machine_limits``."""
    total = detect.memory_mb() if detect.os_name() == "linux" else 0
    if total <= 0:
        return {}
    agents = min(6, max(2, total // 5120))
    return {"CLAUDE_CODE_TOOL_MEMORY_LIMIT": f"{max(total - 4096, total // 2)}M", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": str(agents),
            "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": str(max(1, agents - 1))}


def _tier() -> dict:
    try:
        from lib import plan_tier  # noqa: PLC0415
        return plan_tier.render_overrides(plan_tier.read()["tier"])
    except Exception:  # noqa: BLE001 - without the library the template's own values stand
        return {}


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} is not a JSON object")
    return data


def build(template: Path, user: Path | None, subs: dict[str, str] | None = None) -> tuple[dict, dict]:
    """(what we want in settings.json, the overlay). A broken template or overlay raises: guessing would be worse."""
    over, temp = read_json(user) if user and user.is_file() else {}, disk_for_temp()
    subs = subs or tokens(template.resolve().parent, (over.get("env") or {}).get(TMPDIR, temp.get(TMPDIR)))
    if any(c in subs["PYTHON"] + subs["CLAUDE_DIR"] for c in '"$`'):
        raise ValueError("a path with a double quote, $ or backtick cannot stand in the status line command")
    data = _fill(read_json(template), subs)
    data.update(plugins.settings_keys(read_json(template.resolve().parent / "installer" / "manifest.json")))
    env = data.setdefault("env", {})
    env.update({**machine_limits(detect.memory_mb(), os.cpu_count() or 0), **temp})
    if plat.IS_WINDOWS:
        env.pop("EIO_BACKEND", None)  # semgrep has no posix backend there
    if not env.get("CLAUDE_CODE_PLUGIN_DIRS"):
        env.pop("CLAUDE_CODE_PLUGIN_DIRS", None)
    return sm.overlay(sm.overlay(data, _tier()), over), over


def base_file(out: Path) -> Path:
    """What we rendered last time, beside the machine's other state."""
    return plat.state_dir() / "settings.rendered.json" if out == _ROOT / "settings.json" else out.with_suffix(".rendered.json")


def last_render(out: Path) -> dict:
    """The base of the merge. Before version 6 nobody stored it: then it is version 5's template without the overlay, so that
    an overlay written after version 5's last render counts too."""
    try:
        return read_json(base_file(out))
    except (OSError, ValueError):
        pass
    base = sm.overlay(read_json(_HERE / "settings.v5.json"), _tier())
    try:
        live = read_json(out)
    except (OSError, ValueError):
        return base
    for name in ("CLAUDE_CODE_PLUGIN_DIRS", "PLAYWRIGHT_MCP_OUTPUT_DIR"):  # paths of this machine
        if name in (live.get("env") or {}):
            base["env"][name] = live["env"][name]
    # limits that version 5 computed are ours, not a change of the user: the merge lets today's take their place
    base["env"].update({k: v for k, v in v5_limits().items() if (live.get("env") or {}).get(k) == v})
    return base


def merged(template: Path, user: Path | None, out: Path, subs: dict[str, str] | None = None) -> tuple[dict, dict]:
    """(the file to write, the plain render to remember as the next base)."""
    new, over = build(template, user, subs)
    try:
        live = read_json(out)
    except FileNotFoundError:
        return new, new
    base = last_render(out) if sm.is_ours(live) else sm.unasked(new)
    return sm.merge(base, new, sm.carry_effort(base, new, live, over), over), new


def dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def check(template: Path, user: Path | None, out: Path) -> tuple[bool, str]:
    try:
        want, _new = merged(template, user, out)
        diff = sm.differences(want, read_json(out))
    except (OSError, ValueError) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return (not diff), (f"{len(diff)} key(s) differ: {', '.join(diff[:8])}" if diff else "settings.json is what we would render")


def write_private(path: Path, text: str) -> bool:
    """``env`` can hold keys, so nobody else may read the file, whatever its rights were before (``atomic_write`` keeps them)."""
    def close() -> None:
        with contextlib.suppress(OSError):  # not there yet, or root's after a run with sudo; the one we write is ours
            path.chmod(0o600)
    close()
    done = plat.atomic_write(path, text)
    close()
    return done


def write(template: Path, user: Path | None, out: Path, subs: dict[str, str] | None = None) -> bool:
    """Write settings.json when it changes (0600: ``env`` can hold keys). True when it changed."""
    want, new = merged(template, user, out, subs)
    text = dump(want)
    changed = not out.is_file() or read_json(out) != want
    if changed:
        if out.is_file():
            backups.backup(out)
        if not write_private(out, text):
            raise OSError(f"cannot write {out}")
    write_private(base_file(out), dump(new))
    return changed


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--template", type=Path, default=_ROOT / "settings.template.json")
    ap.add_argument("--user", type=Path, default=_ROOT / "settings.user.json")
    ap.add_argument("--out", type=Path, default=_ROOT / "settings.json")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        ok, msg = check(a.template, a.user, a.out)
        print(("OK   " if ok else "FAIL ") + msg)
        return 0 if ok else 1
    if a.dry_run:
        sys.stdout.write(dump(merged(a.template, a.user, a.out)[0]))
        return 0
    print(f"{'rendered' if write(a.template, a.user, a.out) else 'unchanged'}: {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
