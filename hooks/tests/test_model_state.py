"""Where his words are stored and how long they last (lib/model_state), and scripts/model-mode.py. What a sentence means is in
test_model_intent.py, which model comes out in test_model_cases.py."""
from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import model_carry as carry  # noqa: E402
from lib import model_state as S  # noqa: E402

SCRIPT = HOOKS.parent / "scripts" / "model-mode.py"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    return tmp_path / "state"


def git(where, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(where), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    where = tmp_path / "shop"
    (where / "src").mkdir(parents=True)
    git(where, "init", "-q")
    return where


def want(model, scope="only", **more):
    return {"model": model, "scope": scope, **more}


def ban(model, *roles, task=False):
    return {"model": None, "scope": "ban", "no": [{"model": model, "roles": list(roles) or ["*"], "task": task}]}


def in_file(sid="s1"):
    """What the mod and the status line read."""
    return S.load(S._session_file(sid)).get("active")


# --- the pin of a project ------------------------------------------------------------------------------------------- #
def test_one_pin_for_the_whole_repository(repo, tmp_path):
    assert S.set_pin(str(repo / "src"), "opus")
    assert S.pinned(str(repo)) == "opus" and S.pinned(str(tmp_path)) is None and S.pinned(None) is None
    assert S.set_pin(str(repo), None) and S.pinned(str(repo / "src")) is None
    assert not S.set_pin(str(repo), "gpt") and not S.set_pin(None, "opus")


def test_a_linked_worktree_shares_the_pin_of_its_repository(repo, tmp_path):
    git(repo, "commit", "-q", "--allow-empty", "-m", "x")
    git(repo, "worktree", "add", "-q", str(tmp_path / "elsewhere" / "wt"))
    S.set_pin(str(repo), "opus")
    assert S.pinned(str(tmp_path / "elsewhere" / "wt")) == "opus"
    S.set_pin(str(tmp_path / "elsewhere" / "wt"), "sonnet")
    assert S.pinned(str(repo)) == "sonnet"


def test_a_folder_without_git_shares_its_pin_with_what_is_below(tmp_path, monkeypatch):
    films = tmp_path / "films"
    (films / "one" / "cut").mkdir(parents=True)
    S.set_pin(str(films), "opus")
    assert S.pinned(str(films / "one" / "cut")) == "opus" and S.pinned(str(tmp_path)) is None
    S.set_pin(str(films / "one"), None)  # cleared from below, where the session is now
    assert S.pinned(str(films)) is None
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(films))  # set from below: it is meant for the project
    S.set_pin(str(films / "one"), "sonnet")
    assert S.pinned(str(films)) == "sonnet"


def test_a_pin_on_the_home_folder_is_not_one_for_everything_below(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "notes").mkdir(parents=True)
    monkeypatch.setattr(S.Path, "home", staticmethod(lambda: home))
    S.set_pin(str(home), "opus")
    assert S.pinned(str(home)) == "opus" and S.pinned(str(home / "notes")) is None


def test_an_open_session_follows_a_changed_pin(repo):
    S.said("s1", str(repo), want("opus", "project"))
    assert S.active("s1", str(repo))["model"] == in_file()["model"] == "opus"
    S.set_pin(str(repo), "sonnet")
    assert in_file()["model"] == "sonnet"
    S.set_pin(str(repo), None)
    assert S.active("s1", str(repo)) is None and in_file() is None


def test_a_session_that_opens_with_continue_gets_the_pin_into_its_file(repo):
    S.set_pin(str(repo), "opus")
    S.said("new", str(repo))  # a prompt that says nothing about models
    assert (in_file("new")["model"], in_file("new")["scope"]) == ("opus", "project")


