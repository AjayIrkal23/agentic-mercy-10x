"""doctor_oomguard.py: what the doctor says about the memory guard, with a fake systemd."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from oomfakes import LIVE, FakeRun, daemon, ensure, guard, which  # noqa: F401 (guard is a fixture)

import doctor_oomguard as doc
import oomguard_setup as og
from lib import platform as plat

pytestmark = pytest.mark.skipif(plat.IS_WINDOWS, reason="systemd user units: Linux only")


def rows(g, run, find=which, linger_dir=None):
    return {n: (s, d) for n, s, d in doc.rows(g.root, run=run, which=find, home=g.home, bus=Path("/bus"), proc_root=g.proc,
                                              linger_dir=linger_dir or g.linger)}


def test_old_code_in_the_running_service_is_reported_and_not_repaired(guard):
    ensure(guard)
    run = daemon(guard, started_ago=3600, code_ago=60)
    status, said = rows(guard, run)["memwatch-code"]
    assert status == "WARN" and "older than" in said and not run.mutating()
    assert rows(guard, daemon(guard, started_ago=30, code_ago=3600))["memwatch-code"][0] == "PASS"
    assert rows(guard, FakeRun(**LIVE))["memwatch-code"][0] == "SKIP"


def test_lingering(guard, tmp_path):
    nobody = tmp_path / "nobody"
    nobody.mkdir()
    assert rows(guard, FakeRun())["linger"][0] == "PASS"
    assert rows(guard, FakeRun(), linger_dir=nobody)["linger"][0] == "WARN"  # the guard is not installed yet
    ensure(guard)
    status, said = rows(guard, FakeRun(), linger_dir=nobody)["linger"]
    assert status == "FAIL" and "loginctl enable-linger" in said
    (guard.home / ".claude" / "oomguard.local.json").write_text('{"linger": false}', encoding="utf-8")
    assert rows(guard, FakeRun(), linger_dir=nobody)["linger"] == ("PASS", "opted out (oomguard.local.json)")


def test_restoring_sessions_needs_tmux(guard):
    run = FakeRun(**{"is-enabled:claude-restore": "enabled"})
    assert rows(guard, run, find=lambda n: None if n == "tmux" else which(n))["restore-unit"] == (
        "WARN", "tmux missing: restore cannot run (sudo apt-get install -y tmux)")
    assert rows(guard, run)["restore-unit"] == ("PASS", "enabled")


def test_a_launcher_that_finds_no_claude_is_broken(guard):
    run = FakeRun(zsh="/h/.claude/bin/claude", bash="/h/.claude/bin/claude",
                  **{"bash -ic": "claude: real binary not found (set CLAUDE_REAL_BIN)"})
    status, said = rows(guard, run)["claude-launcher"]
    assert status == "FAIL" and "real claude missing" in said and "~/.local/bin" in said


def test_before_the_install(guard):
    r = rows(guard, FakeRun(zsh="/h/.local/bin/claude", bash="/h/.claude/bin/claude"))
    assert r["oom-policy"] == ("FAIL", "DefaultOOMPolicy=stop (run installer/oomguard_setup.py --apply)")
    assert r["memwatch-unit"][0] == "FAIL" and "unit missing" in r["memwatch-unit"][1]
    assert r["restore-unit"][0] == "WARN" and r["launch-caps"][0] == "WARN" and r["attach-live"][0] == "PASS"
    assert r["claude-launcher"][0] == "WARN" and "zsh resolves claude to /h/.local/bin/claude" in r["claude-launcher"][1]


@pytest.fixture
def installed(guard, monkeypatch, tmp_path):
    """Everything in place and running; ``answers`` are what a healthy machine says."""
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(doc.plat, "cgroup_of", lambda pid, root="/proc": "app-x.scope")
    ensure(guard)
    (plat.state_dir() / "launch-caps").mkdir(parents=True)
    (plat.state_dir() / "launch-caps" / "1.json").write_text(
        json.dumps({"workflow_agents": 4, "subagents": 5, "size_guideline": "medium"}), encoding="utf-8")
    guard.tier = plat.state_dir() / "plan-tier.json"
    guard.tier.write_text(json.dumps({"schema": 1, "tier": "ultra", "main": "opus", "detected_at": 1}), encoding="utf-8")
    daemon(guard, started_ago=30, code_ago=3600)
    guard.launcher = f"bash {guard.root.resolve() / 'bin' / 'claude'}"  # the doctor asks it with --version
    guard.answers = {**LIVE, "default": "continue", "show:app-x.scope": "continue", "show:claude-memwatch": "4242",
                     "zsh": "/h/.claude/bin/claude", "bash": "/h/.claude/bin/claude",
                     guard.launcher: "/h/.local/bin/claude\n--model\nopus\n--version"}
    return guard


def test_after_the_install_every_row_passes(installed):
    r = rows(installed, FakeRun(**installed.answers))
    assert {n: s for n, (s, _) in r.items()} == dict.fromkeys(doc.NAMES, "PASS"), r
    assert r["launch-caps"][1].startswith("wf4 sub5 medium")
    assert r["claude-launcher"][1] == "zsh, bash and bash -l -> ~/.claude/bin/claude" and r["launcher-model"][1] == "--model opus (tier main)"


def test_a_session_older_than_the_policy_and_a_login_shell_without_the_block_are_told(installed):
    status, said = rows(installed, FakeRun(**{**installed.answers, "show:app-x.scope": "stop"}))["oom-policy"]
    assert status == "WARN" and "predates the reload" in said
    assert rows(installed, FakeRun(**{**installed.answers, "bash -lc": "/h/.local/bin/claude"}))["claude-launcher"] == (
        "WARN", "bash -l resolves claude to /h/.local/bin/claude")
    assert rows(installed, FakeRun(**installed.answers), find=lambda n: None if n in ("zsh", "bash") else "/x")["claude-launcher"][0] == "SKIP"


def test_the_users_own_model_choice_is_no_fault(installed, monkeypatch):
    silent = {**installed.answers, installed.launcher: "/h/.local/bin/claude\n--version"}
    assert rows(installed, FakeRun(**silent))["launcher-model"][0] == "WARN"
    (installed.home / ".claude" / "settings.json").write_text('{"model": "sonnet"}', encoding="utf-8")
    assert rows(installed, FakeRun(**silent))["launcher-model"] == ("PASS", "settings.json model=sonnet (your /model choice)")
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-x")
    assert rows(installed, FakeRun(**silent))["launcher-model"] == ("PASS", "ANTHROPIC_MODEL set")
    monkeypatch.delenv("ANTHROPIC_MODEL")
    installed.tier.write_text('{"schema": 1, "tier": "max20"}', encoding="utf-8")
    assert "no `main` yet" in rows(installed, FakeRun(**installed.answers))["launcher-model"][1]


def test_a_service_of_another_copy_of_the_package_is_told(installed):
    f = installed.units / "claude-memwatch.service"
    f.write_text("\n".join("ExecStart=/usr/bin/python3 /elsewhere/hooks/tools/memwatch.py" if ln.startswith("ExecStart=") else ln
                           for ln in f.read_text(encoding="utf-8").splitlines()) + "\n", encoding="utf-8")
    status, said = rows(installed, FakeRun(**installed.answers))["memwatch-unit"]
    assert status == "WARN" and "not " in said


@pytest.mark.parametrize("how", ["foreign-home", "env"])
def test_a_sandbox_asks_nothing(guard, monkeypatch, how):
    monkeypatch.setattr(doc.plat, "systemd_user_bus", lambda: Path("/fake/bus"))
    if how == "env":
        monkeypatch.setenv("AGENTIC_MERCY_SANDBOX", "1")
        monkeypatch.setattr(og, "_foreign_home", lambda h: False)
    else:
        monkeypatch.delenv("AGENTIC_MERCY_SANDBOX", raising=False)
    run = FakeRun(**LIVE)
    out = doc.rows(guard.root, run=run, which=which, home=guard.home, proc_root=guard.proc)
    assert [(n, s) for n, s, _ in out] == [(n, "SKIP") for n in doc.NAMES] and run.calls == []


def test_ci_and_a_machine_without_a_user_manager(guard):
    assert {s for _, s, _ in doc.rows(guard.root, ci=True)} == {"SKIP"}
    assert {s for _, s, _ in doc.rows(guard.root, run=FakeRun(), home=guard.home, bus=None, proc_root=guard.proc)} == {"SKIP"}
