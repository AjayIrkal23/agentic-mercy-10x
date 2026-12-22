"""releases.py: the published versions of this package, as an installed machine sees them: which is newer, and may it come in?

A release is a signed tag ``vX.Y.Z``. The public keys come from the version that is installed (``installer/allowed_signers``),
never from the one that is offered. Pure standard library.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import package  # noqa: E402

TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def _numbers(tag: str) -> tuple[int, ...]:
    m = TAG.fullmatch(tag)
    return tuple(int(x) for x in m.groups()) if m else ()


def highest(root: Path, tags) -> str:
    """The highest of these tags above the installed version ("" when there is none)."""
    here = tuple(int(x) for x in package.version(root).split("."))
    return max((t for t in tags if _numbers(t) > here), key=_numbers, default="")


def fetch(root: Path) -> bool:
    """False without a connection, and when a tag we know was moved: git refuses to change it."""
    return package.git(root, "fetch", "--quiet", "origin", "refs/tags/v*:refs/tags/v*", timeout=300).returncode == 0


def newest(root: Path, blocked: list[str]) -> str:
    return highest(root, set((package.git(root, "tag", "--list", "v*").stdout or "").split()) - set(blocked))


def keys(root: Path) -> Path:
    return root / "installer" / "allowed_signers"


def signed(root: Path, tag: str) -> bool:
    """Signed by a key in ``allowed_signers``. git takes the kind of signature from the tag, and checks a PGP or X.509 one against the
    user's own key ring, where any key is good enough. So it gets no program for those; whatever the tag says then fails."""
    if not keys(root).is_file():
        return False
    only = {"gpg.program": "none", "gpg.openpgp.program": "none", "gpg.x509.program": "none", "gpg.ssh.program": "ssh-keygen",
            "gpg.format": "ssh", "gpg.ssh.allowedSignersFile": keys(root)}
    return package.git(root, *(x for name, value in only.items() for x in ("-c", f"{name}={value}")), "verify-tag", tag).returncode == 0


def age_hours(root: Path, tag: str) -> float:
    when = (package.git(root, "for-each-ref", "--format=%(taggerdate:unix)", f"refs/tags/{tag}").stdout or "").strip()
    return (time.time() - int(when)) / 3600 if when.isdigit() else 0.0


def problem(root: Path, tag: str) -> str:
    """"" when this release may be installed here, else the reason."""
    if not signed(root, tag):
        return "its signature does not match a key of this installation"
    if package.git(root, "merge-base", "--is-ancestor", "HEAD", tag).returncode != 0:
        return "this machine has commits that it does not contain"
    try:
        said = json.loads(package.git(root, "show", f"{tag}:installer/manifest.json").stdout or "{}").get("version")
    except ValueError:
        said = None
    if said != tag[1:]:
        return f"the tag and the version inside ({said}) differ"
    if changed := package.edits(root):
        return f"this machine has edits in {len(changed)} file(s), for example {changed[0]}"
    return ""
