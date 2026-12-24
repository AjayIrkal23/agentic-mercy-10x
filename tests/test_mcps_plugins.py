"""Servers: ours follow the package, what the user changed, added or removed stays. (Plugins: `test_plugins.py`.)"""
import json
import re

import pytest
from ccfakes import cc  # noqa: F401 (a fixture)


def test_a_new_machine_gets_every_server_and_a_second_run_changes_nothing(cc):
    first = cc.mcp()
    assert set(first.values()) == {"ADDED"} and set(cc.servers()) == set(first)
    assert set(cc.mcp().values()) == {"PRESENT"}


def test_the_servers_for_code_are_there_at_the_start_and_the_others_on_demand(cc):
    """A hidden tool is not used: graphify and jdocmunch had no call in two weeks while only their names were shown."""
    cc.receipt.add("came-from", "v5")
    cc.put(graphify={"type": "stdio", "command": "python3", "args": ["/x/hooks/graphify_launcher.py"], "alwaysLoad": False})
    cc.mcp()
    assert {n for n, e in cc.servers().items() if e["alwaysLoad"]} == {"jcodemunch", "jdocmunch", "graphify", "context7", "semgrep"}


def test_a_cut_list_still_holds_every_tool_our_agents_name(cc):
    """These servers offer their tools at the start of every session and agent, so tools nobody uses are switched off. A tool that an
    agent names and does not get is skipped without a message."""
    env = {s["name"]: s["entry"].get("env") or {} for s in cc.manifest["mcp_servers"]}
    off = {"jdocmunch": set(env["jdocmunch"]["JDOCMUNCH_DISABLED_TOOLS"].split(",")),
           "semgrep": {k.removesuffix("_DISABLED").lower() for k, v in env["semgrep"].items() if k.endswith("_DISABLED") and v == "true"}}
    texts = "".join(f.read_text(encoding="utf-8") for part in ("agents", "workflows") for f in (cc.root / part).glob("*.*") if f.is_file())
    for server, hidden in off.items():
        named = set(re.findall(rf"mcp__{server}__(\w+)", texts))
        assert named and hidden and not named & hidden, server


THINK, NPX = "sequential-thinking", "@modelcontextprotocol/server-sequential-thinking"


def _npx(spec, start=("npx",), **env):
    return {"type": "stdio", "command": start[0], "args": [*start[1:], "-y", spec], "env": env, "alwaysLoad": True}


def _of_six(cc, python="/usr/bin/python3"):
    """The entry that 6.0.0 to 6.0.6 registered."""
    return {"type": "stdio", "command": python, "args": [f"{cc.claude.as_posix()}/hooks/sequential_thinking.py"], "env": {}, "alwaysLoad": True}


@pytest.mark.parametrize("start", [("npx",), ("cmd", "/c", "npx")])  # the second on Windows
@pytest.mark.parametrize("spec", [NPX + "@2026.8.31", NPX])  # versions 2.5 to 4.2 named no version
def test_sequential_thinking_of_the_versions_before_6_goes(cc, start, spec):
    cc.receipt.add("came-from", "v5")
    cc.put(**{THINK: _npx(spec, start)})
    assert cc.mcp()[THINK].startswith("REMOVED") and THINK not in cc.servers()
    assert THINK not in cc.mcp() and THINK not in cc.servers()


@pytest.mark.parametrize("python", ["/usr/bin/python3", "D:\\Ann Lee\\Python\\python.exe"])
@pytest.mark.parametrize("row", [{"found": False}, {"found": True}, None])  # registered by 6; seen by it after `state/` was emptied; no receipt now
def test_sequential_thinking_of_version_6_goes(cc, python, row):
    entry = _of_six(cc, python)
    cc.put(**{THINK: entry})
    if row:
        cc.receipt.add("mcp", THINK, hash=cc.mcps._hash(entry), **row)
    assert cc.mcp()[THINK].startswith("REMOVED") and THINK not in cc.servers()


def test_a_server_that_a_way_back_registered_again_goes_again(cc):
    """`self_update` goes back through the old installer, which adds what it ships. The next release must not take that for the user's wish."""
    entry = _of_six(cc)
    for _release in range(2):
        cc.put(**{THINK: entry})
        cc.receipt.add("mcp", THINK, hash=cc.mcps._hash(entry))
        assert cc.mcp()[THINK].startswith("REMOVED") and THINK not in cc.servers()


