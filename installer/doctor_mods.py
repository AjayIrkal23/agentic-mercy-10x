"""doctor_mods.py: doctor rows about the Claude Code mods in ``mods/``.

``mods``       the files keep their contract, and Claude Code accepts them (``claude plugin validate``).
``mod-tests``  their own tests against the Claude Code that is installed: it updates itself, so a mod that passed before the
               release can fail here. A new install pass cannot repair that, therefore WARN. One retry, because the engine's
               fixed five seconds per test run out on a busy machine.
Pure standard library; the runner can be replaced in a test.
"""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from typing import Callable

import claude_code

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
ROLLOUT_OFF = "hooks modules are turned off"  # what `claude plugin test` says while Anthropic's switch is off
KILLED = (-9, 137)  # the kernel took it: the commands of all sessions share one memory limit


def _run(argv: list[str]) -> tuple[int, str]:
    try:
        cp = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace", timeout=300, check=False)
        return cp.returncode, (cp.stdout or "") + (cp.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, f"{type(exc).__name__}: {exc}"


def _validator(root: Path):
    spec = importlib.util.spec_from_file_location("validate_mods", root / "scripts" / "validate_mods.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def check_mods(root: Path, mods: list[str], ci: bool) -> tuple[str, str]:
    if not mods:
        return SKIP, "none switched on"
    check, problems = _validator(root), []
    for mod in mods:
        hard, _soft = check.static_problems(mod, root)
        if not hard and not ci and claude_code.real():
            hard = check.cli_problems(mod, strict=False, run_tests=False, root=root)
        problems += [f"{mod}: {p}" for p in hard]
    return (FAIL, "; ".join(problems)[:240]) if problems else (PASS, ", ".join(mods))


def check_mod_tests(root: Path, mods: list[str], run: Callable = _run) -> tuple[str, str]:
    claude = claude_code.real()
    if not mods or not claude:
        return SKIP, "no claude program to run them with" if mods else "none switched on"
    bad = []
    for mod in mods:
        cmd = [claude, "plugin", "test", str(Path(root) / "mods" / mod)]
        rc, out = run(cmd)
        if rc != 0 and ROLLOUT_OFF not in out:
            rc, out = run(cmd)
        if ROLLOUT_OFF in out:
            return WARN, "Claude Code has mods switched off on this account for now, so none of them loads"
        if rc in KILLED:
            return WARN, "stopped by the memory limit; ask again when less is running"
        if rc != 0:
            bad.append(f"{mod}: " + " | ".join(out.strip().splitlines()[-2:])[:160])
    return (WARN, "fail with this Claude Code: " + "; ".join(bad)) if bad else (PASS, f"pass with Claude Code {claude_code.version()}")
