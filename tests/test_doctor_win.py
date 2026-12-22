"""doctor row ``secret-files`` on Windows, tested on every system: the access list is read as SDDL (no translated names), and
``icacls`` and ``whoami`` are replaced."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import doctor_host  # noqa: E402
import winutil  # noqa: E402


def test_a_signature_is_read_also_when_the_install_was_started_in_powershell_7(monkeypatch):
    """PowerShell 7 hands on its PSModulePath, and the Windows PowerShell that reads the signature then finds a module it cannot load."""
    monkeypatch.setenv("PSModulePath", "the modules of PowerShell 7")

    def powershell(_cmd, env, **_):
        broken = any(k.upper() == "PSMODULEPATH" for k in env)
        return subprocess.CompletedProcess([], int(broken), "" if broken else "Valid\nAnthropic, PBC\n", "")

    assert winutil.signature_problem("claude.exe", powershell, {}, ("Anthropic, PBC",)) is None
    assert "Anthropic, PBC - refused" in winutil.signature_problem("claude.exe", powershell, {}, ("Somebody Else",))


ME = "S-1-5-21-1-2-3-1000"
OTHER = "S-1-5-21-9-9-9-1004"
FLAGGED = f".env\nD:AI(A;ID;0x1200a9;;;{OTHER})(A;ID;FA;;;{ME})(A;ID;FA;;;SY)(A;ID;FA;;;BA)"
CLEAN = f".claude.json\nD:(A;ID;FA;;;SY)(A;ID;FA;;;BA)(A;ID;FA;;;{ME})"


def _tree(tmp_path, names=(".env", "settings.user.json")):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude.json").write_text("{}", encoding="utf-8")
    root = tmp_path / "claude"
    root.mkdir()
    for n in names:
        (root / n).write_text("x", encoding="utf-8")
    return root, home


def _perms(root, home, sddl, **kw):
    seen: list = []

    def save(p):
        seen.append(Path(p).name)
        return sddl(Path(p).name) if callable(sddl) else sddl
    st, det = doctor_host.check_secret_perms(
        root, is_windows=True, icacls_save=save, user_sid=lambda: ME, home=home, **kw)
    return st, det, seen


# --- A6-01: secret-perms from SDDL ------------------------------------------------- #
def test_an_extra_sid_with_read_access_warns_and_names_the_sid_and_the_fix(tmp_path):
    root, home = _tree(tmp_path)
    st, det, _ = _perms(root, home, FLAGGED)
    assert st == "WARN" and OTHER in det
    for part in ("/inheritance:r", "/grant:r", "*S-1-5-18:F", "*S-1-5-32-544:F", f"*{ME}:F"):
        assert part in det


def test_owner_system_and_administrators_only_passes(tmp_path):
    root, home = _tree(tmp_path)
    st, det, seen = _perms(root, home, CLEAN)
    assert st == "PASS", det
    assert ".claude.json" in seen and ".env" in seen and "settings.user.json" in seen


@pytest.mark.parametrize("ace", [
    "(A;;FR;;;WD)", "(A;;0x1200a9;;;BU)", "(A;;GR;;;AU)", f"(A;;GA;;;{OTHER})",
    "(A;;0x1;;;S-1-5-32-545)", "(A;;FRFX;;;IU)",
])
def test_everyone_users_and_other_readers_are_flagged(tmp_path, ace):
    root, home = _tree(tmp_path, names=(".env",))
    st, det, _ = _perms(root, home, f"D:{ace}(A;;FA;;;{ME})")
    assert st == "WARN", det


@pytest.mark.parametrize("rights", ["CC", "CCSWLORC", "CCDCLCSWRPWPDTLOCRSDRCWDWO", "LOCC", "RCCC"])
def test_sddl_letter_pairs_that_grant_read_data_are_flagged(rights):
    """SANTA1C-04: Windows renders FILE_READ_DATA (0x1) as `CC`, 0x20089 as `CCSWLORC`, 0xF01FF as the long form."""
    assert doctor_host._readers(f"D:(A;;{rights};;;WD)", ME) == ["Everyone"]
    assert doctor_host._readers(f"D:(A;;{rights};;;BU)(A;;FA;;;{ME})", ME) == ["Users"]


@pytest.mark.parametrize("rights", ["SWLORC", "DCWPRP", "SDWDWO", "FW", "FX", ""])
def test_sddl_letter_pairs_without_read_data_stay_clean(rights):
    assert doctor_host._readers(f"D:(A;;{rights};;;WD)", ME) == []


def test_an_unknown_rights_token_counts_as_read_rather_than_pass():
    """`RX` is icacls display text, never an SDDL token: it is not in the table, so it is flagged like an
    unparseable hex mask instead of being trusted."""
    assert "RX" not in doctor_host._RIGHTS
    assert doctor_host._readers("D:(A;;RX;;;BU)", ME) == ["Users"]
    assert doctor_host._readers("D:(A;;FRX;;;BU)", ME) == ["Users"]  # odd length: the stray letter


def test_a_null_dacl_means_everyone_has_full_access():
    """P5: `D:NO_ACCESS_CONTROL` has no ACE at all, so the ACE scan alone said PASS."""
    assert doctor_host._readers("D:NO_ACCESS_CONTROL", ME) == ["Everyone"]


def test_the_builtin_administrator_alias_is_as_trusted_as_the_group():
    assert doctor_host._readers(f"D:(A;;FA;;;LA)(A;;FA;;;{ME})", ME) == []


@pytest.mark.parametrize("name", ["settings.json", "settings.json.pre-install", "settings.json.bak-20261006T010203Z",
                                  "settings.user.json"])
def test_settings_files_are_secret_adjacent_too(tmp_path, name):
    """SECURITY-1b: they can hold provider keys (env, apiKeyHelper), and `.pre-install` / `.bak-*` copy them."""
    root, home = _tree(tmp_path, names=(name,))
    st, det, seen = _perms(root, home, f"D:(A;;FR;;;WD)(A;;FA;;;{ME})")
    assert name in seen and st == "WARN" and name in det


@pytest.mark.parametrize("ace", ["(D;;FR;;;WD)", "(A;;0x100116;;;AU)", "(A;;FA;;;CO)", "(A;;FA;;;S-1-5-18)"])
def test_deny_only_write_only_and_system_aces_are_clean(tmp_path, ace):
    root, home = _tree(tmp_path, names=(".env",))
    st, det, _ = _perms(root, home, f"D:{ace}(A;;FA;;;{ME})")
    assert st == "PASS", det


def test_an_unreadable_acl_warns_and_never_passes(tmp_path):
    root, home = _tree(tmp_path, names=(".env",))
    st, det, _ = _perms(root, home, lambda name: None if name == ".env" else CLEAN)
    assert st == "WARN" and "could not read ACL" in det and ".env" in det


def test_an_unknown_current_user_warns_instead_of_flagging_every_file(tmp_path):
    root, home = _tree(tmp_path, names=(".env",))
    st, det = doctor_host.check_secret_perms(
        root, is_windows=True, icacls_save=lambda p: CLEAN, user_sid=lambda: "", home=home)
    assert st == "WARN" and "user SID" in det


def test_sddl_decodes_utf16le_with_and_without_a_bom():
    raw = CLEAN.encode("utf-16-le")
    assert doctor_host.decode_sddl(raw) == CLEAN
    assert doctor_host.decode_sddl(b"\xff\xfe" + raw) == CLEAN


def test_the_branch_follows_platform_is_windows(tmp_path, monkeypatch):
    root, home = _tree(tmp_path, names=(".env",))
    calls: list = []
    monkeypatch.setattr(doctor_host.plat, "IS_WINDOWS", True)
    doctor_host.check_secret_perms(root, icacls_save=lambda p: calls.append(p) or CLEAN,
                                   user_sid=lambda: ME, home=home)
    assert len(calls) == 2  # .env + ~/.claude.json
    calls.clear()
    monkeypatch.setattr(doctor_host.plat, "IS_WINDOWS", False)
    doctor_host.check_secret_perms(root, icacls_save=lambda p: calls.append(p) or CLEAN,
                                   user_sid=lambda: ME, home=home)
    assert calls == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_dot_claude_json_is_checked_on_posix_too(tmp_path):
    root, home = _tree(tmp_path, names=())
    home.chmod(0o750)  # a 0755 tmp home is world-traversable: its own WARN (SP-5)
    (home / ".claude.json").chmod(0o600)
    assert doctor_host.check_secret_perms(root, is_windows=False, home=home)[0] == "PASS"
    (home / ".claude.json").chmod(0o644)
    st, det = doctor_host.check_secret_perms(root, is_windows=False, home=home)
    assert st == "WARN" and ".claude.json" in det


# --- SEC1-04: icacls / whoami come from %SystemRoot%\System32, never a PATH or cwd lookup ---- #
def _spy_run(monkeypatch, stdout=""):
    seen: list = []

    def run(argv, **kw):
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 1, stdout, "")
    monkeypatch.setattr(doctor_host.subprocess, "run", run)
    return seen


def test_icacls_and_whoami_run_from_system32(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path / "win"))
    seen = _spy_run(monkeypatch, "x,S-1-5-21-1-2-3-1000\n")
    doctor_host._icacls_save(tmp_path / "f")
    doctor_host._user_sid()
    sys32 = tmp_path / "win" / "System32"
    assert [Path(a[0]) for a in seen] == [sys32 / "icacls.exe", sys32 / "whoami.exe"]


def test_icacls_and_whoami_fall_back_to_the_bare_name_without_systemroot(monkeypatch, tmp_path):
    monkeypatch.delenv("SystemRoot", raising=False)
    monkeypatch.delenv("SYSTEMROOT", raising=False)  # Windows env names are case-insensitive
    seen = _spy_run(monkeypatch)
    doctor_host._icacls_save(tmp_path / "f")
    doctor_host._user_sid()
    assert [a[0] for a in seen] == ["icacls", "whoami"]