def _written(cc) -> str:
    return "".join(f.read_text(encoding="utf-8") for f in (cc.claude / "state").rglob("*") if f.is_file())


def test_a_server_that_goes_leaves_no_key_of_the_user_behind(cc):
    """Its whole entry went into the receipt, with every variable and header the user had put into it."""
    entry = {**_of_six(cc), "env": {"MY_TOKEN": "EXAMPLE-secret"}, "headers": {"Authorization": "Bearer EXAMPLE-secret"}}
    cc.put(**{THINK: entry})
    cc.receipt.add("mcp", THINK, hash=cc.mcps._hash(entry))
    assert cc.mcp()[THINK].startswith("REMOVED")
    assert "EXAMPLE" not in _written(cc) and cc.receipt.taken_away("mcp", THINK)


@pytest.mark.parametrize("program", ["claude", ""])  # also where Claude Code is not found
def test_a_key_that_an_earlier_version_wrote_down_goes_with_the_next_pass(cc, monkeypatch, program):
    monkeypatch.setattr(cc.mcps.claude_code, "real", lambda *_a: program)
    cc.receipt.add("removed", f"mcp {THINK}", entry=_npx(NPX, MY_TOKEN="EXAMPLE-secret"), why="old")
    cc.receipt.add("removed", "plugin x@y")
    before = _written(cc)
    cc.mcp(dry_run=True)
    assert _written(cc) == before  # the doctor writes nothing
    cc.mcp()
    assert "EXAMPLE" not in _written(cc) and cc.receipt.get("removed", f"mcp {THINK}")["why"] == "old" and cc.receipt.taken_away("plugin", "x@y")
    cc.put(**{THINK: _of_six(cc)})  # the user wants it back
    assert THINK not in cc.mcp() and THINK in cc.servers()


@pytest.mark.parametrize("theirs", [_npx(NPX + "@latest"), _npx(NPX, DISABLE_THOUGHT_LOGGING="true")])
def test_a_sequential_thinking_the_user_made_stays_on_a_machine_of_version_5_too(cc, theirs):
    cc.receipt.add("came-from", "v5")
    cc.put(**{THINK: theirs})
    assert THINK not in cc.mcp() and cc.servers()[THINK] == theirs


