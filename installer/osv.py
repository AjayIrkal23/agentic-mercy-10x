"""osv.py: once a week, or after a lock file changed, look up known holes in the dependencies of the user's repositories.

OSV-Scanner runs against its database on this machine (``--offline-vulnerabilities``), so no package list leaves it. Only
repositories opened in Claude Code in the last 30 days are read, only their lock files, one after the other at low
priority. The result is one sentence per repository in ``state/osv.json`` (``{root: {"at", "line"}}``) for high and critical
findings; the session start shows it in that repository. It never changes a project: ``osv-scanner fix`` can run project
scripts, so nobody here calls it. Pure standard library.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat, safe_git  # noqa: E402
import mcps  # noqa: E402
import places  # noqa: E402

LOCKS = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "go.mod", "uv.lock", "poetry.lock", "requirements.txt"}
WEEK, MONTH = 7 * 86400, 30 * 86400
BUDGET_S = 600


def result_file() -> Path:
    return plat.state_dir() / "osv.json"


def read() -> dict:
    try:
        data = json.loads(result_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def repositories(now: float) -> list[Path]:
    """Repositories Claude Code opened lately: their transcript folder changed in the last month."""
    try:
        known = json.loads(mcps.config_file().read_text(encoding="utf-8")).get("projects") or {}
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    for name in known:
        root = Path(name)
        seen = plat.claude_dir() / "projects" / "".join(c if c.isalnum() else "-" for c in name)
        try:
            if (root / ".git").exists() and now - seen.stat().st_mtime < MONTH:
                out.append(root)
        except OSError:
            continue
    return out


def lock_files(root: Path) -> list[Path]:
    files = (safe_git.run(root, "ls-files", "-z").stdout or "").split("\0")
    return [root / f for f in files if Path(f).name in LOCKS and (root / f).is_file()][:60]


def line(report: dict) -> str:
    """One sentence for the high and critical findings of one report, "" when there is none."""
    bad: dict[str, float] = {}
    for result in report.get("results") or []:
        for pkg in result.get("packages") or []:
            score = max([float(g.get("max_severity") or 0) for g in pkg.get("groups") or []] or [0.0])
            if score >= 7.0:
                name = f"{pkg['package']['name']} {pkg['package']['version']}"
                bad[name] = max(score, bad.get(name, 0.0))
    if not bad:
        return ""
    worst = sorted(bad, key=lambda n: -bad[n])
    return f"{len(bad)} dependencies here have known high or critical holes, first {', '.join(worst[:3])} (osv-scanner)."


def scan(files: list[Path]) -> str:
    args = [a for f in files for a in ("--lockfile", str(f))]
    nice = ["nice", "-n", "19"] if places.which("nice") else []
    cp = plat.run([*nice, "osv-scanner", "scan", "source", "--offline-vulnerabilities", "--download-offline-databases",
                   "--format", "json", *args], timeout=BUDGET_S)
    if cp.returncode not in (0, 1):  # 1: findings
        raise OSError(f"osv-scanner rc={cp.returncode}")
    return line(json.loads(cp.stdout or "{}"))


def weekly(emit, now: float | None = None) -> None:
    if not places.which("osv-scanner"):
        return
    now = time.time() if now is None else now
    known, end = read(), time.monotonic() + BUDGET_S
    for root in repositories(now):
        files, last = lock_files(root), (known.get(str(root)) or {}).get("at", 0)
        if not files or (now - last < WEEK and max(f.stat().st_mtime for f in files) <= last):
            continue
        if time.monotonic() > end:
            break
        try:
            known[str(root)] = {"at": int(now), "line": scan(files)}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            emit("dependencies", root.name, f"SKIP({type(exc).__name__}: {str(exc)[:80]})")
            continue
        plat.atomic_write(result_file(), json.dumps(known, indent=1) + "\n")
