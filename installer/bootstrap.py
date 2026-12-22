#!/usr/bin/env python3
"""bootstrap.py: from a clone anywhere to an installed ``~/.claude``. Every entry (install.sh, install.cmd, install.py) ends here.

Claude Code reads only ``~/.claude`` (or ``$CLAUDE_CONFIG_DIR``), so the package's files go there first (``package``) and the
installer starts again from there. Then it runs in the browser page, or in the console with ``--headless`` or where there is
no screen. ``--ci`` does everything inside the package folder and only plans what would reach the network or the rest of
the machine. There are no other options: the user starts one command and answers nothing. Pure standard library.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
for _p in (str(_SRC / "installer"), str(_SRC / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MOVED = "AGENTIC_MERCY_RELOCATED"
OPTIONS = {"--ci", "--headless"}


def has_screen() -> bool:
    """A browser page helps only where one can open."""
    import places  # noqa: PLC0415
    if places.os_name() != "linux":
        return not os.environ.get("SSH_CONNECTION")
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def headless(ci: bool) -> int:
    import selfheal  # noqa: PLC0415
    from lib import platform as plat  # noqa: PLC0415
    res = selfheal.install(plat.claude_dir(), ci=ci)
    what = "plan" if ci else "install"
    print(f"\n{what}: {'OK' if res['success'] else 'INCOMPLETE: ' + ', '.join(res['fails'])}" + ("; nothing outside the package "
          "folder was changed" if ci else ""))
    if res["todo"]:
        print("\n" + "\n".join(res["todo"]))
    return 0 if res["success"] else 1


def main(argv: list[str]) -> int:
    if any(a not in OPTIONS for a in argv):
        print("Usage: install.sh [--headless | --ci]. Health: python3 check.py. Remove everything: python3 installer/uninstall.py",
              file=sys.stderr)
        return 2
    try:  # a pipe or an ssh log should show each line when it happens
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)  # type: ignore[union-attr]
    except (AttributeError, ValueError, OSError):
        pass
    from lib import platform as plat  # noqa: PLC0415
    import lock  # noqa: PLC0415
    import package  # noqa: PLC0415
    import winpath  # noqa: PLC0415
    winpath.scrub_sandbox_env()
    target = plat.claude_dir().resolve()
    with lock.hold(target / "state" / "install.lock") as mine:
        if not mine:
            print(lock.BUSY, file=sys.stderr)
            return 1
        if _SRC != target and os.environ.get(MOVED) != "1":
            print(f"Installing into {target}")
            try:
                package.place(_SRC, target)
            except (package.Refused, OSError) as why:
                print(f"\n{why}" + ("" if isinstance(why, package.Refused) else "\nNot finished. When that is solved, run this again."), file=sys.stderr)
                return 1
            env = {**os.environ, MOVED: "1"}
            if target != (Path.home() / ".claude").resolve():
                env["CLAUDE_CONFIG_DIR"] = str(target)
            return subprocess.call([sys.executable, str(target / "install.py"), *argv], env=env)
        if argv or not has_screen():
            return headless("--ci" in argv)
        import ui  # noqa: PLC0415
        return ui.main()


if __name__ == "__main__":
    import places  # noqa: PLC0415
    places.leave_project()
    raise SystemExit(main(sys.argv[1:]))