def test_a_pin_can_name_the_least_effort_of_the_agents(repo):
    cwd = str(repo)
    assert S.set_pin(cwd, "opus", "xhigh") and S.pinned(cwd) == "opus" and S.pin_effort(cwd) == "xhigh"
    S.said("s1", cwd)
    assert S.load(S._session_file("s1"))["pin_effort"] == "xhigh"  # the mod and the status line read only this file
    S.said("s1", cwd, want("opus", "project"))  # said again without an effort: the one that is there stays
    assert S.pin_effort(cwd) == "xhigh"
    S.said("s1", cwd, want("opus", "project", least="max"))
    assert S.pin_effort(cwd) == in_file()["least"] == "max"
    assert S.set_pin(cwd, "opus", "") and S.pin_effort(cwd) is None and S.pinned(cwd) == "opus"
    assert not S.set_pin(cwd, "opus", "much") and S.pinned(cwd) == "opus"
    S.set_pin(cwd, "opus", "xhigh")
    S.said("s1", cwd, {"model": None, "scope": "off"})
    assert S.pinned(cwd) is None and S.load(S._session_file("s1"))["pin_effort"] is None


# --- /clear, /branch: the same window, another session id ---------------------------------------------------------------- #
@pytest.fixture
def window(repo, monkeypatch):
    """One process of Claude Code: go(session, source) is a SessionStart in it."""
    monkeypatch.setenv("CLAUDE_PID", "4711")
    return lambda sid, source: carry.follow(sid, str(repo), source)


def test_what_he_set_goes_along_when_the_window_gets_a_new_session_id(repo, window):
    cwd = str(repo)
    window("s1", "startup")
    S.said("s1", cwd, want("opus"))
    S.said("s1", cwd, ban("haiku"))
    S.said("s1", cwd, ban("fable", task=True))
    S.said("s1", cwd, want("sonnet", "turn"))
    S.set_effort("s1", cwd, "max")
    window("s2", "clear")
    now = S.active("s2", cwd)
    assert (now["model"], now["scope"], [b["model"] for b in now["no"]], S.effort("s2")) == ("opus", "only", ["haiku"], "max")  # and a new task
    S.said("s2", cwd, want("sonnet", "turn"))
    window("s3", "fork")  # the same conversation goes on
    assert (S.active("s3", cwd)["model"], S.active("s3", cwd)["scope"]) == ("sonnet", "turn")
    S.said("s3", cwd, {"model": None, "scope": "off"})
    S.set_effort("s3", cwd, None)
    window("s4", "clear")
    assert S.active("s4", cwd) is None and S.effort("s4") is None  # what he ended stays ended


def test_a_branch_knows_when_he_wrote_last(repo, window, monkeypatch):
    """Fable for a task stays until he was away for an hour, counted from his last word, not from his choice."""
    now = [1_000_000.0]
    monkeypatch.setattr(S, "time", SimpleNamespace(time=lambda: now[0]))
    window("s1", "startup")
    S.said("s1", str(repo), want("fable", "turn"))
    for _ in range(3):
        now[0] += 3000
        S.said("s1", str(repo))
    window("s2", "fork")
    now[0] += 3000
    S.said("s2", str(repo), new_task=True)
    assert S.active("s2", str(repo))["model"] == "fable"
    now[0] += 3601
    S.said("s2", str(repo), new_task=True)
    assert S.active("s2", str(repo)) is None


@pytest.mark.parametrize("hours,left", [(11, "fable"), (13, None)])
def test_a_model_for_a_task_ends_after_half_a_day(repo, monkeypatch, hours, left):
    now = [1_000_000.0]
    monkeypatch.setattr(S, "time", SimpleNamespace(time=lambda: now[0]))
    S.said("s1", str(repo), want("fable", "turn"))
    for _ in range(2 * hours):
        now[0] += 1800
        S.said("s1", str(repo))
    S.said("s1", str(repo), new_task=True)
    assert (S.active("s1", str(repo)) or {}).get("model") == left


@pytest.mark.parametrize("source", ["startup", "resume"])
def test_a_new_process_or_another_session_takes_nothing_over(repo, window, monkeypatch, source):
    window("s1", "startup")
    S.said("s1", str(repo), want("opus"))
    window("s2", source)  # a new process with an old number, or /resume of another session
    assert S.active("s2", str(repo)) is None
    window("s3", "clear")
    assert S.active("s3", str(repo)) is None
    for pid in ("", "x/../y"):
        monkeypatch.setenv("CLAUDE_PID", pid)
        window("s4", "clear")
    assert S.active("s4", str(repo)) is None


