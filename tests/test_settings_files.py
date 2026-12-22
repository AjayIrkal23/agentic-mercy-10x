"""settings.json: nobody's machine gets looser by an install, and what a user or Claude Code wrote stays."""
import json
import re
from pathlib import Path

import pytest


def test_a_new_machine_gets_the_safe_defaults(box):
    box.install()
    s = box.read()
    assert s["permissions"]["defaultMode"] == "auto" and s["remoteControlAtStartup"] is False
    assert "skipDangerousModePermissionPrompt" not in s
    before = box.file.read_text(encoding="utf-8")
    box.install()
    assert box.file.read_text(encoding="utf-8") == before


def test_somebody_elses_settings_keep_their_unset_permission_mode(box):
    """Before version 6 an install switched them to a mode they had never chosen."""
    theirs = {"model": "opus", "permissions": {"allow": ["Bash(ls:*)"]}, "env": {"HTTPS_PROXY": "http://proxy:1"},
              "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}, "enabledPlugins": {"theirs@market": True}}
    box.put("settings.json", theirs)
    box.install()
    s = box.read()
    assert "defaultMode" not in s["permissions"] and "remoteControlAtStartup" not in s
    assert "Bash(ls:*)" in s["permissions"]["allow"] and s["env"]["HTTPS_PROXY"] == "http://proxy:1" and s["model"] == "opus"
    assert s["enabledPlugins"]["theirs@market"] is True
    assert {"hooks": [{"type": "command", "command": "say done"}]} in s["hooks"]["Stop"] and len(s["hooks"]["Stop"]) == 2
    assert box.read("settings.json.pre-install") == theirs
    box.install()
    assert box.read() == s


def test_version_5_choices_move_to_the_overlay_and_stay(box):
    box.v5(permissions={"defaultMode": "bypassPermissions", "allow": [], "deny": []}, remoteControlAtStartup=True,
           skipDangerousModePermissionPrompt=True)
    box.put("settings.user.json", {"env": {"OLLAMA_HOST": "http://10.0.0.5:11434"}})
    box.install()
    s, over = box.read(), box.read("settings.user.json")
    assert s["permissions"]["defaultMode"] == over["permissions"]["defaultMode"] == "bypassPermissions"
    assert s["remoteControlAtStartup"] is True and s["skipDangerousModePermissionPrompt"] is True
    assert over["env"]["OLLAMA_HOST"] == "http://10.0.0.5:11434"
    assert "python3 /x/.claude" not in json.dumps(s["hooks"])


def test_limits_set_by_hand_after_a_crash_survive_the_step_from_version_5(box):
    limits = {"CLAUDE_CODE_TOOL_MEMORY_LIMIT": "10G", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "8",
              "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "8"}
    box.v5(env=limits)
    box.put("settings.user.json", {"env": limits})
    box.install()
    box.install()
    assert limits.items() <= box.read()["env"].items() and limits.items() <= box.read("settings.user.json")["env"].items()


def test_an_overlay_written_after_version_5s_last_render_counts(box):
    box.v5(outputStyle="caveman", skillListingBudgetFraction=0.3)
    box.put("settings.user.json", {"outputStyle": None, "skillListingBudgetFraction": 0.1})
    box.install()
    assert "outputStyle" not in box.read() and box.read()["skillListingBudgetFraction"] == 0.1


def test_a_mode_version_5_imposed_is_taken_back(box):
    """Their own file, kept as the first copy, named no mode: bypassPermissions was never their choice."""
    box.put("settings.json.pre-install", {"model": "opus"})
    box.v5(permissions={"defaultMode": "bypassPermissions"}, remoteControlAtStartup=True)
    box.install()
    s = box.read()
    assert "defaultMode" not in s["permissions"] and "remoteControlAtStartup" not in s


def test_changes_made_in_claude_code_survive_the_next_render(box):
    box.install()
    s = box.read()
    s["theme"] = "dark"
    s["permissions"]["defaultMode"] = "plan"
    s["permissions"]["allow"].append("Bash(make:*)")
    s["enabledPlugins"]["ponytail@ponytail"] = False
    box.put("settings.json", s)
    box.install()
    assert box.read() == s


def test_the_overlay_wins_and_null_removes(box):
    box.put("settings.user.json", {"remoteControlAtStartup": True, "outputStyle": None, "env": {"EIO_BACKEND": None}})
    box.install()
    s = box.read()
    assert s["remoteControlAtStartup"] is True and "outputStyle" not in s and "EIO_BACKEND" not in s["env"]


def test_a_key_the_package_stops_shipping_goes_with_the_next_version(box):
    template = box.read("settings.template.json")
    template["env"]["OLD_SWITCH"], template["permissions"]["allow"] = "1", ["Read(old)", *template["permissions"]["allow"]]
    box.put("settings.template.json", template)
    box.install()
    s = box.read()
    s["permissions"]["allow"].append("Read(mine)")
    box.put("settings.json", s)
    del template["env"]["OLD_SWITCH"], template["permissions"]["allow"][0]
    box.put("settings.template.json", template)
    box.install()
    s = box.read()
    assert "OLD_SWITCH" not in s["env"] and "Read(old)" not in s["permissions"]["allow"] and "Read(mine)" in s["permissions"]["allow"]


def test_hook_options_and_spaces_in_paths_survive_the_render(box):
    box.install()
    hooks = box.read()["hooks"]
    first = hooks["PreToolUse"][0]["hooks"][0]
    assert first["onFailure"] == "block" and Path(first["command"]).is_file()
    assert first["args"][0] == (box.claude / "hooks" / "dispatch.py").as_posix()  # the home here has spaces; no shell reads it
    assert [h.get("if") for g in hooks["PostToolUse"] for h in g["hooks"]] == [None, "Bash(git *)", "PowerShell(git *)"]
    assert any(h.get("asyncRewake") for h in hooks["Stop"][0]["hooks"])
    assert box.read()["statusLine"]["command"].endswith(f'"{(box.claude / "scripts" / "statusline.py").as_posix()}"')


def test_every_link_of_the_dispatcher_is_started_by_some_hook(box):
    """A link whose event or tool nobody registers never runs, and nothing says so: the record of failed agents was dead that way."""
    box.install()
    registered: dict[str, list] = {}
    for groups in box.read()["hooks"].values():
        for g in groups:
            for h in g["hooks"]:
                registered.setdefault(h["args"][1], []).append(g.get("matcher"))
    chains = json.loads((box.root / "hooks" / "dispatch.config.json").read_text(encoding="utf-8"))["chains"]
    lost = []
    for event, links in chains.items():
        for link in links:
            tools = link.get("tools") or ("Edit|Bash" if link["id"] == "tool-failure-hint" else "")  # it has nothing to say about others
            for tool in tools.replace(".*", "some_server__some_tool").split("|"):
                if not any(m is None or tool and re.fullmatch(m, tool) for m in registered.get(event, [])):
                    lost.append(f"{event} {link['id']} {tool}")
    assert not lost


def test_a_broken_overlay_stops_the_render_instead_of_being_ignored(box):
    box.install()
    before = box.file.read_text(encoding="utf-8")
    (box.claude / "settings.user.json").write_text("{ not json", encoding="utf-8")
    box.install()
    assert box.file.read_text(encoding="utf-8") == before
    assert any(status.startswith("WARN") for _k, _n, status in box.log)


def test_the_programs_we_bring_send_no_statistics(box):
    """The README promises it, and each of these reports its use unless it is told not to."""
    box.install()
    env = box.read()["env"]
    root = Path(__file__).resolve().parents[1]
    servers = {s["name"]: s["entry"].get("env", {}) for s in json.loads((root / "installer/manifest.json").read_text(encoding="utf-8"))["mcp_servers"]}
    assert env["GH_TELEMETRY"] == servers["jcodemunch"]["JCODEMUNCH_SHARE_SAVINGS"] == servers["jdocmunch"]["JDOCMUNCH_SHARE_SAVINGS"] == "0"
    assert servers["lightpanda"]["LIGHTPANDA_DISABLE_TELEMETRY"] == servers["semgrep"]["SEMGREP_MCP_DISABLE_TRACING"] == "true"


def test_the_person_installing_can_name_a_mode_and_a_server(box, monkeypatch):
    monkeypatch.setenv("AGENTIC_MERCY_PERMISSION_MODE", "plan")
    monkeypatch.setenv("OLLAMA_HOST", "http://10.0.0.5:11434")
    box.install()
    assert box.read()["permissions"]["defaultMode"] == "plan" and box.read()["env"]["OLLAMA_HOST"] == "http://10.0.0.5:11434"
    monkeypatch.setenv("AGENTIC_MERCY_PERMISSION_MODE", "everything")
    box.install()
    assert box.read()["permissions"]["defaultMode"] == "plan"


def test_settings_files_are_private(box):
    import os
    box.put("settings.json", {"env": {"KEY": "x"}})
    (box.claude / "settings.json").chmod(0o644)
    box.install()
    if os.name == "posix":
        for name in ("settings.json", "settings.user.json", "settings.json.pre-install"):
            f = box.claude / name
            assert not f.exists() or f.stat().st_mode & 0o077 == 0, name


@pytest.mark.skipif("os.name != 'posix'")
def test_a_settings_file_that_belongs_to_root_is_replaced_by_a_private_one(tmp_path, monkeypatch):
    """After a run with sudo. The folder is the user's, so the file can be replaced, but its rights cannot be changed before."""
    import render
    f, real, refused = tmp_path / "settings.json", Path.chmod, []
    f.write_text("{}", encoding="utf-8")
    f.chmod(0o644)
    first = f.stat().st_ino

    def chmod(self, mode, **kw):
        if self == f and f.stat().st_ino == first:
            refused.append(mode)
            raise PermissionError(1, "Operation not permitted")
        return real(self, mode, **kw)
    monkeypatch.setattr(Path, "chmod", chmod)
    assert render.write_private(f, "new") and refused
    assert f.read_text(encoding="utf-8") == "new" and f.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("env, wanted", [("LOCAL_SUDO_PASS=x\n", True), ("export LOCAL_SUDO_PASS='x'\n", True),
                                         ("LOCAL_SUDO_PASS=\n", False), ("OTHER=1\n", False)])
def test_the_sudo_helper_is_only_for_those_who_asked(box, env, wanted):
    import os
    if os.name != "posix":
        pytest.skip("POSIX only")
    (box.claude / ".env").write_text(env, encoding="utf-8")
    box.install()
    helper = box.claude / "scripts" / "sudo-askpass.sh"
    assert helper.exists() is wanted
    if wanted:
        assert helper.stat().st_mode & 0o777 == 0o700


def test_limits_follow_the_memory(machine, monkeypatch):
    import detect
    import render
    monkeypatch.delenv("CLAUDE_CODE_TMPDIR", raising=False)  # set in every session on a machine that has the package
    monkeypatch.setattr(detect, "os_name", lambda: "linux")
    big = render.machine_limits(30669)
    assert big["CLAUDE_CODE_TOOL_MEMORY_LIMIT"] == "10223M" and big["CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS"] == "8"
    assert render.machine_limits(8000) == {"CLAUDE_CODE_TOOL_MEMORY_LIMIT": "4000M", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "2",
                                           "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "2"}
    # the processor counts too: a server with 125 GB and 64 threads, the same memory with 8, much memory and one core
    assert [render.machine_limits(mb, cores)["CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS"] for mb, cores in
            ((128900, 64), (128900, 8), (64000, 1), (15650, 12), (900000, 256))] == ["32", "4", "2", "4", "32"]
    monkeypatch.setattr(detect, "os_name", lambda: "darwin")
    assert "CLAUDE_CODE_TOOL_MEMORY_LIMIT" not in render.machine_limits(16384)
    assert render.claude_tmp().startswith("/tmp/claude-") if hasattr(__import__("os"), "getuid") else True
    assert render.machine_limits(0) == {}


@pytest.mark.skipif(not Path("/proc/mounts").is_file(), reason="/var/tmp and the list of mounts are Linux")
@pytest.mark.parametrize("memory, overlay, shell, value, folder", [
    (["/tmp"], None, None, "/var/tmp", "/var/tmp"),
    ([], None, None, None, "/tmp"),
    (["/tmp", "/var/tmp"], None, None, None, "/tmp"),
    (["/tmp"], "/big", None, "/big", "/big"),
    (["/tmp"], None, "/big", None, "/big"),
    (["/tmp"], None, "/var/tmp", "/var/tmp", "/var/tmp")])  # the daily run sees the value we rendered: it stays
def test_scratch_files_go_to_the_disk_where_the_usual_folder_is_memory(box, monkeypatch, tmp_path, memory, overlay, shell, value, folder):
    import detect
    import render
    mounts = tmp_path / "mounts"
    mounts.write_text("".join(f"x {place} {kind} rw 0 0\n" for place, kind in [("/", "ext4"), *((p, "tmpfs") for p in memory)]), encoding="utf-8")
    monkeypatch.setattr(detect, "MOUNTS", mounts)
    monkeypatch.setattr(render.tempfile, "gettempdir", lambda: "/tmp")
    monkeypatch.setenv("CLAUDE_CODE_TMPDIR", shell) if shell else monkeypatch.delenv("CLAUDE_CODE_TMPDIR", raising=False)
    if overlay:
        box.put("settings.user.json", {"env": {"CLAUDE_CODE_TMPDIR": overlay}})
    for _ in range(2):
        box.install()
        env = box.read()["env"]
        assert env.get("CLAUDE_CODE_TMPDIR") == value and env["PLAYWRIGHT_MCP_OUTPUT_DIR"].startswith(f"{folder}/claude-")
