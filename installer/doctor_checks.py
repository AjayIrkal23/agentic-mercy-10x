"""doctor_checks.py: doctor rows about the package itself: its version, its settings, and the parts sessions read.

Each function returns ``(status, detail)``. Status: PASS, WARN (works, something is off or missing by choice), FAIL (the
installer can and must repair it), SKIP. Pure standard library.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import package
import receipt
import releases
import render
import self_update
import settings_merge
from lib import platform as plat  # package put hooks/ on sys.path

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
MACHINES_MAX = 3000  # characters; every session reads this file
DAY = 86400
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def package_version(root: Path) -> tuple[str, str]:
    """Which version runs, and whether anything keeps the next one away."""
    version = package.version(root)
    if not package.is_repo(root):
        return WARN, f"{version}, a copy without git: it does not update itself; run the installer of a newer version for that"
    notes = []
    if changed := package.edits(root):
        notes.append(f"{len(changed)} file(s) edited here, for example {changed[0]}: updates wait")
    if left := self_update.taken_back(root):
        notes.append(left)
    if not releases.keys(root).is_file():
        notes.append("no release key yet: updates are not looked for")
    return (WARN if notes else PASS), f"{version} ({package.head(root)[:9]}), updates: {self_update.mode(root)}" + (
        "; " + "; ".join(notes) if notes else "")


def settings(root: Path) -> tuple[str, str]:
    if not (root / "settings.json").is_file():
        return FAIL, "settings.json is missing"
    ok, msg = render.check(root / "settings.template.json", root / "settings.user.json", root / "settings.json")
    return (PASS if ok else FAIL), msg


def permissions(root: Path) -> tuple[str, str]:
    try:
        data = render.read_json(root / "settings.json")
    except (OSError, ValueError):
        return SKIP, "no settings.json"
    mode = (data.get("permissions") or {}).get("defaultMode") or "Claude Code's own default"
    remote = "on" if data.get("remoteControlAtStartup") else "off"
    return PASS, f"mode {mode}, remote control at start {remote}"


def limits(root: Path) -> tuple[str, str]:
    try:
        env = render.read_json(root / "settings.json").get("env") or {}
    except (OSError, ValueError):
        return SKIP, "no settings.json"
    names = ("CLAUDE_CODE_TOOL_MEMORY_LIMIT", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS", "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS")
    memory, agents, workflow = (env.get(n, "Claude Code's default") for n in names)
    return PASS, f"commands {memory}, agents {agents}, workflow agents {workflow}"


def effort(root: Path) -> tuple[str, str]:
    """The level the newest model of each family starts with, and what keeps `/effort max` from working."""
    try:
        data = render.read_json(root / "settings.json")
    except (OSError, ValueError):
        return SKIP, "no settings.json"
    saved = settings_merge.efforts(data)
    newest: dict[str, str] = {}
    for name in sorted(filter(settings_merge.model_id, saved), key=settings_merge.model_id):
        newest[settings_merge.model_id(name)[0]] = f"{name.removeprefix('claude-')} {saved[name]}"
    cap, fixed = data.get("maxEffortLevel", "max"), (data.get("env") or {}).get("CLAUDE_CODE_EFFORT_LEVEL")
    note = (f"everything runs at {fixed} (CLAUDE_CODE_EFFORT_LEVEL)" if fixed else
            f"nothing runs above {cap} (maxEffortLevel)" if cap != "max" else "/effort goes up to max")
    return PASS, "; ".join([", ".join(newest.values()) or "Claude Code's own levels", note])


def palette(root: Path) -> tuple[str, str]:
    skills = len(list((root / "skills").glob("*/SKILL.md")))
    agents = len([p for p in (root / "agents").glob("*.md") if p.read_text(encoding="utf-8").startswith("---")])
    return (PASS if skills and agents else FAIL), f"{skills} skills, {agents} agents"


def workflows(root: Path) -> tuple[str, str]:
    files = sorted((root / "workflows").glob("*.js"))
    node = plat.node_exe()
    if not files:
        return WARN, "no saved workflows in workflows/"
    if not node:
        return SKIP, f"{len(files)} files, no node to check them with"
    bad = [f.name for f in files if not _parses(node, f)]
    return (FAIL if bad else PASS), f"not valid JavaScript: {', '.join(bad)}" if bad else f"{len(files)} workflows"


def _parses(node: str, f: Path) -> bool:
    """A workflow script is the body of an async function with `export const meta`; plain `node --check` refuses its
    top-level `return`, so it is compiled the way Claude Code runs it."""
    code = ("const s=require('fs').readFileSync(process.argv[1],'utf8').replace(/^export const meta/m,'const meta');"
            "new (Object.getPrototypeOf(async function(){}).constructor)(s)")
    return plat.run([node, "-e", code, str(f)], timeout=30).returncode == 0


def skills(root: Path) -> tuple[str, str]:
    """The full catalogue check needs PyYAML, which only a development machine has; installed files come from a commit
    that passed it."""
    script = root / "scripts" / "validate_skills.py"
    probe = "import sys; sys.path.pop(0); import yaml"  # not from the working folder; not -I, it may be installed for this user only
    if not script.is_file() or plat.run([plat.python_exe(), "-c", probe], timeout=20).returncode != 0:
        return SKIP, "checked before the release"
    cp = plat.run([plat.python_exe(), str(script)], timeout=180)
    *found, tail = (cp.stdout or cp.stderr or "").strip().splitlines() or [""]
    shipped = package._blobs(root) if package.is_repo(root) else (receipt.get("files", "package") or {}).get("sha256") or {}
    theirs = {d.name for d in (root / "skills").iterdir()} - {f.split("/")[1] for f in shipped if f.startswith("skills/")}
    if cp.returncode == 1 and theirs and found and all(ln.partition(":")[0] in {*theirs, "listing"} for ln in found):
        return WARN, f"yours, they work as they are: {'; '.join(found)[:200]}"
    return (PASS if cp.returncode == 0 else FAIL), tail[:140]


def machines_file(root: Path) -> tuple[str, str]:
    f = root / "CLAUDE.machines.local.md"
    if not f.is_file():
        return SKIP, "no machines file"
    n = len(f.read_text(encoding="utf-8", errors="replace"))
    if n > MACHINES_MAX:
        return WARN, (f"CLAUDE.machines.local.md has {n} characters and is read by every session and agent; keep it under "
                      f"{MACHINES_MAX} and move details to a second file it names")
    return PASS, f"{n} characters"


def _logged(files, needle: str, since: float):
    """Rows of these logs from ``since`` on; a line cut off by a crash or written in an older form is left out."""
    for f in files:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    if needle not in ln:
                        continue
                    try:
                        row = json.loads(ln)
                        if float(row.get("ts") or 0) >= since:
                            yield row
                    except (ValueError, TypeError, AttributeError):
                        continue
        except OSError:
            continue


def hook_crashes(now: float | None = None) -> tuple[str, str]:
    """Hooks fail open, so a crashing one is silent: count what the dispatcher logged in the last 24 hours."""
    now = time.time() if now is None else now
    days = [plat.telemetry_dir() / f"hook-fires-{time.strftime('%Y%m%d', time.localtime(d))}.jsonl" for d in (now - DAY, now)]
    counts: dict[str, int] = {}
    last: dict[str, str] = {}
    for row in _logged(days, '"error"', now - DAY):
        if row.get("error"):
            link = str(row.get("link_id"))
            counts[link] = counts.get(link, 0) + 1
            last[link] = str(row["error"])[:80]
    if not counts:
        return PASS, "none in 24 hours"
    worst = sorted(counts, key=lambda k: -counts[k])[:3]
    return WARN, "; ".join(f"{k} {counts[k]}x ({last[k]})" for k in worst)


def agent_models(root: Path, now: float | None = None) -> tuple[str, str]:
    """What answered the agents of the last 24 hours, against what the guard asked for. Twelve audits once ran on a weaker model
    than their log said, and a cap once held every agent below its effort: neither showed anywhere."""
    from lib.model_mode import family  # noqa: PLC0415
    now = time.time() if now is None else now
    folder = Path(os.environ.get("CLAUDE_HOOK_TELEMETRY_DIR") or root / "hooks" / ".telemetry")
    files = [f for f in folder.glob("*.model-routing.jsonl") if f.stat().st_mtime >= now - DAY]
    asked: dict[str, dict] = {}
    answered: dict[str, dict] = {}
    for row in _logged(files, '"tool_use_id"', now - DAY):
        if row.get("tool_use_id") and row.get("model"):  # no model: the transcript could not be read, which is not a wrong one
            (asked if row.get("event") == "asked" else answered)[row["tool_use_id"]] = row
    both, other = asked.keys() & answered.keys(), []
    for key in sorted(both, key=lambda k: asked[k]["ts"]):
        want, got = asked[key], answered[key]
        wrong = family(want.get("model")) != family(got.get("model"))
        weaker = want.get("effort") in EFFORTS and got.get("effort") in EFFORTS[:EFFORTS.index(want["effort"])]
        if wrong or weaker:
            other.append(f"{want.get('agent')} asked {want.get('model')} {want.get('effort')}, got {got.get('model')} {got.get('effort')}")
    if other:
        return WARN, f"{len(other)} of {len(both)} agents ran on something else than asked, last: {other[-1]}"
    return PASS, f"{len(both)} agents in 24 hours ran on what was asked"


def index_coverage(root: Path) -> tuple[str, str]:
    """What the index of recently used repositories leaves out (``hooks/lib/coverage.py``)."""
    try:
        from lib import coverage  # noqa: PLC0415
        import osv  # noqa: PLC0415
    except ImportError:
        return SKIP, "hooks/lib/coverage.py is not there"
    partial = []
    repos = osv.repositories(time.time())[:12]
    for repo in repos:
        try:
            j = coverage.coverage(repo).get("jcodemunch") or {}
        except Exception as exc:  # noqa: BLE001 - one odd repository must not end the row
            partial.append(f"{repo.name}: {type(exc).__name__}")
            continue
        if j.get("on_disk") and not j.get("complete"):
            partial.append(f"{repo.name} {j.get('indexed', 0)} of {j['on_disk']} files")
    if partial:
        return WARN, "not complete: " + ", ".join(partial[:6])
    return PASS, f"{len(repos)} recent repositories"


def rules_on_paths(root: Path) -> tuple[str, str]:
    """The imports of CLAUDE.md exist: a missing one is dropped by Claude Code without a word."""
    try:
        text = (root / "CLAUDE.md").read_text(encoding="utf-8")
    except OSError:
        return FAIL, "CLAUDE.md is missing"
    lost = [m for m in re.findall(r"(?m)^@(\S+)", text) if not (root / m).is_file() and not m.endswith(".local.md")]
    size = len(text)
    return (FAIL if lost else PASS), (f"imports nothing can find: {', '.join(lost)}" if lost else f"{size} characters")
