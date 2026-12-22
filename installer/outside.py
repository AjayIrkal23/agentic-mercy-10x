"""outside.py: what earlier installs put outside ~/.claude and the tools folder, and this version takes away again.

``leftovers``: what versions before 6 installed globally (npm, uv tools, the separate graphify environment, their ollama) and what
is now in the tools folder; it goes once nothing runs from it any more. Also what version 5 left in ``~/.claude`` that Claude Code
would go on loading. ``old_lines``: two settings of npm and uv. Pure standard library.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import deps  # noqa: E402
import package  # noqa: E402
import places  # noqa: E402
import receipt  # noqa: E402
import shellpath  # noqa: E402


FILES_V5 = _HERE / "files.v5.json"


def old_lines(*, dry_run: bool = False) -> list[tuple[str, str]]:
    """The first installs of version 6 told npm and uv, for the whole account, to take no package version younger than a week. With that,
    `npm update` and `npm install <package>` went back to older versions and rewrote the lockfile, and uv refused or rewrote every uv.lock
    (npm 11.16 and 12.2, uv 0.13, tried on 2026-12-22). Only the exact line that the receipt names goes; one of the user stays."""
    rows = []
    for name, row in receipt.of("line").items():
        f, line = Path(name), row["line"]
        if shellpath.has_line(f, line):
            if dry_run:
                rows.append((f.name, f"WOULD-REMOVE {line}"))
                continue
            if not shellpath.drop_line(f, line):
                rows.append((f.name, f"WARN(cannot write; take this line out yourself: {line})"))
                continue
            rows.append((f.name, f"REMOVED {line}"))
        if not dry_run:
            receipt.drop("line", name)
    return rows


def _running(needle: str) -> bool:
    """A process still runs from this path (unknown counts as yes)."""
    if plat.IS_WINDOWS:
        cp = plat.run(["powershell", "-NoProfile", "-Command", "Get-Process | ForEach-Object { $_.Path }"], timeout=60)
    else:
        cp = plat.run(["ps", "-Ao", "args="], timeout=30)
    return cp.returncode != 0 or needle.replace("\\", "/").lower() in (cp.stdout or "").replace("\\", "/").lower()


def _uv_tools() -> Path | None:
    out = (plat.run(["uv", "tool", "dir"], timeout=30).stdout or "").strip()
    return Path(out.splitlines()[-1]) if out else None


def _files_of_v5(manifest: dict, dry_run: bool) -> list[str]:
    """Its rules, agents and skills that this version dropped, and the workflows it generated. git takes the first away, but not
    after a ZIP or a shallow clone, and it ignored the second. What somebody edited is theirs. A skill goes as a whole folder to
    ``backups/version-5``, because it may hold files it wrote itself."""
    root, gone = plat.claude_dir(), []
    ours = package._blobs(root) if package.is_repo(root) else (receipt.get("files", "package") or {}).get("sha256") or {}
    for name, known in json.loads(FILES_V5.read_text(encoding="utf-8"))["files"].items():
        # a later version may ship one of them again, with the same text
        if name not in ours and (root / name).is_file() and package._blob(root / name)[:12] in known.split():
            gone.append(name)
    for name in (f"workflows/{n}" for n in manifest["retired"]["workflows"]):
        f = root / name
        if f.is_file() and (f.suffix != ".js" or "by scripts/build_workflows.py" in f.read_text(encoding="utf-8", errors="replace")[:200]):
            gone.append(name)
    for name in [] if dry_run else gone:
        if name.startswith("skills/"):
            keep = root / "backups" / "version-5" / Path(name).parts[1]
            while keep.exists():  # an earlier run was stopped, or somebody brought the skill back
                keep = keep.with_name(keep.name + "-again")
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str((root / name).parent), str(keep))
        else:
            (root / name).unlink()
    return gone


def leftovers(manifest: dict, *, dry_run: bool = False) -> list[tuple[str, str]]:
    """Only on a machine that came from version 5, and only copies whose successor is in place."""
    if not receipt.from_v5() or receipt.get("came-from", "v5").get("cleared"):
        return []
    old, rows, wait = manifest["retired"], [], False
    if files := _files_of_v5(manifest, dry_run):
        rows.append(("files of version 5", f"{'WOULD-REMOVE' if dry_run else 'REMOVED'} {len(files)}, first {files[0]}"))
    base = _uv_tools()
    for name in old["uv_tools"]:
        env = base / name if base else None
        if env is None or not env.is_dir() or not receipt.get("tool", name):
            continue
        if _running(str(env)):
            wait = True
            rows.append((name, "WAITING(an open session still uses the old copy)"))
        elif dry_run:
            rows.append((name, "WOULD-REMOVE the old uv tool"))
        else:
            ok = plat.run(["uv", "tool", "uninstall", name], timeout=120).returncode == 0
            dep = next(d for d in manifest["dependencies"] if d["id"] == name)
            deps.ensure_one(dep)  # uv also deletes the command of the same name; point it at ours again
            rows.append((name, "REMOVED the old uv tool" if ok else "WARN(uv tool uninstall failed)"))
    npm, root = places.which("npm"), None
    if npm:
        out = (plat.run([npm, "root", "-g"], timeout=30).stdout or "").strip()
        root = Path(out.splitlines()[-1]) if out else None
    mine = {}
    for spec in old["npm"]:
        name, _, version = spec.rpartition("@")
        try:
            about = json.loads((root / name / "package.json").read_text(encoding="utf-8")) if root else {}
        except (OSError, ValueError):
            continue
        if about.get("version") == version:  # another version than we installed is the user's
            mine[name] = about["bin"] if isinstance(about.get("bin"), dict) else [name]
    if mine:  # in one go: npm reads the whole global folder each time, up to a minute
        cp = None if dry_run else plat.run([npm, "uninstall", "-g", *mine], timeout=600)
        rows += [(name, "WOULD-REMOVE" if cp is None else "REMOVED" if cp.returncode == 0 else "WARN(npm uninstall failed)") for name in mine]
        if cp is not None:
            for link in (places.bin_dir() / command for commands in mine.values() for command in commands):  # version 5 linked them there
                if link.is_symlink() and not link.exists():
                    link.unlink()
            deps.ensure_one(next(d for d in manifest["dependencies"] if d["source"] == "npm"))  # their commands are free now
    folders = [Path(f).expanduser() for f in old["folders"]]
    ollama = Path.home() / ".local" / "lib" / "ollama"
    if (ollama / ".agentic-mercy-complete").is_file() and receipt.get("tool", "ollama"):
        folders.append(ollama)
    for f in folders:
        if not f.is_dir():
            continue
        if _running(str(f)):
            wait = True
            rows.append((f.name, "WAITING(still in use)"))
            continue
        if not dry_run:
            shutil.rmtree(f, ignore_errors=True)
        rows.append((f.name, "WOULD-REMOVE" if dry_run else "REMOVED"))
    if not wait and not dry_run and not any("WARN" in s for _, s in rows):
        receipt.add("came-from", "v5", cleared=True)
    return rows
