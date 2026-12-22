#!/usr/bin/env python3
"""Refresh ``installer/tools.lock.json``: version, URL and SHA-256 of every program the installer downloads.

    python3 scripts/bump_tools.py                    # show what is newer (at least 7 days old)
    python3 scripts/bump_tools.py uv gh              # take the newest allowed release of these
    python3 scripts/bump_tools.py uv@0.13.15         # take exactly this version
    python3 scripts/bump_tools.py --packages         # lock the Python tools and npm packages again, for the versions in
                                                     # manifest.json and node/package.json (needs uv and npm)
    python3 scripts/bump_tools.py --check            # exit 1 when a platform has no hash and no stated reason

The hashes come from the publisher: the release API of GitHub, SHASUMS256.txt of nodejs.org, manifest.json of
downloads.claude.ai. python.org publishes none in a usable form, so its installer is downloaded and hashed (and
``install.ps1`` also checks its signature). A tool without ``source`` is pinned by hand.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

LOCK = Path(__file__).resolve().parents[1] / "installer" / "tools.lock.json"
PLATFORMS = ("linux-x64", "linux-arm64", "darwin-arm64", "darwin-x64", "windows-x64", "windows-arm64")
MIN_AGE_DAYS = 7


def _get(url: str) -> bytes:
    headers = {"User-Agent": "agentic-mercy-bump-tools"}
    if url.startswith("https://api.github.com/") and (token := os.environ.get("GITHUB_TOKEN")):
        headers["Authorization"] = f"Bearer {token}"  # 60 questions an hour without one
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - fixed https hosts
        return r.read()


def _json(url: str):
    return json.loads(_get(url))


def _numbers(version: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", version))


def _old_enough(day: str) -> bool:
    return (dt.date.today() - dt.date.fromisoformat(day[:10])).days >= MIN_AGE_DAYS


def file_name(tool: dict, key: str, version: str) -> str:
    return tool["files"][key].format(version=version)


def _github(tool: dict, version: str | None) -> tuple[str, str, dict]:
    repo, tag = tool["source"]["github"], tool["source"]["tag"]
    if version:
        rel = _json(f"https://api.github.com/repos/{repo}/releases/tags/{tag.format(version=version)}")
    else:
        prefix, _, suffix = tag.partition("{version}")
        found = [r for r in _json(f"https://api.github.com/repos/{repo}/releases?per_page=40")
                 if not r["prerelease"] and not r["draft"] and _old_enough(r["published_at"])
                 and re.fullmatch(re.escape(prefix) + r"[\d.]+" + re.escape(suffix), r["tag_name"])]
        rel = max(found, key=lambda r: _numbers(r["tag_name"]))
        version = rel["tag_name"][len(prefix):len(rel["tag_name"]) - len(suffix) or None]
    digests = {a["name"]: str(a.get("digest") or "").removeprefix("sha256:") for a in rel["assets"]}
    return version, rel["published_at"][:10], {k: digests.get(file_name(tool, k, version), "") for k in tool["files"]}


def _node(tool: dict, version: str | None) -> tuple[str, str, dict]:
    major = tool["source"]["node"]
    rel = next(r for r in _json("https://nodejs.org/dist/index.json")
               if (r["version"] == f"v{version}" if version else
                   r["version"].startswith(f"v{major}.") and r["lts"] and _old_enough(r["date"])))
    version = rel["version"][1:]
    sums = dict(reversed(ln.split()) for ln in _get(f"https://nodejs.org/dist/v{version}/SHASUMS256.txt").decode().splitlines())
    return version, rel["date"], {k: sums.get(file_name(tool, k, version), "") for k in tool["files"]}


def _claude(tool: dict, version: str | None) -> tuple[str, str, dict]:
    base = "https://downloads.claude.ai/claude-code-releases"
    version = version or tool["version"]  # the floor is chosen by hand: it decides which features may be used
    m = _json(f"{base}/{version}/manifest.json")
    return version, m["buildDate"][:10], {
        k: m["platforms"][k.replace("windows", "win32")]["checksum"] for k in tool["files"]}


def _download(tool: dict, version: str | None) -> tuple[str, str, dict]:
    version = version or tool["version"]
    out = {k: hashlib.sha256(_get(tool["url"].format(version=version, file=file_name(tool, k, version)))).hexdigest()
           for k in tool["files"]}
    return version, dt.date.today().isoformat() if version != tool["version"] else tool["published"], out


READERS = {"github": _github, "node": _node, "claude": _claude, "download": _download}


def latest(tool: dict, version: str | None = None) -> tuple[str, str, dict]:
    return READERS[next(k for k in tool["source"] if k in READERS)](tool, version)


def lock_packages() -> int:
    """Everything a Python tool or npm package brings along, exactly and with hashes; nothing younger than a week."""
    here, day = LOCK.parent, (dt.date.today() - dt.timedelta(days=MIN_AGE_DAYS)).isoformat()
    for dep in json.loads((here / "manifest.json").read_text(encoding="utf-8"))["dependencies"]:
        if dep["source"] == "pypi":
            print(dep["id"])
            subprocess.run(["uv", "pip", "compile", "-", "--quiet", "--universal", "--generate-hashes", "--no-annotate",
                            "--python-version", dep.get("python", "3.14"), "--exclude-newer", day,
                            "--custom-compile-command", "python3 scripts/bump_tools.py --packages",
                            "-o", str(here / "python" / f"{dep['id']}.txt")],
                           input="\n".join(dep["spec"]), encoding="utf-8", check=True)
    subprocess.run(["npm", "install", "--package-lock-only", "--ignore-scripts", f"--before={day}"], cwd=here / "node", check=True)
    return 0


def problems(lock: dict) -> list[str]:
    out = []
    for name, tool in lock["tools"].items():
        for key in PLATFORMS:
            sha = (tool.get("sha256") or {}).get(key, "")
            if key in tool["files"] and not re.fullmatch(r"[0-9a-f]{64}", sha):
                out.append(f"{name} {key}: no SHA-256")
            if key not in tool["files"] and key not in (tool.get("missing") or {}):
                out.append(f"{name} {key}: no file and no reason in `missing`")
    return out


def main(argv: list[str]) -> int:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if "--check" in argv:
        bad = problems(lock)
        print("\n".join(bad) or f"OK: {len(lock['tools'])} tools, every platform has a hash or a reason")
        return 1 if bad else 0
    if argv == ["--packages"]:
        return lock_packages()
    wanted = dict((a.split("@") + [""])[:2] for a in argv)
    for name, tool in lock["tools"].items():
        if "source" not in tool or (wanted and name not in wanted):
            continue
        try:
            version, day, sha = latest(tool, wanted.get(name) or None)
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                print(f"{name}: the server wants a pause ({exc.code}); for GitHub, set GITHUB_TOKEN. Nothing was written.")
                return 1
            raise
        print(f"{name:14s} {tool['version']:12s} -> {version:12s} ({day})")
        if name in wanted:
            tool.update(version=version, published=day, sha256=sha)
    if wanted:
        LOCK.write_text(json.dumps(lock, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        bad = problems(lock)
        print("\n".join(bad))
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
