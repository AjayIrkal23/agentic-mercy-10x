"""Suite-wide isolation: hook telemetry goes to a temp dir, never the live one.

Same rule as hooks/tests/conftest.py (audit 2026-10-05 I-01): installer, doctor and
render tests spawn hooks that honour CLAUDE_HOOK_TELEMETRY_DIR.
"""
import os
import shutil
import tempfile

import pytest

_MY_DIRS: list = []


def _own_dir(var: str, prefix: str) -> None:
    # remember only the dirs this conftest created (a pre-set env var is the caller's)
    if var not in os.environ:
        d = tempfile.mkdtemp(prefix=prefix)
        _MY_DIRS.append(d)
        os.environ[var] = d


_own_dir("CLAUDE_HOOK_TELEMETRY_DIR", "claude-hook-telemetry-")
_own_dir("CLAUDE_HOOK_STATE_DIR", "claude-hook-state-")
# hooks/.state (gate evidence, index state) — audit J-02
_own_dir("CLAUDE_HOOK_DOTSTATE_DIR", "claude-hook-dotstate-")
# installer tests must never download node / claude / ollama or call apt (selfheal._base_tools)
os.environ.setdefault("AGENTIC_MERCY_SKIP_BASE_TOOLS", "1")
# a machine's OLLAMA_HOST (settings.user.json env reaches every Claude-run shell) never steers a test;
# set-but-empty = the default, and stops plat.ollama_url() reading the live settings.user.json
os.environ["OLLAMA_HOST"] = ""


def pytest_sessionfinish(session, exitstatus):
    """A7-17: do not leave three temp dirs per run behind."""
    for d in _MY_DIRS:
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_leaked_plan_tier():
    """The session-start chain's `plan-tier-detect` link writes plan-tier.json into the shared test
    state dir; a later test (statusline suffix, model routing) must not inherit that tier."""
    d = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    if d:
        try:
            os.unlink(os.path.join(d, "plan-tier.json"))
        except OSError:
            pass
    yield


@pytest.fixture(autouse=True)
def _restore_environ():
    """Installer code writes os.environ directly (bootstrap.main: CLAUDE_CONFIG_DIR and the
    relocation guard; selfheal.pin_config_dir). monkeypatch cannot undo a write it never
    recorded, so a leaked CLAUDE_CONFIG_DIR moved `_claude_dir()` for later hook tests."""
    saved = dict(os.environ)
    yield
    if dict(os.environ) != saved:
        os.environ.clear()
        os.environ.update(saved)


@pytest.fixture
def symlink_ok(tmp_path):
    """Skip when this account cannot create symlinks (Windows without Developer Mode / admin)."""
    target = tmp_path / "symlink-probe-target"
    target.write_text("x", encoding="utf-8")
    try:
        os.symlink(target, tmp_path / "symlink-probe-link")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create symlinks here ({exc}); on Windows enable Developer Mode or run elevated")


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A machine of its own for installer code: home, ~/.claude, tools folder, PATH and state lie under tmp_path."""
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    root = Path(__file__).resolve().parents[1]
    for p in (str(root / "installer"), str(root / "hooks")):
        if p not in sys.path:
            sys.path.insert(0, p)
    home = tmp_path / "home of me"
    claude, named = home / ".claude", home / "Dev"  # a folder the user names may hold other things: ours is one inside it
    (claude / "state").mkdir(parents=True)
    (home / ".local" / "bin").mkdir(parents=True)
    for name, value in {"HOME": home, "USERPROFILE": home, "LOCALAPPDATA": home / "AppData" / "Local",
                        "APPDATA": home / "AppData" / "Roaming", "XDG_CONFIG_HOME": home / ".config",
                        "CLAUDE_HOOK_STATE_DIR": claude / "state", "AGENTIC_MERCY_TOOLS_DIR": named,
                        "AGENTIC_MERCY_SANDBOX": "1", "PATH": home / ".local" / "bin", "SHELL": "/bin/none"}.items():
        monkeypatch.setenv(name, str(value))
    for name in ("CLAUDE_CONFIG_DIR", "CLAUDE_REAL_BIN", "AGENTIC_MERCY_UPDATE", "AGENTIC_MERCY_PERMISSION_MODE", "CONTEXT7_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return SimpleNamespace(home=home, claude=claude, named=named, tools=named / "agentic-mercy-tools", bin=home / ".local" / "bin", root=root)


@pytest.fixture
def box(machine, monkeypatch):
    """``machine`` with the real settings template: ``box.install()`` is the settings step of an install, ``box.read()`` and
    ``box.put()`` are the files, ``box.v5(...)`` writes a settings.json as version 5 left it."""
    import json

    import detect
    import render
    import settings_file
    for name in ("settings.template.json", "installer/manifest.json", "mods/mercy/.claude-plugin/plugin.json", "scripts/sudo-askpass.example.sh"):
        (machine.claude / name).parent.mkdir(parents=True, exist_ok=True)
        (machine.claude / name).write_bytes((machine.root / name).read_bytes())
    monkeypatch.setattr(render, "_ROOT", machine.claude)
    monkeypatch.setattr(detect, "memory_mb", lambda: 32000)
    old_hook = {"type": "command", "command": "python3 /x/.claude/hooks/dispatch.py pre-tool-use"}
    machine.file, machine.log = machine.claude / "settings.json", []
    machine.read = lambda name="settings.json": json.loads((machine.claude / name).read_text(encoding="utf-8"))
    machine.put = lambda name, data: (machine.claude / name).write_text(json.dumps(data), encoding="utf-8")
    machine.v5 = lambda **keys: machine.put("settings.json", {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [old_hook]}]}, **keys})
    machine.install = lambda: settings_file.run(machine.claude, lambda *row: machine.log.append(row))
    return machine
