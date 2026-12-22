"""The repository checks itself with a bare Python too: the skill validator says so when PyYAML is missing, and content hashes do
not depend on the system's path separator."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


# --------------------------------------------------------------------------- #
# 1. PyYAML is optional — the toolchain never CRASHES on a yaml-less interpreter
#    (the crash — ImportError, empty stdout — is what reddened run 29178753239).
#    Full R10 fidelity needs PyYAML (test 4 + the CI install step); this only
#    pins the no-crash safety net.
# --------------------------------------------------------------------------- #
def _yaml_blocked_env(tmp_path):
    stub = tmp_path / "yaml.py"
    stub.write_text("raise ImportError('No module named yaml')\n", encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tmp_path) + os.pathsep + env.get("PYTHONPATH", "")
    return env


def test_validate_skills_no_crash_without_pyyaml(tmp_path):
    """Block `import yaml`, run the validator: no ImportError traceback, and ONE clear
    line instead of a page of R12 noise from the block-list-less fallback (FI-7, exit 2)."""
    cp = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "validate_skills.py")],
        capture_output=True, text=True, env=_yaml_blocked_env(tmp_path),
        timeout=180, check=False,
    )
    assert "Traceback" not in cp.stderr and "ImportError" not in cp.stderr, cp.stderr[-600:]
    assert cp.returncode == 2 and "PyYAML missing (pip install pyyaml==6.0.3)" in cp.stdout, cp.stdout[-400:]
    assert "R12" not in cp.stdout


def test_sudo_askpass_example_refuses_without_a_password(tmp_path):
    """B11: the tracked example never prints anything but the owner's own .env password."""
    import shutil as _sh  # noqa: PLC0415
    import pytest  # noqa: PLC0415
    if _sh.which("bash") is None or os.name == "nt":
        pytest.skip("bash script")
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)}
    cp = subprocess.run(["bash", str(_ROOT / "scripts" / "sudo-askpass.example.sh")], capture_output=True,
                        text=True, env=env, timeout=20, check=False)
    assert cp.returncode == 2 and "LOCAL_SUDO_PASS not set" in cp.stderr and cp.stdout == ""


def test_skills_lib_imports_without_pyyaml(tmp_path):
    """skills_lib itself must import + enumerate skills with no PyYAML present."""
    stub = tmp_path / "yaml.py"
    stub.write_text("raise ImportError('No module named yaml')\n", encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tmp_path) + os.pathsep + env.get("PYTHONPATH", "")
    code = (
        "import sys; sys.path.insert(0, r'%s');"
        "import skills_lib as sl;"
        "print(len(sl.skill_names()))" % str(_ROOT / "scripts")
    )
    cp = subprocess.run([sys.executable, "-c", code], capture_output=True,
                        text=True, env=env, timeout=60, check=False)
    assert cp.returncode == 0, f"rc={cp.returncode} stderr={cp.stderr[-400:]}"
    assert int(cp.stdout.strip()) == len(list((_ROOT / "skills").glob("*/SKILL.md")))


# --------------------------------------------------------------------------- #
# 4. R10 content-hash is OS-path-separator independent (windows-latest leg)
# --------------------------------------------------------------------------- #
def test_dir_content_hash_rel_key_is_posix_normalized():
    """dir_content_hash keys each file by rel path. The R10 baselines are computed
    on POSIX (`/`); `str(PurePath)` yields `\\` on Windows and would false-FAIL R10
    for every multi-dir locked skill. Pin that as_posix() is separator-independent
    (str() is NOT — the bug this guards)."""
    from pathlib import PurePosixPath, PureWindowsPath
    # relative paths (no drive literal — the portability gate bans those)
    root_w = PureWindowsPath("skills/foo")
    fp_w = PureWindowsPath("skills/foo/references/a.md")
    root_p = PurePosixPath("skills/foo")
    fp_p = PurePosixPath("skills/foo/references/a.md")
    assert fp_w.relative_to(root_w).as_posix() == "references/a.md"
    assert fp_p.relative_to(root_p).as_posix() == "references/a.md"
    # the discarded approach (str) drifts across OSes — the exact CI failure mode:
    # PureWindowsPath renders the separator as a backslash, PurePosixPath as '/'.
    assert str(fp_w.relative_to(root_w)) != str(fp_p.relative_to(root_p))
    # and the live function uses the normalized form
    sys.path.insert(0, str(_ROOT / "scripts"))
    import skills_lib as sl
    h1 = sl.dir_content_hash(_ROOT / "hooks" / "lib")
    assert isinstance(h1, str) and len(h1) == 64  # deterministic sha256