@pytest.mark.parametrize("name, theirs", [
    ("context7", {"type": "http", "url": "https://mcp.context7.com/mcp", "headers": {"CONTEXT7_API_KEY": "their key"}}),
    ("semgrep", {"type": "stdio", "command": "semgrep", "args": ["mcp"], "env": {}}),
    (THINK, {"type": "stdio", "command": "npx", "args": ["-y", NPX + "@2025.12.18"]}),
    (THINK, {"type": "stdio", "command": "npx", "args": ["-y", NPX]}),
    ("memory", {"type": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory@2026.7.4"], "env": {"MEMORY_FILE_PATH": "/x"}})])
def test_a_strangers_server_with_the_name_of_ours_stays_theirs(cc, name, theirs):
    """These are the forms their makers document. We took them for our own of version 5, and after the uninstall they were gone, with the key."""
    import uninstall
    cc.put(**{name: theirs})
    assert cc.mcp().get(name, "KEPT (yours)") == "KEPT (yours)" and cc.servers()[name] == theirs
    for _what, do in uninstall.servers():
        do()
    assert cc.servers() == {name: theirs}


def test_ours_is_known_without_the_receipt_too(cc):
    """Somebody emptied `state/`. The next version of our own entry has to replace it all the same."""
    cc.mcp()
    now = cc.servers()
    cc.put(graphify={**now["graphify"], "env": {"OLD": "1"}, "alwaysLoad": False})
    cc.receipt.drop("mcp", "graphify")
    assert cc.mcp()["graphify"].startswith("UPDATED")


def test_a_server_of_an_older_version_is_brought_forward_and_keeps_the_users_variables(cc):
    cc.receipt.add("came-from", "v5")
    cc.put(jcodemunch={"type": "stdio", "command": "jcodemunch-mcp", "args": [], "env": {"MY_OWN": "1"}, "alwaysLoad": True})
    assert cc.mcp()["jcodemunch"].startswith("UPDATED")
    assert cc.servers()["jcodemunch"]["env"]["MY_OWN"] == "1"


def test_lightpanda_gets_a_patient_watchdog_where_it_is_registered_already_too(cc, monkeypatch):
    """With its own 30 seconds, one hang of the computer costs a full core until the session ends. The doctor calls the old
    registration broken, so the next repair replaces it, whether version 5 or an earlier run of this installer made it."""
    if cc.places.os_name() == "windows":
        pytest.skip("no Windows build")
    import doctor_machine
    monkeypatch.setattr(doctor_machine.claude_code, "real", lambda *_a: "claude")
    cc.receipt.add("came-from", "v5")
    cc.mcp()
    old = {**cc.servers()["lightpanda"], "args": ["mcp"]}
    for listed in (True, False):
        cc.put(lightpanda=old)
        cc.receipt.drop("mcp", "lightpanda")
        if listed:
            cc.receipt.add("mcp", "lightpanda", hash=cc.mcps._hash(old))
        status, said = doctor_machine.servers()
        assert status == "FAIL" and "lightpanda: WOULD-UPDATE" in said
        assert cc.mcp()["lightpanda"].startswith("UPDATED") and doctor_machine.servers()[0] == "PASS"
        args = cc.servers()["lightpanda"]["args"]
        assert args[0] == "mcp" and int(args[args.index("--watchdog-ms") + 1]) >= 600000


def test_a_server_the_user_changed_or_removed_stays_that_way(cc):
    cc.mcp()
    mine = {"type": "stdio", "command": "/my/own/playwright", "args": ["--mine"]}
    rows = cc.servers()
    del rows["semgrep"]
    cc.home.joinpath(".claude.json").write_text(json.dumps({"mcpServers": {**rows, "playwright": mine, "own": mine}}), encoding="utf-8")
    said = cc.mcp()
    assert said["playwright"] == "KEPT (you changed this entry)" and said["semgrep"] == "SKIP(you removed it)"
    assert cc.servers()["playwright"] == cc.servers()["own"] == mine and "semgrep" not in cc.servers()


def test_a_refused_change_leaves_the_old_server_registered(cc):
    old = {"type": "stdio", "command": "jcodemunch-mcp", "args": [], "alwaysLoad": True}
    cc.receipt.add("came-from", "v5")
    cc.put(jcodemunch=old)
    cc.refuse.add("remove")
    assert cc.mcp()["jcodemunch"] == "WARN(could not remove the old entry; unchanged)"
    assert cc.servers()["jcodemunch"] == old


def test_a_retired_server_goes_once_and_only_in_our_form(cc):
    ours = {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory@2026.7.4"]}
    cc.receipt.add("came-from", "v5")
    cc.put(memory=ours, github={"type": "http", "url": "https://api.githubcopilot.com/mcp/"})
    said = cc.mcp()
    assert said["memory"].startswith("REMOVED") and "github" not in said and "github" in cc.servers()
    cc.put(memory=ours)  # the user wants it back
    assert "memory" not in cc.mcp() and "memory" in cc.servers()


def test_the_health_check_names_a_server_that_is_off_in_a_project_and_leaves_it_off(cc):
    """`/mcp` switches a server off for one folder. The check said "registered", and sessions in that folder missed the tools without a word."""
    import doctor_machine
    cc.mcp()
    projects = {str(cc.home): {"disabledMcpServers": ["graphify", "own"]}, "/x": {"disabledMcpServers": []}, "/y": {}}
    config = cc.mcps.config_file()
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "projects": projects}), encoding="utf-8")
    before = config.read_bytes()
    status, said = doctor_machine.servers()
    assert status == "PASS" and said.endswith("; graphify switched off for ~") and config.read_bytes() == before


def test_an_api_key_moves_on_and_is_never_shown(cc, monkeypatch):
    monkeypatch.setenv("CONTEXT7_API_KEY", "ctx7-secret")
    said = cc.mcp()
    assert cc.servers()["context7"]["headers"]["Authorization"] == "Bearer ctx7-secret"
    monkeypatch.delenv("CONTEXT7_API_KEY")
    assert cc.mcp()["context7"] == "PRESENT"
    assert "secret" not in json.dumps([said, cc.calls, cc.receipt.items()])
