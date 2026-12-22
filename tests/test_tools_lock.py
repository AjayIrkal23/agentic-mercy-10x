"""The version table: every program has one version, one file and one hash per system, and nothing is unlocked."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "installer"
LOCK = json.loads((INSTALLER / "tools.lock.json").read_text(encoding="utf-8"))["tools"]
MANIFEST = json.loads((INSTALLER / "manifest.json").read_text(encoding="utf-8"))
SYSTEMS = {"linux-x64", "linux-arm64", "darwin-arm64", "darwin-x64", "windows-x64", "windows-arm64"}


def test_every_download_has_a_hash_or_a_reason_for_each_system():
    for name, tool in LOCK.items():
        assert set(tool["files"]) | set(tool.get("missing", {})) >= SYSTEMS, name
        assert set(tool["sha256"]) == set(tool["files"]), name
        assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h in tool["sha256"].values()), name
        assert tool["url"].startswith("https://"), name


def test_no_linux_build_needs_a_loader_that_ubuntu_does_not_have():
    """ripgrep's build for musl carries everything in it. ast-grep's does not, and never started."""
    assert {name for name, tool in LOCK.items() if any("musl" in f for key, f in tool["files"].items() if key.startswith("linux"))} <= {"ripgrep"}


def test_every_dependency_of_the_manifest_is_locked():
    for dep in MANIFEST["dependencies"]:
        if dep["source"] == "lock":
            assert dep["id"] in LOCK, dep["id"]
        elif dep["source"] == "pypi":
            assert (INSTALLER / "python" / f"{dep['id']}.txt").is_file(), dep["id"]
        else:
            assert dep["source"] in ("npm", "go"), dep["id"]


def test_every_python_package_is_pinned_and_hashed():
    """uv installs these files with --require-hashes, so one package without a hash would stop the whole tool."""
    for dep in MANIFEST["dependencies"]:
        if dep["source"] != "pypi":
            continue
        text = (INSTALLER / "python" / f"{dep['id']}.txt").read_text(encoding="utf-8").replace("\\\n", " ")
        rows = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        assert rows and all(re.match(r"[A-Za-z0-9_.\[\]-]+==\S+.*--hash=sha256:[0-9a-f]{64}", ln) for ln in rows), dep["id"]
        for spec in dep["spec"]:
            name, version = re.match(r"([A-Za-z0-9_.-]+)(?:\[.*?\])?==(.+)", spec).groups()
            assert re.search(rf"(?mi)^{re.escape(name)}(\[.*?\])?=={re.escape(version)}\b", text), spec


def test_the_npm_lock_covers_what_the_manifest_starts():
    packages = json.loads((INSTALLER / "node" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    third = {k: v for k, v in packages.items() if k}
    assert all(v.get("integrity") or v.get("link") for v in third.values())
    npm = next(d for d in MANIFEST["dependencies"] if d["source"] == "npm")
    for entry in [*npm["commands"].values(), *npm["scripts"]]:
        name = "/".join(entry.split("/")[:2]) if entry.startswith("@") else entry.split("/")[0]
        assert f"node_modules/{name}" in third, entry


def test_the_checker_agrees():
    cp = subprocess.run([sys.executable, str(ROOT / "scripts" / "bump_tools.py"), "--check"], capture_output=True, text=True, timeout=60)
    assert cp.returncode == 0, cp.stdout + cp.stderr


def test_bash_reads_the_same_uv_as_python():
    """install.sh parses the lock file without a JSON reader; a new layout of the file must not break it unseen."""
    import shutil
    if not shutil.which("bash") or not shutil.which("awk"):
        import pytest
        pytest.skip("no bash or awk")
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    fn = script[script.index("of_uv() {"):script.index("bring_python() {")]
    for args, want in (("version", LOCK["uv"]["version"]), ("files darwin-arm64", LOCK["uv"]["files"]["darwin-arm64"]),
                       ("sha256 linux-x64", LOCK["uv"]["sha256"]["linux-x64"]), ("files solaris-x64", "")):
        out = subprocess.run(["bash", "-c", f'lock="$1"\n{fn}\nof_uv {args}', "x", str(INSTALLER / "tools.lock.json")],
                             capture_output=True, text=True, timeout=20).stdout.strip()
        assert out == want
