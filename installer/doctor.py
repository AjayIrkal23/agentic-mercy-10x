#!/usr/bin/env python3
"""doctor.py: the one answer to "is this machine healthy?". ``check.py``, the installer, the daily run and updates all ask here.

    python3 check.py            the rows, for people
    doctor.py --json            the same for programs: [{"name", "status", "detail"}] (self_update of older versions reads it)
    doctor.py --quick           without the slow ones (mod tests, starting servers)
    doctor.py --ci              only what can be known without the machine around the package

Exit 1 when a row says FAIL. FAIL means broken, and a new install pass can repair it. WARN means it works, but something
is switched off, missing by choice, or waits for the user. Reads only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Callable

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks"), str(_ROOT / "hooks" / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import claude_code  # noqa: E402
import deps  # noqa: E402
import doctor_checks as dc  # noqa: E402
import doctor_hook  # noqa: E402
import doctor_host  # noqa: E402
import doctor_machine as dm  # noqa: E402
import doctor_mods  # noqa: E402
import doctor_oomguard  # noqa: E402
import places  # noqa: E402

Row = tuple[str, str, str]


def _hook_links() -> tuple[str, str]:
    """Every link of the dispatcher starts, answers in time and prints what Claude Code can read."""
    before = os.environ.get("CLAUDE_HOOK_DOCTOR")
    os.environ["CLAUDE_HOOK_DOCTOR"] = "1"  # links that change something do nothing
    try:
        spec = importlib.util.spec_from_file_location("link_doctor", _ROOT / "hooks" / "tools" / "link-doctor.py")
        mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        passed, failed, rows = mod.run_doctor()
        bad = [r[1] for r in rows if not (r[2] == "PASS" or r[2].startswith(("SKIP", "WARN")))]
        return ("FAIL" if failed else "PASS"), f"{passed} of {passed + failed} links answer" + (f"; broken: {', '.join(bad)}" if bad else "")
    finally:
        if before is None:
            os.environ.pop("CLAUDE_HOOK_DOCTOR", None)
        else:
            os.environ["CLAUDE_HOOK_DOCTOR"] = before


def run(*, ci: bool = False, quick: bool = False, root: Path = _ROOT) -> list[Row]:
    m = deps.load_manifest()
    places.put_on_path()  # judged as the installer sees it, not as an editor without the user's shell does
    mods = [x for x in m["mods"]["enabled"] if isinstance(x, str)]
    checks: list[tuple[str, Callable[[], tuple[str, str]]]] = [
        ("package", lambda: dc.package_version(root)),
        ("instructions", lambda: dc.rules_on_paths(root)),
        ("settings", lambda: dc.settings(root)),
        ("permissions", lambda: dc.permissions(root)),
        ("limits", lambda: dc.limits(root)),
        ("effort", lambda: dc.effort(root)),
        ("hook-command", lambda: doctor_hook.check_hook_command(root)),
        ("statusline", lambda: doctor_hook.check_statusline(root)),
        ("hook-links", _hook_links),
        ("skills-agents", lambda: dc.palette(root)),
        ("workflows", lambda: dc.workflows(root)),
        ("mods", lambda: doctor_mods.check_mods(root, mods, ci)),
    ]
    if not ci:
        checks += [
            ("programs", lambda: dm.programs(m)),
            ("skill-programs", dm.skill_programs),
            ("design-check", lambda: dm.design_check(root)),
            ("path", dm.path_row),
            ("whiteboard", dm.whiteboard),
            ("servers", dm.servers),
            ("plugins", lambda: dm.plugin_rows(m)),
            ("code-index", lambda: dm.code_index(m, quick)),
            ("index-coverage", lambda: dc.index_coverage(root)),
            ("local-models", lambda: dm.models(m)),
            ("hook-crashes", dc.hook_crashes),
            ("agent-models", lambda: dc.agent_models(root)),
            ("machines-file", lambda: dc.machines_file(root)),
            ("secret-files", lambda: doctor_host.check_secret_perms(plat.claude_dir())),
        ]
        if not quick:
            checks += [("skills", lambda: dc.skills(root)), ("mod-tests", lambda: doctor_mods.check_mod_tests(root, mods))]
    rows: list[Row] = []
    for name, fn in checks:
        try:
            rows.append((name, *fn()))
        except Exception as exc:  # noqa: BLE001 - a broken check is a finding, not the end of the doctor
            rows.append((name, "FAIL", f"the check itself broke: {type(exc).__name__}: {str(exc)[:160]}"))
    # an update takes a whole release back for every new FAIL, also the updater of older versions; the board is an extra and not worth that
    rows = [(n, "WARN" if (n, s) == ("whiteboard", "FAIL") else s, d) for n, s, d in rows]
    if not ci and places.os_name() == "linux":  # the guard is systemd's
        rows += [r for r in doctor_oomguard.rows(root) if r[1] != "SKIP"]
    return rows


def show(rows: list[Row]) -> None:
    mark = {"PASS": "ok  ", "WARN": "!   ", "SKIP": "-   ", "FAIL": "FAIL"}
    print(f"Claude Code {claude_code.version() or 'not found'}, package in {_ROOT}")
    for name, status, detail in rows:
        print(f"  {mark.get(status, status)} {name:16s} {detail}")
    n = {s: sum(1 for r in rows if r[1] == s) for s in mark}
    print(f"{n['PASS']} ok, {n['WARN']} to know, {n['SKIP']} not checked, {n['FAIL']} broken"
          + ("  -> python3 install.py repairs what is broken" if n["FAIL"] else ""))


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except (AttributeError, ValueError, OSError):
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for flag in ("--ci", "--quick", "--json"):
        ap.add_argument(flag, action="store_true")
    a = ap.parse_args(argv)
    rows = run(ci=a.ci, quick=a.quick)
    if a.json:
        print(json.dumps([{"name": n, "status": s, "detail": d} for n, s, d in rows]))
    else:
        show(rows)
    return 1 if any(r[1] == "FAIL" for r in rows) else 0


if __name__ == "__main__":
    places.leave_project()
    raise SystemExit(main(sys.argv[1:]))
