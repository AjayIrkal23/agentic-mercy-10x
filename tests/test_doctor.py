"""The doctor: a row fails exactly when something is broken that an install pass repairs, and it says what."""
import json
import os
import subprocess
import sys
import time

import pytest


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def rendered(root, command, args=None):
    hook = {"type": "command", "command": command, **({"args": args} if args is not None else {})}
    write(root / "settings.json", {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}})


def test_the_hook_command_of_settings_json_is_really_started(machine):
    import doctor_hook
    script = machine.claude / "a hook.py"
    write(script, "import json,sys; json.load(sys.stdin); print('{}')")
    rendered(machine.claude, sys.executable, [str(script)])
    assert doctor_hook.check_hook_command(machine.claude)[0] == "PASS"
    rendered(machine.claude, str(machine.home / "gone" / "python3"), [str(script)])
    assert doctor_hook.check_hook_command(machine.claude) == ("FAIL", f"{machine.home / 'gone' / 'python3'} exited 127 (it is not there)")
    write(script, "print('Traceback')")
    rendered(machine.claude, sys.executable, [str(script)])
    assert "printed no JSON" in doctor_hook.check_hook_command(machine.claude)[1]


@pytest.mark.parametrize("found, status", [("mine: text: short\n", "WARN"), ("mine: text: short\nlisting: too long\n", "WARN"), ("mine: x\nours: links: gone\n", "FAIL"), ("", "FAIL")])
def test_a_skill_of_the_user_that_breaks_our_rules_is_no_broken_install(machine, monkeypatch, found, status):
    """Ubuntu brings PyYAML, so an install beside somebody's own skills ended as INCOMPLETE because of the length of their description."""
    import doctor_checks
    import receipt
    for name in ("mine", "ours"):
        write(machine.claude / "skills" / name / "SKILL.md", name)
    write(machine.claude / "scripts" / "validate_skills.py", "")
    receipt.add("files", "package", sha256={"skills/ours/SKILL.md": "x"})
    ends = iter([subprocess.CompletedProcess([], 0, "", ""), subprocess.CompletedProcess([], 1, found + "validate_skills: 2 skills, 1 errors", "")])
    monkeypatch.setattr(doctor_checks.plat, "run", lambda *_a, **_k: next(ends))
    monkeypatch.setattr(doctor_checks.package, "is_repo", lambda _r: False)
    assert doctor_checks.skills(machine.claude)[0] == status


def test_the_hook_probe_writes_nothing_into_the_real_state(machine):
    import doctor_hook
    seen = {}

    def run(argv, payload, env):
        seen.update(env)
        return 0, "{}"
    rendered(machine.claude, "python3", ["x"])
    doctor_hook.check_hook_command(machine.claude, run)
    assert seen["CLAUDE_HOOK_DOCTOR"] == "1" and not seen["CLAUDE_HOOK_STATE_DIR"].startswith(str(machine.home))


@pytest.mark.parametrize("code, status", [("print('line')", "PASS"), ("pass", "FAIL"), ("raise SystemExit(3)", "FAIL")])
def test_a_blank_status_line_is_a_failure(machine, code, status):
    import doctor_hook
    script = machine.claude / "line.py"
    write(script, code)
    write(machine.claude / "settings.json", {"statusLine": {"command": f'"{sys.executable}" "{script}"'}})
    assert doctor_hook.check_statusline(machine.claude)[0] == status


def test_the_installer_makes_files_with_keys_private_itself(machine):
    if os.name != "posix":
        pytest.skip("on Windows the rights of the user's folder do it")
    import doctor_host
    machine.home.chmod(0o750)
    files = {machine.claude / ".env": 0o664, machine.home / ".claude.json": 0o644, machine.claude / "scripts" / "sudo-askpass.sh": 0o755}
    for f, mode in {**files, machine.claude / "CLAUDE.md": 0o644}.items():
        write(f, "x")
        f.chmod(mode)
    assert {s for _n, s in doctor_host.make_private(machine.claude, dry_run=True)} == {"WOULD-MAKE private"}
    assert {f: f.stat().st_mode & 0o777 for f in files} == files and doctor_host.check_secret_perms(machine.claude)[0] == "WARN"
    assert len(doctor_host.make_private(machine.claude)) == 3 and doctor_host.make_private(machine.claude) == []
    assert [f.stat().st_mode & 0o777 for f in files] == [0o600, 0o600, 0o700]
    assert doctor_host.check_secret_perms(machine.claude)[0] == "PASS" and (machine.claude / "CLAUDE.md").stat().st_mode & 0o777 == 0o644


