"""The one HyperFrames CLI version every script lints, snapshots and renders with.

The version lives in scripts/HF_VERSION (one line). An HF_VERSION environment variable overrides it for a one-off test
(doctor.sh warns while it is set). Unpinned `npx hyperframes` fetches whatever was published last, so two machines,
or one machine on two days, render the same reel differently, and a release whose tarball 404s fails a whole batch.

    from hf_version import VERSION, hf
    subprocess.run(hf("render", "-o", out), cwd=project)       # [..., "npx", "-y", "hyperframes@<VERSION>", "render", ...]

Importing this also points HyperFrames at scripts/hf_ffmpeg.sh (HYPERFRAMES_FFMPEG_PATH, unless already set), which
fixes the audio mix's input order so the same reel gets the same audio on every render (why: hf_mix_order.py).
"""
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "HF_VERSION")
PINNED = open(FILE).read().strip()
VERSION = os.environ.get("HF_VERSION") or PINNED
os.environ.setdefault("HYPERFRAMES_FFMPEG_PATH", os.path.join(HERE, "hf_ffmpeg.sh"))


# HyperFrames needs Node 22 and a current FFmpeg: the package's first where mercy-run is there, the system's may be older.
MERCY = os.path.expanduser("~/.claude/bin/mercy-run")


def hf(*args):
    through = []
    if os.name != "nt" and os.access(MERCY, os.X_OK):
        # as hf.sh: take the PATH that mercy-run gives, and go on with the machine's own when it cannot give one
        got = subprocess.run([MERCY, "printenv", "PATH"], capture_output=True, text=True)
        through = ["env", "PATH=" + got.stdout.rstrip("\n")] if got.returncode == 0 else []
    return [*through, "npx", "-y", f"hyperframes@{VERSION}", *args]
