"""doctor_machine.py: doctor rows about this computer: programs, servers, plugins, PATH, the index, the local models.

The rules are the installer's own (``deps``, ``mcps``, ``plugins`` in their plan mode), so the doctor and the installer can
not disagree: a row fails exactly when the next install pass would change something needed. Pure standard library.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import claude_code
import deps
import mcps
import places
import plugins
import receipt
from lib import platform as plat  # deps put hooks/ on sys.path

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"


def programs(manifest: dict) -> tuple[str, str]:
    """Every dependency: there, and at the version the package was tested with."""
    bad, soft, kept = [], [], []
    for dep in manifest["dependencies"]:
        said = deps.ensure_one(dep, dry_run=True)
        off = f" (off without it: {dep['without']})" if dep.get("without") else ""
        if said.startswith("WOULD-INSTALL"):
            (bad if dep.get("needed") else soft).append(f"{dep['id']} missing{off}")
        elif said.startswith("WOULD-UPDATE"):
            (bad if dep.get("needed") else soft).append(f"{dep['id']} {said.removeprefix('WOULD-UPDATE ')}")
        elif said.startswith("WOULD-ADD"):  # theirs stays and the skills refuse it: ours beside it is not there
            soft.append(f"{dep['id']} {said.removeprefix('WOULD-ADD ')}: missing")
        elif said.startswith("MISSING"):
            soft.append(f"{dep['id']} {said}{off}")
        elif said.startswith("KEPT"):
            kept.append(f"{dep['id']} {said[13:-1]}")
    if bad or soft:
        return (FAIL if bad else WARN), "; ".join(bad + soft)
    return PASS, f"{len(manifest['dependencies'])} checked" + (f"; yours: {', '.join(kept)}" if kept else "")


def skill_programs() -> tuple[str, str]:
    """What bin/mercy-run puts first for one command: the note of the last install pass, and whether its programs are still there."""
    import sources  # noqa: PLC0415
    noted = sources.noted()
    if not noted:
        return WARN, "not noted yet: bin/mercy-run works after the next install pass"
    lost = [f"no {name} in {folder}" for name, folder in noted.items() if not Path(folder, places.exe(name)).is_file()]
    if lost:
        return WARN, "bin/mercy-run: " + "; ".join(lost)
    return PASS, "bin/mercy-run takes " + ", ".join(f"{name} from {folder}" for name, folder in noted.items())


def design_check(root: Path) -> tuple[str, str]:
    """hooks/ui-quality-autorun.py says nothing without its engine, so only this row shows that screens go unmeasured."""
    from lib import impeccable_engine  # noqa: PLC0415
    skill = root / "skills" / "impeccable"
    if not (want := impeccable_engine.version(skill)):
        return SKIP, "the skill impeccable is not there"
    if impeccable_engine.cached_binary(skill) is None:
        return WARN, f"engine {want} is not there: screens that agents build are not measured; the next install pass fetches it"
    return PASS, f"engine {want}"


def whiteboard() -> tuple[str, str]:
    """The local board: it runs, answers, and refuses other websites. Switched off, stopped or somebody's own is no broken install, and
    ``doctor.run`` shows a FAIL of this row as WARN."""
    import excalidraw_port as port_of  # noqa: PLC0415
    import excalidraw_run as board  # noqa: PLC0415
    import excalidraw_setup  # noqa: PLC0415
    if board.switched_off():
        return WARN, "switched off (AGENTIC_MERCY_WHITEBOARD)"
    if own := excalidraw_setup.theirs():
        return WARN, f"yours is kept ({own}); the package's board is not set up"
    if not board.installed():
        return SKIP, "its program is not installed (see programs)"
    found = port_of.health()
    if found is False:
        return WARN, f"port {port_of.PORT} is held by another program or another user: the board is not running"
    if not found:
        how = board.service(plat.run)
        if how == "on" and places.os_name() == "linux" and (plat.run(["systemctl", "--user", "is-active", board.SERVICE], timeout=10).stdout or "").strip() == "failed":
            return FAIL, f"its service failed: journalctl --user -u {board.SERVICE}"
        return WARN, "you disabled its service" if how == "off" else "not running: the next command starts it"
    own, other = port_of.code(), port_of.code(headers={"Origin": "https://other.example"})
    if (own, other) != (200, 403):
        said = f"{port_of.url()} answers {own} to itself and {other} to another website (wanted 200 and 403)"
        return FAIL, f"{said}: `excalidraw-canvas stop`, then the installer"
    return PASS, f"runs on {port_of.url()} and refuses other websites"


def servers() -> tuple[str, str]:
    rows = [(n, s) for n, s in mcps.ensure(dry_run=True) if s != "PRESENT"]
    live = mcps.live()
    known = {s["name"] for s in deps.load_manifest()["mcp_servers"]}
    own = sorted(n for n in live if n not in known and not any(n == r[0] for r in rows))
    try:
        needs = json.loads((plat.claude_dir() / "mcp-needs-auth-cache.json").read_text(encoding="utf-8"))
        login = sorted(n for n in needs if n in live)
    except (OSError, ValueError, TypeError):
        login = []
    notes = [f"{n}: {s}" for n, s in rows]
    if login:
        notes.append(f"sign in with /mcp: {', '.join(login)}")
    hard = any(s.startswith(("WOULD-ADD", "WOULD-UPDATE")) for _, s in rows) and claude_code.real()
    detail = "; ".join(notes) or f"{len(known & set(live))} of ours registered"
    return (FAIL if hard else WARN if notes else PASS), "; ".join([detail, *([f"your own: {', '.join(own)}"] if own else []), *switched_off(known)])


def switched_off(known: set[str]) -> list[str]:
    """Servers of ours that ``/mcp`` switched off for one project. That is the user's choice, but a session there misses the tools without a word."""
    try:
        projects = json.loads(mcps.config_file().read_text(encoding="utf-8")).get("projects") or {}
        rows = {f: sorted(known & set(row.get("disabledMcpServers") or [])) for f, row in projects.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return []
    said = [f"{' and '.join(names)} switched off for {f.replace(str(Path.home()), '~', 1)}" for f, names in rows.items() if names]
    return said[:3] + ([f"and for {len(said) - 3} more projects"] if len(said) > 3 else [])


def plugin_rows(manifest: dict) -> tuple[str, str]:
    """Installed is not enough: one that does not load, and a language plugin without its server, do nothing silently."""
    have = plugins.listed()
    if have is None:
        return SKIP, "claude plugin list gave no answer"
    ours, bad, soft, off = plugins.managed(manifest), [], [], []
    for p, market in ours:
        pid, pin, at = p["id"], market.get("commit"), plugins.installed_commit(p["id"])
        if pid not in have:
            (off if receipt.get("plugin", pid) else bad).append(pid if receipt.get("plugin", pid) else f"{pid} not installed")
        elif pin and at not in ("", pin):
            bad.append(f"{pid} is at {at[:9]}, reviewed was {pin[:9]}")
        elif not have[pid].get("enabled"):
            off += [pid] if p.get("enabled", True) else []  # else it was us
        elif p.get("command") and not places.which(p["command"]):
            bad.append(f"{pid}: its program {p['command']} is missing")
    for pid, row in have.items():
        if row.get("enabled") and row.get("errors"):
            (bad if pid in {p["id"] for p, _ in ours} else soft).append(f"{pid} does not load: {str(row['errors'][0])[:90]}")
    if bad or soft:
        return (FAIL if bad else WARN), "; ".join(bad + soft)
    return PASS, f"{len(ours)} plugins" + (f"; you switched off or removed {', '.join(off)}" if off else "")


def path_row() -> tuple[str, str]:
    """What a new terminal starts for the names Claude Code calls."""
    if plat.IS_WINDOWS:
        return PASS, "from the registry"
    shell = os.environ.get("SHELL") or "bash"
    if os.path.basename(shell) not in ("bash", "zsh"):
        return SKIP, f"{os.path.basename(shell)}: put ~/.claude/bin and ~/.local/bin on its PATH yourself"
    line = places.ask_terminal()
    if not line:
        return WARN, f"{shell} gave no PATH"
    parts = line.split(os.pathsep)
    lost = [str(d) for d in (plat.claude_dir() / "bin", places.bin_dir()) if str(d) not in parts]
    return (FAIL if lost else PASS), (f"a new terminal does not look in {', '.join(lost)}" if lost else "a new terminal finds the programs")


def tool_count(command: list[str], timeout: float = 25) -> int:
    """How many tools a stdio server offers; 0 when it does not answer."""
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "doctor", "version": "1"}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}]
    try:
        p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             encoding="utf-8", errors="replace", cwd=Path.home(), **plat.no_window_kwargs())
    except OSError:
        return 0
    import threading  # noqa: PLC0415
    guard = threading.Timer(timeout, p.kill)
    guard.start()
    try:
        assert p.stdin and p.stdout
        p.stdin.write("\n".join(json.dumps(x) for x in lines) + "\n")
        p.stdin.flush()
        for out in p.stdout:
            try:
                data = json.loads(out)
            except ValueError:
                continue
            if data.get("id") == 2:
                return len((data.get("result") or {}).get("tools") or [])
    except (OSError, AttributeError):
        pass
    finally:
        guard.cancel()
        p.kill()
        p.wait()
    return 0


