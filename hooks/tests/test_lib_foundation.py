"""lib/platform.py, repo_context.py, code_files.py and hook_telemetry.py: what every hook stands on."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))

from lib import hook_telemetry, model_state, platform as plat, repo_context as rc  # noqa: E402
from lib.code_files import is_infra_root  # noqa: E402
from lib.scrub import scrub  # noqa: E402


# --- platform ------------------------------------------------------------------------------------------------------ #
def test_a_slug_is_stable_and_safe():
    assert plat.slugify_path("/a/b/My Repo/") == plat.slugify_path("/a/b/My Repo")
    assert plat.slugify_path("/a/b/My Repo").startswith("My-Repo-") and "/" not in plat.slugify_path("/a/b c")


@pytest.mark.parametrize("raw, want", [
    ("", "http://127.0.0.1:11434"), ("localhost", "http://127.0.0.1:11434"), ("0.0.0.0", "http://127.0.0.1:11434"),
    ("192.0.2.10", "http://192.0.2.10:11434"), ("192.0.2.10:8080", "http://192.0.2.10:8080"), ("http://192.0.2.10:11434/", "http://192.0.2.10:11434"),
    ("https://ai.example/ollama", "https://ai.example:443/ollama"), ("http://192.0.2.10", "http://192.0.2.10:80"),
    ("[::1]:11434", "http://[::1]:11434"), ("host:notaport", "http://host:11434")])
def test_every_form_of_ollama_host(raw, want):
    assert plat.ollama_url({"OLLAMA_HOST": raw}) == want


def test_which_ollama_is_this_machine():
    assert plat.is_loopback_url(plat.ollama_url({})) and plat.is_loopback_url("http://[::1]:11434")
    assert not plat.is_loopback_url("http://192.0.2.10:11434")


def test_ollama_host_comes_from_the_settings_file_when_a_terminal_has_no_environment(tmp_path, monkeypatch):
    settings = tmp_path / "settings.user.json"
    settings.write_text('{"env": {"OLLAMA_HOST": "192.0.2.10"}}', encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert plat.ollama_url() == "http://192.0.2.10:11434"
    settings.write_text("not json", encoding="utf-8")
    assert plat.ollama_url() == "http://127.0.0.1:11434"
    monkeypatch.setenv("OLLAMA_HOST", "")  # set but empty means the default
    assert plat.ollama_url() == "http://127.0.0.1:11434"


def test_a_file_is_written_whole_and_replaced_whole(tmp_path):
    target = tmp_path / "deep" / "f.txt"
    assert plat.atomic_write(target, "one") and plat.atomic_write(target, "two")
    assert target.read_text(encoding="utf-8") == "two" and [p.name for p in target.parent.iterdir()] == ["f.txt"]


def test_a_program_that_is_missing_or_too_slow_is_a_result_and_no_exception(monkeypatch):
    assert plat.run(["___no_such_program___"]).returncode == 127

    def late(cmd, **_):
        raise subprocess.TimeoutExpired(cmd, 1, output=b"partial \xff", stderr=b"err\n")
    monkeypatch.setattr(subprocess, "run", late)  # on POSIX the output of a timeout is bytes, also in text mode
    done = plat.run(["x"], timeout=1)
    assert (done.returncode, done.stdout, done.stderr) == (124, "partial �", "err\n")
    assert plat.run(["x"], timeout=1, text=False).stdout == b"partial \xff"


def test_pid_alive():
    assert plat.pid_alive(os.getpid()) is True and plat.pid_alive(2_147_480_000) is False


def test_a_process_group_ends_as_a_whole():
    proc = plat.popen_new_group([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert proc.poll() is None
        plat.kill_tree(proc.pid)
        assert proc.wait(timeout=10) != 0
    finally:
        proc.kill()


def test_a_process_group_on_windows_has_its_own_flag(monkeypatch):
    seen = {}
    monkeypatch.setattr(plat, "IS_WINDOWS", True)
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.update(kw))
    plat.popen_new_group("echo hi", shell=True)
    assert seen["creationflags"] == 0x00000200 and "start_new_session" not in seen


def test_one_holder_per_lock_file(tmp_path):
    with plat.try_lock(tmp_path / "x.lock") as mine:
        assert mine
        with plat.try_lock(tmp_path / "x.lock") as second:
            assert not second
    with plat.try_lock(tmp_path / "x.lock") as again:
        assert again


def test_what_most_hooks_never_use_is_not_loaded():
    """Every tool call pays for the imports: subprocess, shutil and tempfile were a fifth of it."""
    code = "import sys, pathlib; its = set(sys.modules)\n" \
           "sys.path.insert(0, sys.argv[1]); from lib import platform, gate_state, repo_context, hook_telemetry\n" \
           "import types; print([n for n in ('subprocess', 'shutil', 'tempfile', 'inspect', 'urllib.parse')\n" \
           "                     if n not in its and type(sys.modules.get(n)) is types.ModuleType])"  # up to 3.12 pathlib itself loads urllib.parse
    done = subprocess.run([sys.executable, "-I", "-c", code, str(HOOKS)], capture_output=True, text=True, timeout=30)
    assert done.stdout.strip() == "[]", done.stderr


# --- repositories -------------------------------------------------------------------------------------------------- #
def test_the_home_folder_is_a_ceiling_and_no_repository(tmp_path, monkeypatch):
    home, repo = tmp_path / "home", tmp_path / "home/work/repo"
    for folder in (home / ".git", repo / ".git", repo / "src"):
        folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Path.home() on Windows
    assert Path.home().resolve() == home.resolve()
    for outside in (home, home / "work", home / "nowhere" / "..", Path(home.anchor)):
        assert rc.git_root(outside) is None
    assert rc.git_root(repo / "src") == rc.git_root(repo / "src/new.ts") == repo.resolve()


def test_the_key_of_a_repository_is_the_same_everywhere(tmp_path):
    (tmp_path / ".git").mkdir()
    short, long = rc.repo_key(tmp_path), rc.repo_key(tmp_path, digits=12)
    assert short == f"{tmp_path.resolve().name}-{short[-8:]}" and long.startswith(short) and rc.repo_key(f"{tmp_path}/.") == short
    assert model_state.repo_key(tmp_path) == long


def test_which_folders_are_never_indexed(tmp_path):
    home = Path.home()
    assert all(map(is_infra_root, (home, home / ".claude", home / ".codex", HOOKS.parent)))
    assert not is_infra_root(home / "projects" / "app") and not is_infra_root(None)
    for part in ("hooks/dispatch.config.json", "installer/manifest.json"):  # a clone of this package anywhere
        (tmp_path / part).parent.mkdir()
        (tmp_path / part).write_text("{}", encoding="utf-8")
    assert is_infra_root(tmp_path)


# --- the log ------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("text, kept", [
    ("DB_PASSWORD=hunter2hunter2 next", "DB_PASSWORD=[REDACTED] next"), ('{"api_key": "abc def ghi jkl"}', '{"api_key": "[REDACTED]"}'),
    ("Authorization: Bearer abcdefgh12345", "Authorization: Bearer [REDACTED]"), ("postgres://me:secret@h/db", "postgres://[REDACTED]@h/db"),
    ("got ghp_" + "a1B2" * 9 + " back", "got [REDACTED] back"), ("-----BEGIN RSA PRIVATE " + "KEY-----\nabc\n-----END RSA PRIVATE " + "KEY-----", "[REDACTED]"),
    ("test_token_refresh in tokenizer.py, token_store ok", "test_token_refresh in tokenizer.py, token_store ok")])
def test_keys_do_not_reach_a_log(text, kept):
    assert scrub(text) == kept


def test_cleaning_a_flood_takes_no_longer_than_its_length():
    def cost(times: int) -> float:
        began = time.perf_counter()
        for piece in ("token ", "a" * 50 + "_", "password=", "-----BEGIN ", "://a:b"):
            scrub(piece * times)
        return time.perf_counter() - began

    # four times the text takes about four times as long, on a slow machine too; a pattern that reads backwards takes sixteen times
    assert cost(20_000) < 10 * cost(5_000) + 0.5


def test_a_row_is_logged_whatever_it_holds(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_TELEMETRY_DIR", str(tmp_path))
    hook_telemetry.record("stop", "x", session="s", ms=0.5, odd=object())
    row = json.loads((tmp_path / f"hook-fires-{time.strftime('%Y%m%d')}.jsonl").read_text(encoding="utf-8"))
    assert row["link_id"] == "x" and row["ms"] == 0.5
    monkeypatch.setenv("CLAUDE_HOOK_TELEMETRY_DIR", str(tmp_path / "file"))
    (tmp_path / "file").write_text("", encoding="utf-8")
    hook_telemetry.record("stop", "x")  # no folder to write to: no exception
