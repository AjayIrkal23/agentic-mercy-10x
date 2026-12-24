"""Inside a Claude Code session, which the daily run is, ``claude mcp add-json ... -`` is refused: a server goes as an argument there, a key
never does, and nothing is removed that cannot be added again."""
import json
import shlex

import pytest
import realclaude
from ccfakes import cc  # noqa: F401 (a fixture)

MARKS = ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION")


@pytest.fixture
def session(cc, monkeypatch):  # noqa: F811
    for name in MARKS:
        monkeypatch.setenv(name, "1")
    return cc


@pytest.mark.parametrize("mark", MARKS)  # 2.1.358 refuses with the second; the first alone is what a session is known by
def test_a_session_registers_and_updates_the_servers_that_hold_no_key(cc, monkeypatch, mark):  # noqa: F811
    monkeypatch.setenv(mark, "1")
    first = cc.mcp()
    assert set(first.values()) == {"ADDED"} and set(cc.servers()) == set(first)
    now = cc.servers()
    old = {"graphify": {**now["graphify"], "env": {"GRAPHIFY_MAX_CONTEXTS": "4"}},  # forms of an earlier release
           # a path is no key, although the name in it has one
           "playwright": {**now["playwright"], "args": ["/opt/mickey/npm/0ld/node_modules/@playwright/mcp/cli.js", "--browser", "chromium"]}}
    for name, entry in old.items():
        cc.put(**{name: entry})
        cc.receipt.add("mcp", name, hash=cc.mcps._hash(entry))
    said = cc.mcp()
    assert said["graphify"].startswith("UPDATED") and said["playwright"].startswith("UPDATED")
    assert cc.servers()["graphify"]["env"]["GRAPHIFY_MAX_CONTEXTS"] == "1"


@pytest.mark.parametrize("name, held", [
    ("context7", {"headers": {"Authorization": "Bearer EXAMPLE-secret"}}),
    ("graphify", {"env": {"MY_OWN": "EXAMPLE-secret"}}),
    ("jcodemunch", {"env": {"OPENAI_API_KEY": "EXAMPLE-secret"}}),  # the new entry has our dummy again, so the old one could not come back
    ("openart", {"url": "https://mcp.openart.ai/mcp?key=EXAMPLE-secret"}),
])
def test_an_entry_with_a_key_stays_until_a_terminal_replaces_it(session, monkeypatch, name, held):
    session.mcp()
    now = session.servers()[name]
    old = {**now, "alwaysLoad": not now["alwaysLoad"], **held, "env": {**now.get("env", {}), **held.get("env", {})}}
    session.put(**{name: old})
    session.receipt.add("mcp", name, hash=session.mcps._hash(old))
    said = session.mcp()
    assert "normal terminal" in said[name] and session.servers()[name] == old
    assert ("mcp", "remove", "--scope", "user", name) not in session.calls
    assert "EXAMPLE" not in json.dumps([said, session.calls, session.receipt.items()])
    for mark in MARKS:
        monkeypatch.delenv(mark)
    assert session.mcp()[name].startswith("UPDATED")


def test_a_new_server_with_a_key_is_left_for_a_terminal(session, monkeypatch):
    monkeypatch.setenv("CONTEXT7_API_KEY", "EXAMPLE-secret")
    said = session.mcp()
    assert "normal terminal" in said["context7"] and "context7" not in session.servers() and said["openart"] == "ADDED"
    assert "EXAMPLE" not in json.dumps([said, session.calls, session.receipt.items()])


def test_the_doctor_does_not_fail_what_only_a_terminal_can_do(session, monkeypatch):
    """The daily run is a session: a FAIL row here took a release back that nothing was wrong with, and blocked it."""
    import doctor_machine
    monkeypatch.setenv("CONTEXT7_API_KEY", "EXAMPLE-secret")
    for name in MARKS:
        monkeypatch.delenv(name)
    session.mcp()  # everything registered, from a terminal
    for name in MARKS:
        monkeypatch.setenv(name, "1")
    now = session.servers()["context7"]
    old = {**now, "alwaysLoad": not now["alwaysLoad"]}  # as a release changes an entry that holds a key
    session.put(context7=old)
    session.receipt.add("mcp", "context7", hash=session.mcps._hash(old))
    status, said = doctor_machine.servers()
    assert status == "WARN" and "normal terminal" in said, said
    session.put(context7=None)  # and a server that is not there yet
    session.receipt.drop("mcp", "context7")
    status, said = doctor_machine.servers()
    assert status == "WARN" and "context7: WARN" in said, said
    for name in MARKS:
        monkeypatch.delenv(name)
    assert doctor_machine.servers()[0] == "FAIL"  # from a terminal it can be done, so until then it is missing
    assert "EXAMPLE" not in said


@pytest.mark.skipif(not realclaude.PROGRAM, reason="needs Linux, bubblewrap and Claude Code")
def test_the_real_program_takes_the_servers_from_inside_a_session(tmp_path):
    """The program itself, without network, in a home of its own: it refused every server, after the old entry was removed."""
    box = realclaude.Box(tmp_path)
    config = box.home / ".claude.json"
    keyed = {"type": "http", "url": "https://mcp.context7.com/mcp", "headers": {"Authorization": f"Bearer {realclaude.KEY}"}, "alwaysLoad": False}
    plain = {"type": "http", "url": "https://mcp.openart.ai/mcp", "alwaysLoad": True}
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "mcpServers": {"context7": keyed, "openart": plain}}), encoding="utf-8")
    script = tmp_path / "one pass.py"
    script.write_text(f"import json, sys\nsys.path[:0] = [{str(realclaude.ROOT / 'installer')!r}, {str(realclaude.ROOT / 'hooks')!r}]\n"
                      "import mcps, receipt\nreceipt.add('came-from', 'v5')\nprint('ROWS ' + json.dumps(dict(mcps.ensure())))\n", encoding="utf-8")

    def run(marks: str) -> tuple[dict, dict]:
        out = box.run(f"{marks} python3 -B {shlex.quote(str(script))}", timeout=45)
        rows = next(line[5:] for line in out.splitlines() if line.startswith("ROWS "))
        return json.loads(rows), json.loads(config.read_text(encoding="utf-8"))["mcpServers"]

    said, servers = run("CLAUDECODE=1 CLAUDE_CODE_CHILD_SESSION=1")
    assert said["graphify"] == said["playwright"] == "ADDED" and said["openart"].startswith("UPDATED"), said
    assert servers["openart"]["alwaysLoad"] is False and {"graphify", "playwright"} <= set(servers)
    assert "normal terminal" in said["context7"] and servers["context7"] == keyed
    said, servers = run("")  # a normal terminal: the key goes on standard input
    assert said["context7"].startswith("UPDATED"), said
    assert servers["context7"]["headers"] == keyed["headers"] and servers["context7"]["alwaysLoad"] is True
