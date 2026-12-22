"""doctor_host.py: files that can hold keys are readable by their owner only (doctor row ``secret-files``).

POSIX: the mode bits; the install and the daily run take group and others off (``make_private``). Windows: the access list from
``icacls <file> /save`` (SDDL and SIDs, no translated names) must grant read only to the user, SYSTEM and Administrators; it is
reported, never changed. Pure standard library; all external calls can be replaced in a test.
"""
from __future__ import annotations

import codecs
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

_HOOKS = Path(__file__).resolve().parents[1] / "hooks"
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))
from lib import platform as plat  # noqa: E402

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"

# settings.json and its copies can hold keys of a provider; .claude.json lies here when CLAUDE_CONFIG_DIR names another folder
SECRET_GLOBS = (".env", ".env.*", ".credentials.json", ".claude.json", "settings.json", "settings.json.pre-install", "settings.json.bak-*",
                "settings.user.json", "settings.local.json", "CLAUDE.machines.local.md", "CLAUDE.machines.journal.local.md",
                "scripts/grep_gates.machine_terms.json", "scripts/sudo-askpass.sh")


def secret_files(root: Path, home: Path | None = None) -> list[Path]:
    """Files of ``root`` that can hold a key, plus ``~/.claude.json`` (the ``env`` of servers)."""
    store = (Path(home) if home else Path.home()) / ".claude.json"
    return sorted({p for g in SECRET_GLOBS for p in Path(root).glob(g) if p.is_file()} | ({store} if store.is_file() else set()))


def make_private(root: Path, *, dry_run: bool = False) -> list[tuple[str, str]]:
    rows = []
    for p in secret_files(root):
        mode = p.stat().st_mode & 0o777
        if not mode & 0o077:
            continue
        try:
            if not dry_run:
                p.chmod(mode & 0o700)
            rows.append((p.name, "WOULD-MAKE private" if dry_run else "MADE private (only you can read it now)"))
        except OSError as exc:
            rows.append((p.name, f"WARN(others can read it: {exc.strerror})"))
    return rows


# --- Windows: the DACL as SDDL from `icacls <file> /save` (SIDs and aliases, never a localized name) --- #
_ACE = re.compile(r"\(([A-Z]+);([A-Z]*);([^;]*);[^;]*;[^;]*;([^)]+)\)")
# File aliases, generic rights, and the letter pairs Windows writes for the access-mask bits of a file
# (`ConvertSecurityDescriptorToStringSecurityDescriptorW` uses the directory-service names: CC = 0x1 =
# FILE_READ_DATA, so 0x20089 reads `CCSWLORC`).
_RIGHTS = {"FA": 0x1F01FF, "FR": 0x120089, "FW": 0x120116, "FX": 0x1200A0,
           "GA": 0x10000000, "GR": 0x80000000, "GW": 0x40000000, "GX": 0x20000000,
           "CC": 0x1, "DC": 0x2, "LC": 0x4, "SW": 0x8, "RP": 0x10, "WP": 0x20, "DT": 0x40, "LO": 0x80,
           "CR": 0x100, "SD": 0x10000, "RC": 0x20000, "WD": 0x40000, "WO": 0x80000}
_CAN_READ = 0x1 | 0x80000000 | 0x10000000  # FILE_READ_DATA | GENERIC_READ | GENERIC_ALL
_TRUSTED = {"SY", "S-1-5-18", "BA", "S-1-5-32-544", "CO", "S-1-3-0",  # SYSTEM, Administrators, CREATOR OWNER
            "LA"}  # the built-in Administrator account (its own SID renders as this alias)
_WHO = {"WD": "Everyone", "S-1-1-0": "Everyone", "BU": "Users", "S-1-5-32-545": "Users",
        "AU": "Authenticated Users", "S-1-5-11": "Authenticated Users", "IU": "Interactive"}


def decode_sddl(raw: bytes) -> str:
    """`icacls /save` writes UTF-16LE, with or without a BOM."""
    return (raw[2:] if raw.startswith(codecs.BOM_UTF16_LE) else raw).decode("utf-16-le", "replace")


