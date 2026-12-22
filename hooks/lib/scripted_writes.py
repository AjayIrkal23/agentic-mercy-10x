"""scripted_writes.py: the files that a small program names itself where it writes them, for `shell_writes.py`.

    python(code)        followed from the top: variables, joined paths, loops over a written-out list, its own functions with their arguments. Nothing is run
    javascript(code)    a literal, or a variable that only ever holds literals

A name with an unknown part (an argument, the environment, a search for files) is left out, and so is a file that the program only reads.
"""
from __future__ import annotations

import ast
import os
import re
import warnings

MOST, LONGEST, CALLS = 40, 1000, 5000  # values of one name; characters of a path; calls that are followed
_JOINS = {"Path", "join", "str", "abspath", "realpath", "normpath", "expanduser"}
_LISTS = (ast.List, ast.Tuple, ast.Set)
_JS_WRITE = re.compile(r"\b(?:(?:write|append)File(?:Sync)?|Bun\.write)\(\s*(?:([\"'`])([^\"'`$\n]{1,300})\1|([A-Za-z_]\w{0,60}))\s*,")
_JS_TEXT = re.compile(r"([\"'`])([^\"'`$\n]{1,300})\1\s*,?\s*")


class _Program:
    """`env` holds what a name stands for: a list of texts, or a written-out list as it stands in the code."""

    def __init__(self) -> None:
        self.named: list[str] = []
        self.tasks: dict[str, ast.FunctionDef] = {}  # its own functions
        self.calls: dict[ast.AST, list] = {}
        self.left, self.moved = CALLS, False

    def texts(self, node: "ast.AST | None", env: dict) -> list[str]:
        """Every text this expression can be; none when a part is unknown."""
        if isinstance(node, ast.Name):
            held = env.get(node.id)
            return held if isinstance(held, list) else []
        if isinstance(node, ast.Constant):
            return [node.value] if isinstance(node.value, str) else []
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            return self.joined([node.left, node.right], env, isinstance(node.op, ast.Div))
        if isinstance(node, ast.JoinedStr):
            return self.joined([v.value if isinstance(v, ast.FormattedValue) else v for v in node.values], env, False)
        if isinstance(node, ast.Call):
            name = _name(node.func)
            return self.joined(node.args, env, True) if node.args and name in _JOINS else {"home": ["~"], "cwd": ["."], "getcwd": ["."]}.get(name, [])
        return []

    def joined(self, parts: list, env: dict, path: bool) -> list[str]:
        out = [""]
        for part in parts:
            out = [os.path.join(a, b) if path else a + b for b in self.texts(part, env) for a in out if len(a) + len(b) < LONGEST][:MOST]
        return out

    def bind(self, target: ast.AST, values: list, env: dict, seen_from: dict) -> None:
        """`target` stands for one of `values` from here on."""
        if isinstance(target, ast.Name):
            held = [seen_from.get(v.id) if isinstance(v, ast.Name) else v for v in values]
            env[target.id] = held[0] if len(held) == 1 and isinstance(held[0], _LISTS) else [t for v in values[:MOST] for t in self.texts(v, seen_from)][:MOST]
        elif isinstance(target, (ast.Tuple, ast.List)):
            rows = [v.elts for v in values if isinstance(v, (ast.Tuple, ast.List)) and len(v.elts) == len(target.elts)]
            for i, part in enumerate(target.elts):
                self.bind(part, [row[i] for row in rows], env, seen_from)

    def run(self, body: list, env: dict) -> None:
        for node in body:
            if isinstance(node, ast.FunctionDef):
                self.tasks[node.name] = node
                continue
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.expr, ast.withitem)):
                    self.look(child, env)
            if isinstance(node, ast.For):
                over = env.get(node.iter.id) if isinstance(node.iter, ast.Name) else node.iter
                self.bind(node.target, over.elts if isinstance(over, _LISTS) else [], env, env)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                for target in getattr(node, "targets", None) or [node.target]:
                    self.bind(target, [None if isinstance(node, ast.AugAssign) else node.value], env, env)
            for part in ("body", "orelse", "finalbody"):
                self.run(getattr(node, part, None) or [], env)

    def look(self, node: ast.AST, env: dict) -> None:
        """Every call in this expression."""
        if node not in self.calls:
            self.calls[node] = [n for n in ast.walk(node) if isinstance(n, ast.Call)]
        for call in self.calls[node]:
            self.left -= 1
            name, args = _name(call.func), call.args
            if self.left < 0:
                return
            if name == "chdir":
                self.moved = True
            elif name in ("write_text", "write_bytes"):
                self.named += self.texts(getattr(call.func, "value", None), env)
            elif name == "open" and args:
                mode = next((k.value for k in call.keywords if k.arg == "mode"), args[1] if len(args) > 1 else None)
                self.named += self.texts(args[0], env) if isinstance(mode, ast.Constant) and re.search("[wax+]", str(mode.value)) else []
            elif name in self.tasks and isinstance(call.func, ast.Name):  # not `re.sub`
                task, inside = self.tasks.pop(name), dict(env)  # out while it runs, so nothing calls itself
                for one, value in zip(task.args.args, args):
                    self.bind(ast.Name(one.arg), [value], inside, env)
                self.run(task.body, inside)
                self.tasks[name] = task


def _name(func: ast.AST) -> str:
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""


def python(code: str) -> list[str]:
    program = _Program()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # `"\d"` in somebody's script
            program.run(ast.parse(code).body, {})
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        pass
    return [name for name in dict.fromkeys(program.named) if not program.moved or os.path.isabs(os.path.expanduser(name))]


def javascript(code: str) -> list[str]:
    named = []
    for _, literal, name in _JS_WRITE.findall(code)[:MOST]:
        given = re.findall(rf"(?<![\w.$]){name}\s{{0,9}}=(?![=>])\s{{0,9}}([^\n;]*)", code) if name else []
        held = [_JS_TEXT.fullmatch(value) for value in given]
        named += [literal] if literal else [m[2] for m in held] if all(held) else []
    return [*dict.fromkeys(named)]


__all__ = ["python", "javascript"]
