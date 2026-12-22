#!/usr/bin/env python3
"""release.py: may this commit become a release? If yes and asked, sign the tag that every installed machine will look for.

    python3 scripts/release.py          answer the question, change nothing
    python3 scripts/release.py --tag    also create the signed tag, locally; pushing it is a separate, visible step

Checks: a clean tree on ``main`` that GitHub has too; ``installer/manifest.json`` and the head of ``docs/CHANGELOG.md`` name
the same new version; CI was green on exactly this commit, the real installs included; no secret in what would be public
(gitleaks for patterns, ``secrets_scan.py`` for this machine's own values); the signing key is one that installed machines
accept (``installer/allowed_signers``). Pure standard library, plus git, gh and gitleaks.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOBS = ("tests (", "mods (", "real install (")


def run(*args: str, timeout: int = 900) -> tuple[int, str]:
    try:
        cp = subprocess.run(args, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
        return cp.returncode, (cp.stdout or cp.stderr or "").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, f"{args[0]}: {type(exc).__name__}"


def version(root: Path = ROOT) -> tuple[str, str]:
    """(the manifest's version, a problem or "")."""
    said = str(json.loads((root / "installer" / "manifest.json").read_text(encoding="utf-8"))["version"])
    head = re.search(r"(?m)^## v(\d+\.\d+\.\d+)\b", (root / "docs" / "CHANGELOG.md").read_text(encoding="utf-8"))
    listed = head.group(1) if head else "none"
    return said, "" if listed == said else f"the manifest says {said}, the head of the changelog {listed}"


def ci_problem(jobs: list[dict]) -> str:
    """Every kind of job ran on this commit and none of them failed (the newest result of each name counts)."""
    last: dict[str, dict] = {}
    for job in sorted(jobs, key=lambda j: str(j.get("startedAt") or j.get("started_at") or "")):
        last[str(job.get("name"))] = job
    absent = [kind.rstrip(" (") for kind in JOBS if not any(n.startswith(kind) and j.get("conclusion") == "success" for n, j in last.items())]
    bad = sorted(n for n, j in last.items() if n.startswith(JOBS) and j.get("conclusion") not in ("success", "skipped"))
    return "; ".join(filter(None, [f"no green run of: {', '.join(absent)}" if absent else "", f"not green: {', '.join(bad)}" if bad else ""]))


def problems() -> list[str]:
    out: list[str] = []
    new, why = version()
    if why:
        out.append(why)
    if run("git", "status", "--porcelain")[1]:
        out.append("the tree has changes that are not committed")
    head = run("git", "rev-parse", "HEAD")[1]
    run("git", "fetch", "--quiet", "origin", "main")
    if run("git", "rev-parse", "origin/main")[1] != head:
        out.append("this commit is not the head of main on GitHub")
    if run("git", "rev-parse", "--verify", "--quiet", f"refs/tags/v{new}")[0] == 0:
        out.append(f"v{new} exists already; a released version never changes")
    code, text = run("gh", "api", "--paginate", f"repos/{{owner}}/{{repo}}/commits/{head}/check-runs", "--jq", ".check_runs[]")
    try:
        jobs = [json.loads(ln) for ln in text.splitlines() if ln.strip()] if code == 0 else []
    except ValueError:
        jobs = []
    if why := ci_problem(jobs):
        out.append(f"CI: {why} (start it with: gh workflow run ci.yml --ref main)")
    code, _ = run("gitleaks", "git", "--redact", "--no-banner", "--log-opts", f"{last_tag()}..HEAD", ".")
    if code:
        out.append("gitleaks found something, or is not installed: gitleaks git --redact .")
    code, text = run(sys.executable, "scripts/secrets_scan.py", "--known-values", "--tree", ".")
    if code:
        out.append(f"secrets_scan.py: {text.splitlines()[-1] if text else code}")
    out += signing_problem()
    return out


def last_tag() -> str:
    return run("git", "describe", "--tags", "--abbrev=0", "--match", "v*")[1].splitlines()[0]


def signing_problem() -> list[str]:
    signers = ROOT / "installer" / "allowed_signers"
    if not signers.is_file():
        return ["installer/allowed_signers is missing: without it no machine accepts a release (docs/RELEASING.md)"]
    key = run("git", "config", "--get", "user.signingkey")[1]
    path = Path(key).expanduser()
    public = Path(str(path) + ".pub") if path.suffix != ".pub" else path
    text = key if key.startswith("ssh-") else public.read_text(encoding="utf-8") if public.is_file() else ""
    blob = text.split()[1] if len(text.split()) > 1 else ""
    return [] if blob and blob in signers.read_text(encoding="utf-8") else ["git's user.signingkey is not in installer/allowed_signers"]


def main(argv: list[str]) -> int:
    if argv not in ([], ["--tag"]):
        print(__doc__, file=sys.stderr)
        return 2
    found, new = problems(), version()[0]
    for p in found:
        print(f"  no: {p}")
    if found:
        return 1
    if argv != ["--tag"]:
        print(f"v{new} can be released: python3 scripts/release.py --tag")
        return 0
    code, text = run("git", "-c", "gpg.format=ssh", "tag", "-s", f"v{new}", "-m", f"v{new}")
    print(f"signed v{new}; publish it with: git push origin v{new}" if code == 0 else text)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