def code_index(manifest: dict, quick: bool) -> tuple[str, str]:
    import jcodemunch_config as jc  # noqa: PLC0415
    if not places.which("jcodemunch-mcp"):
        return SKIP, "jcodemunch is not installed"
    gaps = jc.gaps()
    if gaps is None or gaps:
        return FAIL, f"{jc.config_path()}: " + ("missing" if gaps is None else ", ".join(gaps))
    if quick:
        return PASS, "its settings are ours"
    entry = mcps.desired(next(s for s in manifest["mcp_servers"] if s["name"] == "jcodemunch"), None)
    command = [entry["command"], *entry["args"]]  # the way Claude Code starts it
    want, have = len(manifest["jcodemunch_config"]["keys"]["tool_tier_bundles"]["core"]), tool_count(command)
    if have < want:  # without its config it offers six menu tools, and every agent quietly loses the index
        return FAIL, f"the server offers {have} tools, our list has {want}"
    check = plat.run([*command, "--check"], timeout=30, stdin_devnull=True)
    if check.returncode != 0:  # the launcher names each part that this version does not take
        lost = "; ".join(line for line in (check.stderr or "").splitlines() if "without the additions" in line)
        return WARN, f"{have} tools offered, but {lost or 'hooks/jcodemunch_launcher.py does not fit this version: right after an edit its answers are old'}"
    return PASS, f"its settings are ours, {have} tools offered"


def models(manifest: dict) -> tuple[str, str]:
    import ollama_setup  # noqa: PLC0415
    have = ollama_setup.probe()
    where = plat.ollama_url()
    if have is None:
        return WARN, f"no ollama answers at {where}: search by meaning and code summaries are off"
    lost = [m for m in manifest["ollama_models"] if not ollama_setup.has(m, have)]
    return (WARN if lost else PASS), (f"{where} lacks {', '.join(lost)}" if lost else f"{where} has both models")
