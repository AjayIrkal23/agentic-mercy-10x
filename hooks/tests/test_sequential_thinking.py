"""The server behind `sequentialthinking`: it speaks MCP over standard input and output, and it keeps a thought short."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1]
STEP = {"thought": "The date filter runs before the time zone shift.", "nextThoughtNeeded": True, "thoughtNumber": 1, "totalThoughts": 3}


def talk(*messages: object) -> list[dict]:
    lines = "".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages)
    p = subprocess.run([sys.executable, str(HOOKS / "sequential_thinking.py")], input=lines.encode("utf-8"), capture_output=True, timeout=20)
    assert p.returncode == 0 and p.stderr == b"", p.stderr  # nothing of a thought reaches a log
    return [json.loads(row) for row in p.stdout.decode("utf-8").splitlines()]


def call(n: int, **args: object) -> dict:
    return {"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": "sequentialthinking", "arguments": args}}


def said(reply: dict) -> dict:
    return json.loads(reply["result"]["content"][0]["text"])


def test_a_session_connects_lists_the_tool_and_thinks():
    start = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}}}
    hello, tools, first, second = talk(start, {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                       call(2, **STEP), call(3, **{**STEP, "thoughtNumber": 4, "nextThoughtNeeded": False}))
    assert hello["result"]["protocolVersion"] == "2025-11-25" and "tools" in hello["result"]["capabilities"]
    [tool] = tools["result"]["tools"]
    assert tool["name"] == "sequentialthinking" and set(tool["inputSchema"]["required"]) == set(STEP)
    assert said(first) == {"thoughtNumber": 1, "totalThoughts": 3, "nextThoughtNeeded": True, "branches": [], "thoughtHistoryLength": 1}
    assert said(second)["totalThoughts"] == 4 and said(second)["nextThoughtNeeded"] is False


def test_a_written_out_plan_is_answered_with_a_reminder():
    short, long = talk(call(1, **STEP), call(2, **{**STEP, "thought": "word " * 150}))
    assert "note" not in said(short) and "reply or a file" in said(long)["note"]


def test_no_text_of_ours_asks_for_reasoning_to_be_written_out():
    """Claude's safeguard ends such an answer. "Think it through with the tool" stopped two of two pieces of real work at the first step."""
    hooks = [re.search(r'^THINK = "(.+?)"', (HOOKS / name).read_text(encoding="utf-8"), re.M).group(1) for name in ("prompt_hook.py", "subagent-context.py")]
    [rule] = re.findall(r"^- `sequentialthinking`.*(?:\n  .*)*", (HOOKS.parent / "CLAUDE.md").read_text(encoding="utf-8"), re.M)
    for text in (*hooks, rule):
        assert "`sequentialthinking`" in text and not re.search(r"(?i)\bthink|\breason|\bthought", text), text


def test_branches_and_values_sent_as_text_are_understood():
    one, two = talk(call(1, thought="Try the index.", nextThoughtNeeded="true", thoughtNumber="2", totalThoughts="5", branchFromThought=1, branchId="b"),
                    call(2, thought="", nextThoughtNeeded=True, thoughtNumber=1, totalThoughts=1))
    assert said(one)["branches"] == ["b"] and said(one)["thoughtNumber"] == 2 and said(one)["nextThoughtNeeded"] is True
    assert two["result"]["isError"] is True


def test_noise_does_not_end_the_server():
    unknown, ping = talk("not json", "[]", "7", {"jsonrpc": "2.0", "id": 5, "method": "resources/list"}, {"jsonrpc": "2.0", "id": 6, "method": "ping"})
    assert unknown["error"]["code"] == -32601 and ping["result"] == {}


def test_every_session_pays_little_for_it():
    [tools] = talk({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(json.dumps(tools["result"])) < 1900  # the reference server: 5,400 characters
