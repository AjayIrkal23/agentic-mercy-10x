#!/usr/bin/env python3
"""uninstall.py: take the package off this machine again.

    python3 installer/uninstall.py            what would go and what stays
    python3 installer/uninstall.py --apply    do it

Only what the receipt names as ours goes: servers, plugins and marketplaces in Claude Code, the commands in ``~/.local/bin``
with the tools folder behind them, services, the lines in shell and package files, the package's own files. A thing the user
changed since then stays and is named. Files the first install replaced come back. Conversations, memory, notes, settings
of the user, the drawings of the whiteboard and Claude Code itself are never touched. Pure standard library.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Callable

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import deps  # noqa: E402
import excalidraw_setup  # noqa: E402
import landing  # noqa: E402
import lock  # noqa: E402
import mcps  # noqa: E402
import package  # noqa: E402
import places  # noqa: E402
import plugins  # noqa: E402
import receipt  # noqa: E402
import render  # noqa: E402
import settings_file  # noqa: E402
import settings_merge  # noqa: E402
import shellpath  # noqa: E402

Step = tuple[str, Callable[[], object]]


def servers() -> list[Step]:
    out: list[Step] = []
    live = mcps.live()
    for name, row in receipt.of("mcp").items():
        if name not in live or row.get("found"):
            continue
        if mcps.is_ours(name, live[name], "(?!)"):
            out.append((f"MCP server {name}", lambda n=name: mcps._claude("remove", "--scope", "user", n) == 0))
        else:
            out.append((f"stays: MCP server {name}, you changed it", lambda: True))
    return out


def claude_plugins() -> list[Step]:
    have = plugins.listed() or {}
    mine = [p for p, row in receipt.of("plugin").items() if p in have and not row.get("found")]
    out: list[Step] = [(f"plugin {p} (its data stays)", lambda p=p: plugins._claude("uninstall", p, "--scope", "user", "--keep-data").returncode == 0)
                       for p in mine]
    others = {p.split("@")[1] for p in have if p not in mine}
    return out + [(f"marketplace {m}", lambda m=m: plugins._claude("marketplace", "remove", m).returncode == 0)
                  for m in receipt.of("marketplace") if m not in others]


def services() -> list[Step]:
    out: list[Step] = []
    for name in receipt.of("unit"):
        f = Path(name)
        if excalidraw_setup.taken_over(f):
            out.append((f"stays: the whiteboard's service {f}, you made it yours", lambda: True))
        elif f.is_file():
            out.append((f"service file {f}", lambda f=f: _stop(f)))
    out += excalidraw_setup.remove(plat.run, services=False)  # after its service: the command, the menu entry, the Windows login item
    if excalidraw_setup.board.data_dir().is_dir():
        out.append((f"stays: your drawings in {excalidraw_setup.board.data_dir()}", lambda: True))
    if plat.IS_WINDOWS:
        import windows  # noqa: PLC0415
        out.append(("entries in the user's PATH and the ollama autostart", lambda: windows.remove_environment() is None))
    out += [(f"stays: logins of {u} keep their services after logout (loginctl disable-linger ends that)", lambda: True)
            for u in receipt.of("linger")]
    return out


def _stop(f: Path) -> bool:
    if f.suffix == ".plist":
        import macos  # noqa: PLC0415
        macos.stop_agent(f)
        return True
    if f.suffix in (".service", ".timer"):
        plat.run(["systemctl", "--user", "disable", "--now", f.name], timeout=60)
    f.unlink(missing_ok=True)
    plat.run(["systemctl", "--user", "daemon-reload"], timeout=30)
    return True


def lines() -> list[Step]:
    out: list[Step] = [(f"the PATH block in {f}", lambda f=f, r=row: shellpath.remove(Path(f), bool(r.get("created"))))
                       for f, row in receipt.of("block").items() if shellpath.has_line(Path(f), shellpath.BEGIN)]
    return out + [(f"the line `{row['line']}` in {f}", lambda f=f, ln=row["line"]: shellpath.drop_line(Path(f), ln))
                  for f, row in receipt.of("line").items() if shellpath.has_line(Path(f), row["line"])]


def programs() -> list[Step]:
    """Commands that lead into our tools folder, then what we put there. What the user had before comes back; what is not from us stays."""
    tools, aside = places.tools_dir(), places.tools_dir() / "replaced"
    if not tools.is_dir():
        return []
    links = [p for row in receipt.of("tool").values() for p in map(Path, row.get("paths") or []) if places.ours(p) and p.is_symlink()]
    made = {d["id"] for d in deps.load_manifest()["dependencies"]} | set(receipt.of("tool")) | {"py", "npm", "cache", "bin"}
    if not plat.IS_WINDOWS:  # there, python.org's installer registered it, and its folder alone would leave a broken program
        made.add("python")
    left = [p for p in tools.iterdir() if p.name not in made and p != aside]
    left += [p for p in (aside.iterdir() if aside.is_dir() else []) if p.name not in {link.name for link in links}]

    def go() -> bool:
        for link in links:
            places.unpoint(link.name, give_back=True)
        for name in made:
            shutil.rmtree(tools / name, ignore_errors=True)
        for folder in (aside, tools):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        return not [name for name in made if (tools / name).exists()]
    names = ", ".join(sorted(link.name for link in links))
    why = {"python": "a program like any other now; Windows' settings remove it"}
    return [(f"stays: {p}, {why.get(p.name, 'not from us')}", lambda: True) for p in sorted(left)] + [
        (f"our programs in {tools}" + (f" and the commands {names}" if names else ""), go)]


def settings(root: Path) -> list[Step]:
    """Back to the first copy, or the present file without our part."""
    live, first, base = root / "settings.json", root / settings_file.FIRST_COPY, render.base_file(root / "settings.json")
    if not live.is_file():
        return []
    theirs = first.is_file() and not settings_merge.is_ours(render.read_json(first))

    def go() -> bool:
        if theirs:
            return plat.atomic_write(live, first.read_text(encoding="utf-8"))
        rendered = render.read_json(base) if base.is_file() else {}
        rest = settings_merge.merge(rendered, {}, render.read_json(live))
        rest.pop("statusLine", None) if settings_merge.STATUSLINE in str(rest.get("statusLine") or "") else None
        return plat.atomic_write(live, render.dump({k: v for k, v in rest.items() if v not in ({}, [])}))
    return [("settings.json " + (f"goes back to {first.name}" if theirs else "keeps only your own entries"), go)]


def _fold(folder: Path, to: str) -> None:
    """The one link again that ``package._unfold`` found here, unless something of theirs lies in the folder by now."""
    shutil.rmtree(folder / "__pycache__", ignore_errors=True)
    things = list(folder.iterdir()) if folder.is_dir() and not folder.is_symlink() else []
    if folder.is_symlink() or any(not p.is_symlink() or os.readlink(p) != package.inside(to, p.name) for p in things):
        return
    for p in things:
        p.unlink()
    if folder.exists():
        folder.rmdir()
    folder.symlink_to(to)


def only_here(root: Path) -> bool:
    """The repository in ``root`` holds commits or stashes that are neither ours nor on a server: work of the user."""
    ours = [c for c in receipt.of("commit") if package.git(root, "cat-file", "-e", c).returncode == 0]
    more = package.git(root, "rev-list", "--count", "HEAD", "--branches", "--not", "--remotes", "--tags", *ours)
    return (more.stdout or "").strip() != "0" or package.git(root, "rev-parse", "--quiet", "--verify", "refs/stash").returncode == 0


def files(root: Path) -> list[Step]:
    if package.is_repo(root):
        mine = [f for f in package._blobs(root)]
        changed = set(package.edits(root))
    else:
        known = (receipt.get("files", "package") or {}).get("sha256") or {}
        mine, changed = list(known), {f for f, h in known.items() if (root / f).is_file() and package._sha(root / f) != h}
    kept = [Path(row["path"]) for row in receipt.of("backup").values() if Path(row["path"]).is_dir()]
    theirs = package.is_repo(root) and only_here(root)

    def go() -> bool:
        live = root / "settings.json"
        if live.is_file() and settings_merge.is_ours(render.read_json(live)):
            return False  # it still starts our hooks: without their files, Claude Code would block every prompt
        repo = package.is_repo(root)
        for rel in mine:
            if rel not in changed:
                (root / rel).unlink(missing_ok=True)
        for rel in sorted(mine, reverse=True):
            landing.drop_empty((root / rel).parent, root)
        for folder in sorted(kept):  # the oldest first: it holds what was there before us
            for f in [p for p in folder.rglob("*") if p.is_file()]:
                target = root / f.relative_to(folder)
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, target)
        for name, row in receipt.of("link").items():  # it was a link, mostly into their dotfiles; what they changed there since stays there
            f, there = root / name, (root / name).parent / row["to"]
            if name not in changed and f.is_file() and not f.is_symlink() and there.is_file():
                f.unlink()
                f.symlink_to(row["to"])
        for name, row in sorted(receipt.of("folder").items(), reverse=True):  # inner folders first
            _fold(root / name, row["to"])
        if repo and not changed and not theirs:
            shutil.rmtree(root / ".git", ignore_errors=True)
        receipt.path().unlink(missing_ok=True)
        return True
    out: list[Step] = [(f"stays: {f}, you changed it", lambda: True) for f in sorted(changed)]
    if theirs:
        out.append((f"stays: {root / '.git'}, it holds commits or stashes that are nowhere else", lambda: True))
    note = f"; {sum(1 for k in kept for p in k.rglob('*') if p.is_file())} replaced files of yours come back" if kept else ""
    return out + [(f"{len(set(mine) - changed)} files of the package in {root}{note}", go)]


def plan(root: Path) -> list[Step]:
    """In this order: what needs Claude Code and our programs goes before them, the package's own files go last."""
    return servers() + claude_plugins() + services() + lines() + settings(root) + programs() + files(root)


def main(argv: list[str]) -> int:
    if argv not in ([], ["--dry-run"], ["--apply"]):
        print(__doc__, file=sys.stderr)
        return 2
    root = plat.claude_dir().resolve()
    if _ROOT != root:
        print(f"This copy is not the installed one; run {root / 'installer' / 'uninstall.py'}", file=sys.stderr)
        return 1
    with lock.hold() as mine:
        if not mine:
            print(lock.BUSY, file=sys.stderr)
            return 1
        steps, failed = plan(root), 0
        for what, go in steps:
            if argv != ["--apply"] or what.startswith("stays:"):
                print(f"  {what}")
                continue
            try:
                ok = go()
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                ok, what = False, f"{what}: {exc}"
            failed += not ok
            print(f"  {'removed' if ok else 'NOT REMOVED'}: {what}")
    if argv != ["--apply"]:
        print("\nNothing was changed. Your conversations, memory, state/ and settings.user.json would stay, and so would Claude Code.\n"
              "To do it: python3 installer/uninstall.py --apply")
    return 1 if failed else 0


if __name__ == "__main__":
    places.leave_project()
    raise SystemExit(main(sys.argv[1:]))