def test_the_file_of_a_window_that_stays_open_does_not_grow_old(repo):
    S.said("s1", str(repo), want("opus"))
    path = S._session_file("s1")
    os.utime(path, (0, 0))
    S.said("s1", str(repo))  # any prompt
    assert path.stat().st_mtime > 0


# --- how long his words last ------------------------------------------------------------------------------------------ #
def test_a_model_for_a_task_ends_with_the_task(repo):
    cwd = str(repo)
    S.said("s1", cwd, want("opus"))
    S.said("s1", cwd, want("sonnet", "turn"))
    S.said("s1", cwd)
    assert S.active("s1", cwd)["model"] == "sonnet"
    S.said("s1", cwd, new_task=True)
    assert (S.active("s1", cwd)["model"], S.active("s1", cwd)["scope"]) == ("opus", "only")


def test_a_ban_holds_for_the_session_and_one_for_a_thing_for_the_task(repo):
    cwd = str(repo)
    S.said("s1", cwd, ban("opus", task=True))
    S.said("s1", cwd, ban("haiku"))
    assert [b["model"] for b in S.active("s1", cwd)["no"]] == ["opus", "haiku"]
    S.said("s1", cwd, new_task=True)
    assert [b["model"] for b in S.active("s1", cwd)["no"]] == ["haiku"]


def test_a_ban_for_one_thing_leaves_opus_only_alone(repo):
    cwd = str(repo)
    S.said("s1", cwd, want("opus"))
    S.said("s1", cwd, ban("opus", task=True))
    assert S.active("s1", cwd)["no"]
    S.said("s1", cwd, new_task=True)
    assert (S.active("s1", cwd)["scope"], S.active("s1", cwd).get("no")) == ("only", None)


def test_a_ban_ends_what_named_only_that_model(repo):
    cwd = str(repo)
    S.said("s1", cwd, want("opus", "project"))
    S.said("s1", cwd, ban("opus"))
    assert S.pinned(cwd) is None and S.active("s1", cwd)["scope"] == "ban"
    S.said("s1", cwd, want("sonnet"))
    S.said("s1", cwd, ban("fable"))
    assert (S.active("s1", cwd)["model"], S.active("s1", cwd)["scope"]) == ("sonnet", "only")


@pytest.mark.parametrize("later,left", [
    (want("sonnet", "turn"), None), (want("sonnet"), None), (want("sonnet", "project"), None),
    (want("sonnet", "part", among=["haiku", "sonnet"]), None),
    (want("sonnet", "part", parts={"default": "sonnet"}), ["default"]),  # "use sonnet for the docs": still no sonnet elsewhere
    (want("sonnet", "part", parts={}), []),  # a mention that nobody can place takes nothing back
    (want("opus", "turn"), [])])
def test_what_he_says_after_a_ban(repo, later, left):
    S.said("s1", str(repo), ban("sonnet"))
    S.said("s1", str(repo), later)
    no = S.active("s1", str(repo)).get("no")
    assert (no and no[0].get("but", [])) == left


def test_a_ban_is_back_when_the_task_that_lifted_it_is_over(repo):
    S.said("s1", str(repo), ban("sonnet"))
    S.said("s1", str(repo), want("sonnet", "turn"))
    S.said("s1", str(repo), new_task=True)
    assert [b["model"] for b in S.active("s1", str(repo))["no"]] == ["sonnet"]


def test_back_to_normal_ends_all_of_it(repo):
    cwd = str(repo)
    for w in (want("opus", "project"), want("opus"), ban("haiku"), want("fable", "turn")):
        S.said("s1", cwd, w)
    S.said("s1", cwd, {"model": None, "scope": "off"})
    assert S.active("s1", cwd) is None and S.pinned(cwd) is None


def test_two_orders_for_parts_of_one_task_add_up(repo):
    S.said("s1", str(repo), want("fable", "part", parts={"plan": "fable"}))
    S.said("s1", str(repo), want("opus", "part", parts={"*": "opus"}))
    assert S.active("s1", str(repo))["parts"] == {"plan": "fable", "*": "opus"} and S.active("s1", str(repo))["model"] == "fable"


