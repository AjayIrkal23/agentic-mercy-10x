"""A made-up PC for the tests of bin/claude and bin/claude-tmux: fake claude, systemd-run, systemctl and tmux that print what they got."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "bin" / "claude"
TMUXW = ROOT / "bin" / "claude-tmux"
for _p in (str(ROOT / "installer"), str(ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402

linux_only = pytest.mark.skipif(plat.IS_WINDOWS or not shutil.which("bash"), reason="bash launcher, not for Windows")

FAKE_CLAUDE = ("#!/usr/bin/env bash\nprintf '%s\\n' \"REAL $*\"\n"
               "env | grep -E '^(CLAUDE_WORKBENCH|CLAUDE_CODE_WORKFLOW_MAX|CLAUDE_CODE_MAX_CONCURRENT|AGENTIC_MERCY_STARTED)' | sort\n")
FAKE_RUN = ("#!/usr/bin/env bash\nprintf 'SYSTEMD-RUN %s\\n' \"$*\"\n"
            "while [ $# -gt 0 ] && [ \"$1\" != -- ]; do shift; done\nshift\nexec \"$@\"\n")
FAKE_TMUX = "#!/usr/bin/env bash\nprintf 'TMUX %s\\n' \"$*\"\n"
# FAKE_SYSTEMD_VERSION picks the manager; 255 is Ubuntu 24.04
FAKE_SYSTEMCTL = ("#!/usr/bin/env bash\nv=${FAKE_SYSTEMD_VERSION:-255}\n"
                  "printf 'systemd %s (%s.11-0ubuntu3)\\n+PAM +AUDIT\\n' \"$v\" \"$v\"\n")


def program(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


def meminfo(path: Path, total_kb: int, avail_kb: int) -> str:
    path.write_text(f"MemTotal:       {total_kb} kB\nMemFree:          100000 kB\nMemAvailable:   {avail_kb} kB\n", encoding="ascii")
    return str(path)


@pytest.fixture
def pc(tmp_path):
    """(home, environment) of a computer with 30 GB, 20 GiB of them free, and a systemd user manager."""
    fakes = tmp_path / "fakebin"
    for name, body in {"claude": FAKE_CLAUDE, "systemd-run": FAKE_RUN, "tmux": FAKE_TMUX, "systemctl": FAKE_SYSTEMCTL}.items():
        program(fakes / name, body)
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "bus").write_text("", encoding="utf-8")
    (tmp_path / ".claude" / "state").mkdir(parents=True)
    return tmp_path, {"PATH": f"{ROOT / 'bin'}:{fakes}:/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path / "run"),
                      "CLAUDE_LAUNCHER_MEMINFO": meminfo(tmp_path / "meminfo", 31405920, 20971520)}


def launch(env, *argv, exe=WRAPPER, cwd=None, **extra):
    e = {k: v for k, v in {**env, **extra}.items() if v is not None}
    return subprocess.run([str(exe), *argv], capture_output=True, text=True, env=e, cwd=cwd, timeout=20)


def real(out: str) -> str:
    """The line the real claude would have been started with."""
    return next((x for x in out.splitlines() if x.startswith("REAL")), "")


def tier(home: Path, main="opus", settings="{}") -> None:
    (home / ".claude" / "state" / "plan-tier.json").write_text(
        json.dumps({"schema": 1, "tier": "ultra", "main": main, "source": "credentials", "detected_at": 1}), encoding="utf-8")
    (home / ".claude" / "settings.json").write_text(settings, encoding="utf-8")