def test_missing_programs_name_what_is_off_and_only_needed_ones_fail(machine, monkeypatch):
    import deps
    import doctor_machine as dm
    rows = {"uv": "PRESENT 1", "gh": "WOULD-INSTALL 2", "rg": "KEPT (yours: 14.1)"}
    monkeypatch.setattr(deps, "ensure_one", lambda dep, dry_run: rows[dep["id"]])
    m = {"dependencies": [{"id": "uv", "needed": True}, {"id": "gh", "without": "releases"}, {"id": "rg"}]}
    assert dm.programs(m) == ("WARN", "gh missing (off without it: releases)")
    rows.update(uv="WOULD-UPDATE 0.9 -> 1", gh="PRESENT 2")
    assert dm.programs(m) == ("FAIL", "uv 0.9 -> 1")
    rows.update(uv="PRESENT 1")
    assert dm.programs(m) == ("PASS", "3 checked; yours: rg 14.1")


def test_a_code_index_that_offers_only_its_menu_is_a_failure(machine, monkeypatch):
    """Without its config jcodemunch lists six routing tools, and every agent lost the index without a word."""
    import deps
    import doctor_machine as dm
    import jcodemunch_config
    import places
    m = deps.load_manifest()
    want = len(m["jcodemunch_config"]["keys"]["tool_tier_bundles"]["core"])
    monkeypatch.setattr(places, "which", lambda name: name)
    monkeypatch.setattr(jcodemunch_config, "gaps", lambda: [])
    started = []
    monkeypatch.setattr(dm, "tool_count", lambda command: started.append(command) or 6)
    assert dm.code_index(m, quick=False)[0] == "FAIL"
    assert started[0][1].endswith("hooks/jcodemunch_launcher.py")  # asked the way Claude Code starts it, not the bare program
    monkeypatch.setattr(dm, "tool_count", lambda command: want)
    for code, verdict in ((0, "PASS"), (1, "WARN")):  # the launcher does not fit a version that the user keeps
        monkeypatch.setattr(dm.plat, "run", lambda cmd, code=code, **kw: subprocess.CompletedProcess(cmd, code, "", ""))
        assert dm.code_index(m, quick=False)[0] == verdict
    lost = "jcodemunch runs without the additions of jcodemunch_launcher.py: it can find nobody (LookupError: x)"
    monkeypatch.setattr(dm.plat, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", f"a warning of the tool\n{lost}\n"))
    assert dm.code_index(m, quick=False) == ("WARN", f"{want} tools offered, but {lost}")


def test_the_doctor_counts_the_tools_of_a_real_server_and_leaves_none_running(tmp_path):
    import doctor_machine as dm
    server = tmp_path / "server.py"
    server.write_text("import json, sys\nfor line in sys.stdin:\n    q = json.loads(line)\n    if q.get('id') == 2:\n"
                      "        print(json.dumps({'id': 2, 'result': {'tools': [1, 2, 3]}}), flush=True)\n"
                      f"open({str(tmp_path / 'ended')!r}, 'w').close()\n", encoding="utf-8")
    launcher = tmp_path / "launcher.py"  # like ours on Windows: the server is its child
    launcher.write_text(f"import subprocess, sys\nsubprocess.run([sys.executable, {str(server)!r}])\n", encoding="utf-8")
    assert dm.tool_count([sys.executable, str(launcher)]) == 3
    until = time.monotonic() + 10
    while not (tmp_path / "ended").exists() and time.monotonic() < until:
        time.sleep(0.05)
    assert (tmp_path / "ended").exists()
    assert dm.tool_count([str(tmp_path / "no such program")]) == 0


def test_agents_and_skills_find_every_index_tool_they_name(machine):
    """A tool the short list leaves out is skipped without a message."""
    import re

    import deps
    offered = set(deps.load_manifest()["jcodemunch_config"]["keys"]["tool_tier_bundles"]["core"])
    agents = "".join(f.read_text(encoding="utf-8") for f in (machine.root / "agents").glob("*.md"))
    skills = "".join(f.read_text(encoding="utf-8") for f in (machine.root / "skills").glob("*/SKILL.md"))
    named = set(re.findall(r"mcp__jcodemunch__(\w+)", agents + skills))
    for names in re.findall(r"jcodemunch (?:gives )?((?:`\w+`(?:, and |, | and | or )?)+)", skills):
        named |= set(re.findall(r"`(\w+)`", names))
    assert len(named) > 8 and named - offered == set()


def test_crashed_hooks_are_counted_and_old_ones_forgotten(machine, monkeypatch):
    import doctor_checks as dc
    monkeypatch.setenv("CLAUDE_HOOK_TELEMETRY_DIR", str(machine.home / "telemetry"))
    now = time.time()
    rows = [{"ts": now - 60, "link_id": "after-write", "error": "KeyError: x"}, {"ts": now - 50, "link_id": "after-write", "error": "KeyError: x"},
            {"ts": now - 90000, "link_id": "old", "error": "y"}, {"ts": now, "link_id": "fine", "ms": 3}]
    folder = machine.home / "telemetry"
    cut_off = '{"ts": 1, "error": "Ke\n'  # the computer went down while it was written
    write(folder / f"hook-fires-{time.strftime('%Y%m%d', time.localtime(now))}.jsonl", cut_off + "".join(json.dumps(r) + "\n" for r in rows))
    assert dc.hook_crashes(now) == ("WARN", "after-write 2x (KeyError: x)")


def test_agents_that_ran_on_something_else_than_asked_are_named(machine, monkeypatch):
    """Twelve audits were asked for on the stronger model and answered by the weaker one; the log only held the wish."""
    import doctor_checks as dc
    monkeypatch.delenv("CLAUDE_HOOK_TELEMETRY_DIR", raising=False)
    now, log = time.time(), machine.claude / "hooks" / ".telemetry" / "s1.model-routing.jsonl"

    def spawned(key, asked, answered, age=60):
        rows = [{"event": "asked", "agent": "audit-specialist", "model": asked[0], "effort": asked[1]}]
        rows += [{"event": "answered", "agent": "audit-specialist", "model": answered[0], "effort": answered[1]}] if answered else []
        return "".join(json.dumps({"ts": now - age, "tool_use_id": key, **r}) + "\n" for r in rows)
    fine = spawned("a", ("opus", "high"), ("claude-opus-5-6", "high")) + spawned("b", ("sonnet", "low"), ("claude-sonnet-5-6", "medium"))
    fine += spawned("still running", ("opus", "high"), None) + spawned("old", ("opus", "high"), ("claude-haiku-5-5", None), age=90000)
    fine += spawned("nobody could read its transcript", ("opus", "high"), (None, None))
    fine += json.dumps({"ts": "2026-12-22T08:02:15+00:00", "agent": "x", "model": "opus", "tool_use_id": "version 5"}) + "\n"
    write(log, fine)
    assert dc.agent_models(machine.claude, now) == ("PASS", "2 agents in 24 hours ran on what was asked")
    write(log, fine + spawned("c", ("opus", "high"), ("claude-sonnet-5-6", "high")))
    status, said = dc.agent_models(machine.claude, now)
    assert status == "WARN" and "1 of 3" in said and "asked opus high, got claude-sonnet-5-6 high" in said
    write(log, fine + spawned("d", ("opus", "max"), ("claude-opus-5-6", "xhigh")))  # a cap held it down
    assert dc.agent_models(machine.claude, now)[0] == "WARN"


def test_the_effort_row_tells_the_level_and_what_holds_it_down(machine):
    import doctor_checks as dc
    models = {"claude-opus-5-5": {"effortLevel": "xhigh"}, "claude-opus-5-6": {"effortLevel": "medium"}, "claude-sonnet-5-6": {"effortLevel": "high"}}
    write(machine.claude / "settings.json", {"modelSettings": models})
    assert dc.effort(machine.claude) == ("PASS", "opus-5-6 medium, sonnet-5-6 high; /effort goes up to max")
    write(machine.claude / "settings.json", {"modelSettings": models, "maxEffortLevel": "xhigh"})
    assert "nothing runs above xhigh" in dc.effort(machine.claude)[1]
    write(machine.claude / "settings.json", {"env": {"CLAUDE_CODE_EFFORT_LEVEL": "low"}})
    assert dc.effort(machine.claude)[1] == "Claude Code's own levels; everything runs at low (CLAUDE_CODE_EFFORT_LEVEL)"


def test_a_long_machines_file_and_a_lost_import_are_named(machine):
    import doctor_checks as dc
    write(machine.claude / "CLAUDE.md", "x\n@CLAUDE.machines.local.md\n@gone.md\n")
    assert dc.rules_on_paths(machine.claude) == ("FAIL", "imports nothing can find: gone.md")
    write(machine.claude / "CLAUDE.machines.local.md", "x" * 3001)
    assert dc.machines_file(machine.claude)[0] == "WARN"


def test_a_workflow_that_does_not_parse_fails(machine, monkeypatch):
    import shutil

    import doctor_checks as dc
    node = shutil.which("node", path="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin") or dc.plat.node_exe()
    if not node:
        pytest.skip("no node")
    monkeypatch.setattr(dc.plat, "node_exe", lambda: node)
    write(machine.claude / "workflows" / "good.js", "export const meta = {name: 'x'}\nconst r = await agent('a')\nreturn r\n")
    assert dc.workflows(machine.claude) == ("PASS", "1 workflows")
    write(machine.claude / "workflows" / "bad.js", "const = 1")
    assert dc.workflows(machine.claude) == ("FAIL", "not valid JavaScript: bad.js")


def test_mod_tests_are_tried_twice_and_never_block_an_update(machine, monkeypatch):
    import claude_code
    import doctor_mods
    monkeypatch.setattr(claude_code, "real", lambda *_a: "claude")
    monkeypatch.setattr(claude_code, "version", lambda *_a: "2.1.348")
    answers = [(1, "timed out"), (0, "")]
    assert doctor_mods.check_mod_tests(machine.root, ["mercy"], lambda argv: answers.pop(0))[0] == "PASS"
    assert doctor_mods.check_mod_tests(machine.root, ["mercy"], lambda argv: (1, "expected 1"))[0] == "WARN"
    assert "memory limit" in doctor_mods.check_mod_tests(machine.root, ["mercy"], lambda argv: (137, ""))[1]


def test_a_design_check_without_its_engine_is_named(machine, monkeypatch):
    """hooks/ui-quality-autorun.py says nothing without the engine, so after an upgrade the check was off and nobody knew."""
    import doctor_machine as dm
    monkeypatch.delenv("IMPECCABLE_BIN", raising=False)
    monkeypatch.delenv("IMPECCABLE_HOME", raising=False)
    write(machine.claude / "skills" / "impeccable" / "scripts" / "VERSION", "0.1.51\n")
    assert dm.design_check(machine.claude)[0] == "WARN"
    engine = machine.home / ".impeccable" / "bin" / "0.1.51" / ("impeccable.exe" if os.name == "nt" else "impeccable")
    write(engine, "x")
    write(engine.with_name(engine.name + ".verified"), "x")
    assert dm.design_check(machine.claude) == ("PASS", "engine 0.1.51")


def test_a_check_that_breaks_is_a_row_not_the_end(machine, monkeypatch, capsys):
    import doctor
    monkeypatch.setattr(doctor.dc, "palette", lambda root: 1 / 0)
    monkeypatch.setattr(doctor, "_hook_links", lambda: ("PASS", ""))
    rows = {n: (s, d) for n, s, d in doctor.run(ci=True)}
    assert rows["skills-agents"][0] == "FAIL" and "ZeroDivisionError" in rows["skills-agents"][1] and rows["mods"][0] == "PASS"