# --- effort: his words against the level he picks with /effort ---------------------------------------------------------- #
def test_the_newest_word_about_effort_wins(repo):
    S.set_effort("s1", str(repo), "max")
    assert S.own_effort("s1", "opus", "medium") == "max"  # the level the session had when he spoke
    assert S.own_effort("s1", "opus", "medium") == S.effort("s1") == "max"
    assert S.own_effort("s1", "sonnet", "high") == "max"  # another model brings its own level along
    assert S.own_effort("s1", "sonnet", "low") is None and S.effort("s1") is None  # /effort low
    S.set_effort("s1", str(repo), "high")
    assert S.own_effort("s1", "sonnet", "low") == "high"  # he spoke after that


def test_the_usual_effort_stands_only_above_a_max_that_he_picked(repo):
    S.set_effort("s1", str(repo), "usual")
    assert S.own_effort("s1", "opus", "max") == "usual"
    assert S.own_effort("s1", "opus", "medium") is None and S.effort("s1") is None


def test_the_usual_effort_stands_above_the_effort_of_a_pin(repo):
    """Every request of the main session asks this, so "normal effort" would be over with the first one."""
    S.set_pin(str(repo), "opus", "xhigh")
    S.set_effort("s1", str(repo), "usual")
    assert S.own_effort("s1", "opus", "medium") == S.own_effort("s1", "opus", "medium") == S.effort("s1") == "usual"


# --- files ------------------------------------------------------------------------------------------------------------ #
def test_reading_creates_nothing(repo, state):
    assert S.active("s1", str(repo)) is None and S.pinned(str(repo)) is None and S.own_effort("s1", "opus", "low") is None
    S.said("s1", str(repo))
    assert not state.exists()


def test_a_session_id_is_never_a_path(state):
    S.said("../../x", "/", want("opus"))
    assert [p.parent.name for p in state.rglob("*.json")] == ["sessions"]


def test_a_changed_pin_never_swallows_a_word_said_at_the_same_moment(repo):
    cwd = str(repo)
    S.said("s1", cwd, want("haiku"))
    with ThreadPoolExecutor(2) as pool:
        for i in range(60):
            pins = pool.submit(S.set_pin, cwd, ("opus", None)[i % 2])
            S.set_effort("s1", cwd, S.EFFORTS[i % 5])
            pins.result()
            assert S.effort("s1") == S.EFFORTS[i % 5] and S.active("s1", cwd)["model"] == "haiku"


# --- the script ---------------------------------------------------------------------------------------------------------- #
def run(cwd, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, env=dict(os.environ), capture_output=True, text=True, encoding="utf-8")


def test_the_script_shows_pins_and_clears(repo):
    assert "pin           none" in run(repo).stdout
    assert "pin           opus" in run(repo / "src", "opus").stdout and S.pinned(str(repo)) == "opus"
    S.said("abcdefgh-1", str(repo), want("sonnet"))
    S.set_effort("abcdefgh-1", str(repo), "high")
    shown = run(repo, "status").stdout
    assert "session abcdefgh  Every subagent runs on sonnet for this session" in shown and "High effort." in shown
    assert "pin           opus, at least xhigh effort" in run(repo, "opus", "xhigh").stdout and S.pin_effort(str(repo)) == "xhigh"
    assert run(repo, "opus", "very").returncode == 2 and S.pin_effort(str(repo)) == "xhigh"
    run(repo, "opus")
    assert S.pinned(str(repo)) == "opus" and S.pin_effort(str(repo)) is None
    assert "pin           none" in run(repo, "clear").stdout
    assert run(repo, "gpt").returncode == 2


def test_the_script_tells_the_mod_whether_his_words_still_count(repo):
    S.set_effort("s1", str(repo), "max")
    assert run(repo, "own", "s1", "opus", "medium").stdout.strip() == "max"
    assert run(repo, "own", "s1", "opus", "low").stdout.strip() == "" and S.effort("s1") is None
