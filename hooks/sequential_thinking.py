#!/usr/bin/env python3
"""sequential_thinking.py: the MCP server `sequential-thinking` with its one tool, `sequentialthinking`.

The owner wants work that is not trivial taken step by step, always and in every project (docs/DIRECTIVES.md). Name and arguments of the tool are
those of the reference server of the Model Context Protocol, but this is written new: that one keeps a Node process of 50 MB beside every session,
writes the thoughts into the log and describes itself in 1,100 tokens, which every session and every agent pays for.

It holds steps and decisions, not reasoning. Claude's reasoning is not meant to be written out, and its own safeguard ends an answer that is asked to:
"think it through with this tool" stopped the first answer of two pieces of work out of two (2026-12-22). So every text that names the tool asks for
the step and what was decided. Steps are counted, never stored.
"""
from __future__ import annotations

import json
import sys

LONGEST = 80  # words of one step before the reminder; 38 was the middle in 311 calls of the old server
_INT = {"type": "integer", "minimum": 1}
TOOL = {
    "name": "sequentialthinking",
    "description": (
        "Keeps the steps of a piece of work in order: a plan, a design, a bug, a review, a change that touches several places. One call is one step. "
        "Say in a sentence or two what this step settles: what to check next, what was decided, what an earlier step got wrong. Conclusions only; the "
        "reasoning behind them does not belong here, and a full plan goes into the reply or a file. Change `totalThoughts` as the work turns out "
        "longer or shorter, revise or branch when a step was wrong, and stop when nothing is open."),
    "inputSchema": {
        "type": "object",
        "properties": {
            "thought": {"type": "string", "description": "What this step settles, in a sentence or two"},
            "nextThoughtNeeded": {"type": "boolean", "description": "Whether another step follows"},
            "thoughtNumber": _INT,
            "totalThoughts": {**_INT, "description": "Your estimate; it may change"},
            "isRevision": {"type": "boolean"},
            "revisesThought": {**_INT, "description": "Which step this one corrects"},
            "branchFromThought": _INT,
            "branchId": {"type": "string"},
            "needsMoreThoughts": {"type": "boolean"},
        },
        "required": ["thought", "nextThoughtNeeded", "thoughtNumber", "totalThoughts"],
    },
    "annotations": {"title": "Sequential thinking", "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
}
REMINDER = "That was long for one step. A sentence or two with what it settles is enough; a full plan goes into the reply or a file."


def _number(value: object, default: int) -> int:
    try:
        return max(1, int(str(value)))
    except ValueError:
        return default


class Server:
    def __init__(self) -> None:
        self.count = 0
        self.branches: dict[str, int] = {}

    def think(self, args: dict) -> dict:
        thought = str(args.get("thought") or "").strip()
        if not thought:
            return {"content": [{"type": "text", "text": "`thought` is missing: say this one step in a sentence or two."}], "isError": True}
        self.count += 1
        if args.get("branchId") and args.get("branchFromThought"):
            name = str(args["branchId"])[:80]
            self.branches[name] = self.branches.get(name, 0) + 1
        number = _number(args.get("thoughtNumber"), self.count)
        answer = {"thoughtNumber": number, "totalThoughts": max(number, _number(args.get("totalThoughts"), number)),
                  "nextThoughtNeeded": str(args.get("nextThoughtNeeded")).lower() == "true", "branches": list(self.branches), "thoughtHistoryLength": self.count}
        if len(thought.split()) > LONGEST:
            answer["note"] = REMINDER
        return {"content": [{"type": "text", "text": json.dumps(answer)}]}

    def answer(self, message: dict) -> "dict | None":
        """The reply to one message, None for a notification."""
        if "id" not in message or "method" not in message:
            return None
        method, params = message["method"], message.get("params") or {}
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        if method == "initialize":
            result = {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "sequential-thinking", "version": "1.0.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [TOOL]}
        elif method == "tools/call" and params.get("name") == TOOL["name"]:
            args = params.get("arguments")
            result = self.think(args if isinstance(args, dict) else {})
        else:
            return {**reply, "error": {"code": -32601, "message": f"not offered here: {method}"}}
        return {**reply, "result": result}


def main() -> int:
    server = Server()
    for line in sys.stdin.buffer:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        for one in message if isinstance(message, list) else [message]:
            reply = server.answer(one) if isinstance(one, dict) else None
            if reply is not None:
                sys.stdout.buffer.write(json.dumps(reply).encode("utf-8") + b"\n")
                sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