def _system32(tool: str) -> str:
    """``%SystemRoot%\\System32\\<tool>.exe``: the doctor reads ACLs, so a same-named file in the working
    directory or on a user-writable PATH entry must never stand in for it (SEC1-04). The bare name
    only when SystemRoot is unset."""
    root = os.environ.get("SystemRoot")
    return str(Path(root) / "System32" / f"{tool}.exe") if root else tool


def _icacls_save(path: Path) -> str | None:
    fd, tmp = tempfile.mkstemp(suffix=".acl")
    os.close(fd)
    try:
        cp = subprocess.run([_system32("icacls"), str(path), "/save", tmp], capture_output=True, timeout=20, check=False)
        return decode_sddl(Path(tmp).read_bytes()) if cp.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _user_sid() -> str:
    try:
        out = subprocess.run([_system32("whoami"), "/user", "/fo", "csv", "/nh"], capture_output=True,
                             encoding="utf-8", errors="replace", timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    sid = out.strip().rsplit(",", 1)[-1].strip().strip('"')
    return sid if sid.startswith("S-1-") else ""


def _mask(rights: str) -> int:
    if rights.lower().startswith("0x"):
        try:
            return int(rights, 16)
        except ValueError:
            return _CAN_READ  # unreadable mask: say so rather than pass
    mask = 0
    for i in range(0, len(rights), 2):
        mask |= _RIGHTS.get(rights[i:i + 2], _CAN_READ)  # an unknown token: say so rather than pass
    return mask


def _readers(sddl: str, me: str) -> list[str]:
    """Principals other than the user, SYSTEM and Administrators with an ALLOW ace that can read."""
    trusted = _TRUSTED | {me}
    if "NO_ACCESS_CONTROL" in sddl:  # a NULL DACL: no ACE, and everyone has full access
        return ["Everyone"]
    return sorted({_WHO.get(who, who) for kind, _f, rights, who in _ACE.findall(sddl)
                   if kind == "A" and who not in trusted and _mask(rights) & _CAN_READ})


def _secret_acls(files: list[Path], save: Callable, user_sid: Callable) -> tuple[str, str]:
    me = user_sid()
    if not me:
        return WARN, "could not read the current user SID (whoami /user): ACLs not checked"
    loose, unreadable = {}, []
    for p in files:
        text = save(p)
        if text is None:
            unreadable.append(p.name)
        elif who := _readers(text, me):
            loose[p.name] = who
    if not loose and not unreadable:
        return PASS, f"{len(files)} secret-adjacent file(s), read access only for the user, SYSTEM, Administrators"
    parts = []
    if loose:
        parts.append("readable by other principals: " + "; ".join(f"{n} -> {', '.join(w)}" for n, w in loose.items())
                     + f' (fix: icacls "<file>" /inheritance:r /grant:r "*S-1-5-18:F" "*S-1-5-32-544:F" "*{me}:F";'
                     " the doctor never changes ACLs)")
    if unreadable:
        parts.append(f"could not read ACL: {unreadable}")
    return WARN, "; ".join(parts)


def check_secret_perms(root: Path, *, is_windows: bool | None = None, icacls_save: Callable = _icacls_save,
                       user_sid: Callable = _user_sid, home: Path | None = None) -> tuple[str, str]:
    """``is_windows`` defaults to ``platform.IS_WINDOWS``; the runners are injectable."""
    seen = secret_files(root, home)
    if not seen:  # nothing checked is not a pass (a fresh profile, a CI runner)
        return SKIP, "no secret files found"
    if plat.IS_WINDOWS if is_windows is None else is_windows:
        return _secret_acls(seen, icacls_save, user_sid)
    loose = [p for p in seen if p.stat().st_mode & 0o077]
    try:  # o+x / o+r on HOME lets other users reach ~/.claude (g+rx is fine: per-user private groups)
        traversable = bool((Path(home) if home else Path.home()).stat().st_mode & 0o005)
    except OSError:
        traversable = False
    note = "; home is world-traversable (chmod o-rx ~)" if traversable else ""
    if not loose:
        if note:
            return WARN, f"{len(seen)} secret-adjacent file(s), none group/world readable{note}"
        return PASS, f"{len(seen)} secret-adjacent file(s), none group/world readable"
    names = " ".join(str(p) for p in loose)
    return WARN, f"group/world readable: {[p.name for p in loose]} -> chmod 600 {names}{note}"
