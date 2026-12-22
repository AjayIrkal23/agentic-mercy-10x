"""bin/claude and bin/claude-tmux: every session in a scope of its own with a memory limit, and as many agents as fit."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from launcherfakes import ROOT, TMUXW, WRAPPER, launch, linux_only, meminfo, pc, program  # noqa: F401 (pc is a fixture)

pytestmark = linux_only


def test_a_session_gets_a_scope_and_as_many_agents_as_fit(pc):
    home, env = pc
    out = launch(env, "--resume", "abc").stdout
    m = re.search(r"SYSTEMD-RUN --user --scope --quiet --collect --unit claude-(\d+) -p OOMPolicy=continue "
                  r"-p ManagedOOMPreference=avoid -p MemoryHigh=10223M -- ", out)
    assert m, out
    settings = home / ".claude" / "state" / f"launch-settings-{m[1]}.json"
    assert f"REAL --settings {settings} --resume abc" in out and "CLAUDE_WORKBENCH_SCOPE=1" in out
    # 20 GiB free: two thirds of them in workflow agents, one agent per GiB, twelve at most
    limits = {"CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "12", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "12"}
    assert all(f"{k}={v}" in out for k, v in limits.items())
    given = json.loads(settings.read_text(encoding="utf-8"))  # in front of the settings file, whose env would win otherwise
    assert given["workflowSizeGuideline"] == "large" and given["env"] == limits
    caps = json.loads((home / ".claude" / "state" / "launch-caps" / f"{m[1]}.json").read_text(encoding="utf-8"))
    assert (caps["mem_available_mb"], caps["workflow_agents"], caps["subagents"], caps["size_guideline"]) == (20480, 12, 12, "large")


@pytest.mark.parametrize("free_kb, workflow, agents, size", [(9437184, 6, 9, "large"), (5242880, 3, 5, "medium"), (1048576, 2, 3, "small")])
def test_less_free_memory_means_fewer_agents(pc, free_kb, workflow, agents, size):
    home, env = pc
    launch(env, CLAUDE_LAUNCHER_MEMINFO=meminfo(home / "less", 31405920, free_kb))
    caps = json.loads(next((home / ".claude" / "state" / "launch-caps").glob("*.json")).read_text(encoding="utf-8"))
    assert (caps["workflow_agents"], caps["subagents"], caps["size_guideline"]) == (workflow, agents, size)


def test_the_launcher_never_raises_the_agent_limits_of_this_machine(pc):
    """Its numbers go in front of settings.json, where the user may have set fewer agents after a crash."""
    home, env = pc
    (home / ".claude" / "settings.json").write_text(json.dumps({"env": {
        "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "8", "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "5"}}), encoding="utf-8")
    out = launch(env, CLAUDE_LAUNCHER_MEMINFO=meminfo(home / "plenty", 31405920, 26214400)).stdout
    assert "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=8" in out and "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS=5" in out
    out = launch(env, CLAUDE_LAUNCHER_MEMINFO=meminfo(home / "little", 31405920, 4300000)).stdout
    assert "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=4" in out


def test_a_variable_wins_over_the_private_file_and_that_over_a_third_of_the_memory(pc):
    home, env = pc
    small = {"CLAUDE_LAUNCHER_MEMINFO": meminfo(home / "small", 16281600, 7340032)}
    for exe, argv in ((WRAPPER, ()), (TMUXW, ("ls",))):
        (home / ".claude" / "oomguard.local.json").unlink(missing_ok=True)
        assert "MemoryHigh=5300M" in launch(env, *argv, exe=exe, **small).stdout
        (home / ".claude" / "oomguard.local.json").write_text('{"memory_high": "8G"}', encoding="utf-8")
        assert "MemoryHigh=8G" in launch(env, *argv, exe=exe, **small).stdout
        assert "MemoryHigh=5G" in launch(env, *argv, exe=exe, CLAUDE_SCOPE_MEMORY_HIGH="5G").stdout


def test_settings_and_limits_the_user_passes_are_not_doubled(pc):
    home, env = pc
    out = launch(env, "--settings", "x.json", CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS="3").stdout
    assert "REAL --settings x.json\n" in out and "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=3" in out
    assert not list((home / ".claude" / "state").glob("launch-settings-*"))


@pytest.mark.parametrize("argv, unattended", [(["-p", "hi"], True), (["--print", "hi"], True), (["--bare"], False)])
def test_a_run_from_a_script_gets_no_scope(pc, argv, unattended):
    home, env = pc
    out = launch(env, *argv).stdout
    assert "SYSTEMD-RUN" not in out and out.startswith("REAL " + " ".join(argv))
    assert ("CLAUDE_WORKBENCH_UNATTENDED=1" in out) is unattended
    assert "CLAUDE_WORKBENCH_SCOPE" not in out and "MAX_CONCURRENT" not in out
    assert not (home / ".claude" / "state" / "launch-caps").exists()


@pytest.mark.parametrize("argv", [["-p", "deploy it"], []])
def test_a_claude_that_claude_started_says_so_to_its_hooks(pc, argv):
    """The text behind `-p` is then no word of the owner (hooks/lib/turns.py). From his own terminal nothing is said."""
    home, env = pc
    assert "AGENTIC_MERCY_STARTED_BY_CLAUDE=1" in launch(env, *argv, CLAUDE_CODE_CHILD_SESSION="1", CLAUDECODE="1").stdout
    assert "AGENTIC_MERCY_STARTED" not in launch(env, *argv).stdout


def test_inside_a_session_or_without_systemd_claude_starts_directly(pc):
    home, env = pc
    for extra in ({"CLAUDECODE": "1"}, {"CLAUDE_WORKBENCH_SCOPE": "1"}, {"XDG_RUNTIME_DIR": str(home / "nobus")}):
        assert "SYSTEMD-RUN" not in launch(env, **extra).stdout
    (home / "fakebin" / "systemd-run").unlink()
    few = home / "few"  # bash and the tools the launcher reads with, but no systemd-run
    few.mkdir()
    for tool in ("bash", "readlink", "head", "grep"):
        (few / tool).symlink_to(shutil.which(tool))
    out = launch(env, PATH=f"{ROOT / 'bin'}:{home / 'fakebin'}:{few}").stdout
    assert "SYSTEMD-RUN" not in out and out.startswith("REAL")


def test_it_finds_the_real_claude_and_never_itself(pc):
    home, env = pc
    other = program(home / "alt" / "other", "#!/usr/bin/env bash\necho ALT \"$@\"\n")
    system = f"{ROOT / 'bin'}:/usr/bin:/bin"
    assert launch(env, "-p", "x", PATH=system, CLAUDE_REAL_BIN=str(other)).stdout.startswith("ALT -p x")
    copy = home / "copybin" / "claude"
    copy.parent.mkdir()
    shutil.copy(WRAPPER, copy)
    assert "REAL -p x" in launch(env, "-p", "x", PATH=f"{copy.parent}:{ROOT / 'bin'}:{home / 'fakebin'}:/usr/bin:/bin").stdout
    if not shutil.which("claude", path="/usr/bin:/bin"):
        p = launch(env, PATH=system)
        assert p.returncode == 127 and "claude: real binary not found" in p.stderr


def test_tmux_gets_a_scope_too(pc):
    home, env = pc
    out = launch(env, "new", "-s", "w", exe=TMUXW).stdout
    assert re.search(r"SYSTEMD-RUN --user --scope --quiet --collect --unit tmux-claude-\d+ -p OOMPolicy=continue "
                     r"-p ManagedOOMPreference=omit -p MemoryHigh=10223M -- tmux new -s w", out) and "TMUX new -s w" in out
    for extra in ({"CLAUDE_WORKBENCH_SCOPE": "1"}, {"XDG_RUNTIME_DIR": str(home / "nobus")}):
        assert launch(env, "ls", exe=TMUXW, **extra).stdout == "TMUX ls\n"


@pytest.mark.parametrize("version, has_policy", [("249", False), ("252", False), ("253", True), ("258", True), ("unknown", False)])
@pytest.mark.parametrize("exe, argv", [(WRAPPER, ("--resume", "x")), (TMUXW, ("new", "-s", "w"))])
def test_the_oom_policy_only_where_systemd_knows_it(pc, exe, argv, version, has_policy):
    """Scopes accept it from systemd 253. The 249 of Ubuntu 22.04 refuses the whole command, and no session started there."""
    out = launch(pc[1], *argv, exe=exe, FAKE_SYSTEMD_VERSION=version).stdout
    line = next(ln for ln in out.splitlines() if ln.startswith("SYSTEMD-RUN"))
    assert ("-p OOMPolicy=continue" in line) is has_policy, line
    assert re.search(r"-p ManagedOOMPreference=\w+ -p MemoryHigh=\d+M -- ", line), line
    assert ("REAL " if exe == WRAPPER else "TMUX new -s w") in out


@pytest.mark.parametrize("total_kb, want", [(16026368, "5216M"), (31405920, "10223M"), (8388608, "4096M"), (6291456, "3072M")])
def test_both_launchers_cap_at_a_third_like_the_settings(pc, monkeypatch, total_kb, want):
    """A third of the memory, at least 4 GiB, never more than half: the same rule in both launchers and in render.py.
    The old one (all but 4 GiB) let a 30 GB computer run out of memory on 2026-12-22."""
    import detect
    import render
    home, env = pc
    mem = {"CLAUDE_LAUNCHER_MEMINFO": meminfo(home / "mem", total_kb, total_kb // 2)}
    assert f"MemoryHigh={want} " in launch(env, **mem).stdout and f"MemoryHigh={want} " in launch(env, "ls", exe=TMUXW, **mem).stdout
    monkeypatch.setattr(detect, "os_name", lambda: "linux")
    assert want == render.machine_limits(total_kb // 1024)["CLAUDE_CODE_TOOL_MEMORY_LIMIT"]


@pytest.mark.parametrize("shell, rc, which, flag", [("zsh", ".zshrc", "whence -p claude", "-ic"), ("bash", ".bashrc", "type -P claude", "-ic"),
                                                    ("bash", ".profile", "type -P claude", "-lc")])
def test_a_shell_finds_the_launcher_behind_older_path_lines_and_an_alias(pc, shell, rc, which, flag):
    """Our block stands at the end, after what the user and other programs put there."""
    import shellpath
    home, env = pc
    if not shutil.which(shell):
        pytest.skip(f"no {shell} here")
    theirs = "alias claude='SOMETHING=1 claude'\nexport PATH=\"$HOME/fakebin:$PATH\"\n"
    (home / rc).write_text(shellpath.with_block(theirs, f'export PATH="{ROOT / "bin"}:$PATH"'), encoding="utf-8")
    p = subprocess.run([shell, flag, f"type claude; {which}; claude --version"], capture_output=True, text=True, timeout=30,
                       env={**env, "PATH": "/usr/bin:/bin"}, stdin=subprocess.DEVNULL)
    assert str(WRAPPER) in p.stdout and "REAL" in p.stdout and "--version" in p.stdout, (p.stdout, p.stderr[-500:])
    assert flag == "-lc" or "alias" in p.stdout


def test_the_scripts_are_valid():
    assert subprocess.run(["bash", "-n", str(WRAPPER), str(TMUXW)]).returncode == 0
    if shutil.which("shellcheck"):
        p = subprocess.run(["shellcheck", "-S", "warning", str(WRAPPER), str(TMUXW)], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout
