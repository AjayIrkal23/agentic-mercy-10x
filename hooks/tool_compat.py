"""tool_compat.py: which tools run a command and which write a file. On Windows Claude Code has a `PowerShell` tool beside `Bash`; `Monitor` runs a command in
the background and reports its lines."""
from __future__ import annotations

SHELL_TOOLS = frozenset({"Bash", "PowerShell", "Monitor"})
WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})


def is_shell_tool(name: str) -> bool:
    return name in SHELL_TOOLS


def is_write_tool(name: str) -> bool:
    return name in WRITE_TOOLS
