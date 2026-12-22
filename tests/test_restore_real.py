"""Restoring with the real program and a real tmux, from the bare environment of a systemd unit. A stand-in on the PATH had hidden for
seven weeks that no session ever came back. No network, so no model."""
from __future__ import annotations

import json
import time

from realclaude import Box, _room, box, real_program  # noqa: F401 (_room and box are fixtures)

pytestmark = real_program
ONE, TWO = "5f0c3a3e-1d2b-4c5d-9e8f-0a1b2c3d4e5f", "6a1d4b4f-2e3c-4d6e-8f90-1b2c3d4e5f60"
RESTORE = ('python3 -B -c "import sys; sys.path.insert(0, \'$HOME/.claude/scripts\'); import restore_launch; restore_launch.EARLY_S = 6; '
           'import restore_sessions; restore_sessions.main([\'--stagger\', \'1\'])"')


def killed(b: Box, sid: str = ONE) -> None:
    """What a crash leaves: a conversation, and an entry of another boot that names the folder Claude was in last."""
    b.conversation(sid)
    now = int(time.time())
    entry = {"sid": sid, "pid": 4190000, "cwd": str(b.repo.parent), "transcript": str(b.transcript(sid)), "kind": "terminal", "started": now - 900, "seen": now - 60,
             "ended": None, "restores": [], "boot_id": "00000000-0000-0000-0000-000000000000"}
    (b.state / "live-sessions" / f"{sid}.json").write_text(json.dumps(entry), encoding="utf-8")


def summaries(said: str) -> list[dict]:
    return [json.loads(ln) for ln in said.splitlines() if ln.startswith("{")]


def test_killed_sessions_really_come_back_and_go_on(box):
    killed(box, ONE)
    killed(box, TWO)
    said = box.run(f"""{RESTORE}
        cd "$HOME/.claude/state/live-sessions"
        for s in {ONE} {TWO}; do
          python3 -c "import json,os,sys; e=json.load(open(sys.argv[1] + '.json')); print('ALIVE', os.path.exists('/proc/%s' % e['pid']), e['source'], len(e['restores']))" $s
          for i in $(seq 20); do grep -q 'Session restored automatically' "{box.transcript(ONE).parent}/$s.jsonl" && echo PROMPT ARRIVED && break; sleep 1; done
        done
        {RESTORE}
        echo WINDOWS $(tmux list-windows -t claude | wc -l)
        kill $(python3 -c "import json; print(json.load(open('{ONE}.json'))['pid'])"); sleep 3
        tmux send-keys -t claude:0 'echo shell-$((40+2))' Enter; sleep 1; tmux capture-pane -p -t claude:0 | grep -o '^shell-42'""")
    first, second = summaries(said)
    assert (first["launched"], first["failed"]) == (2, 0), said
    assert said.count("ALIVE True resume 1") == 2 and said.count("PROMPT ARRIVED") == 2, said
    assert second["plan"] == [] and "WINDOWS 2" in said, said  # they are open: no second copy
    assert "shell-42" in said, said  # the window outlives the session


def test_a_session_that_does_not_come_back_is_no_success(tmp_path):
    b = Box(tmp_path, installed=False)  # the fault of the old version: the program is not found
    killed(b)
    said = b.run(RESTORE)
    out = summaries(said)[0]
    assert (out["launched"], out["failed"]) == (0, 1) and "real binary not found" in out["plan"][0]["reason"], said
    row = json.loads((b.state / "oomguard.events").read_text(encoding="utf-8"))
    assert row["ok"] is False and "real binary not found" in row["why"] and row["name"] == "repo"


GUARD = "python3 -B $HOME/.claude/hooks/tools/memwatch.py --interval 1 --config"
STARVING = {"tiers": {"warn": {"mem_available_mb": 10 ** 9}, "crit": {"mem_available_mb": 10 ** 9}},
            "kill_policy": {"emergency_mb": 10 ** 9, "victim_min_mb": 10 ** 9}}
FINE = {"tiers": {"warn": {"mem_available_mb": 1}, "crit": {"mem_available_mb": 1}}, "restore": {"ok_hold_s": 1, "every_s": 2}}


def test_the_guard_stops_an_idle_session_and_brings_it_back_without_a_word(box):
    for sid in (ONE, TWO):
        box.conversation(sid)
    for name, cfg in (("starving", STARVING), ("fine", FINE)):
        (box.home / f"{name}.json").write_text(json.dumps(cfg), encoding="utf-8")
    said = box.run(f"""
        cd "$HOME/.claude/state/live-sessions"
        pid_of() {{ python3 -c "import json,sys; print(json.load(open(sys.argv[1] + '.json'))['pid'])" $1 2>/dev/null; }}
        there() {{ [ -d /proc/$(pid_of $1)/fd ] && echo True || echo False; }}
        wait_for() {{ for i in $(seq 60); do [ "$(there $1)" = True ] && return; sleep 0.5; done; }}
        tmux new-session -d -s his -c "{box.repo}" "$HOME/.local/bin/claude --resume {ONE}"; tmux new-window -t his: -c "{box.repo}" "$HOME/.local/bin/claude --resume {TWO}"
        wait_for {ONE}; wait_for {TWO}; echo BEFORE $(there {ONE}) $(there {TWO})
        touch -d '20 minutes ago' "{box.transcript(ONE)}"; touch "{box.transcript(TWO)}"
        timeout 5 {GUARD} $HOME/starving.json; echo TYPED-JUST-NOW $(there {ONE})
        touch -a -d '20 minutes ago' $(readlink /proc/$(pid_of {ONE})/fd/0)
        timeout 9 {GUARD} $HOME/starving.json
        echo STOPPED $(there {ONE}) $(there {TWO}) MARK $(cat {ONE}.stopped)
        rm $HOME/.claude/state/mem-pressure.json; python3 -B $HOME/.claude/scripts/restore_sessions.py --dry-run
        timeout 40 {GUARD} $HOME/fine.json &
        wait_for {ONE}; echo BACK $(there {ONE}) $(ls | grep -c stopped)""")
    assert "BEFORE True True" in said and "TYPED-JUST-NOW True" in said, said  # a terminal that was used a moment ago
    assert "STOPPED False True MARK idle" in said, said
    assert [(p["sid"], p["action"]) for p in summaries(said)[0]["plan"]] == [(ONE, "launch")], said
    assert "BACK True 0" in said and "Session restored automatically" not in box.transcript(ONE).read_text(encoding="utf-8"), said
    assert "stopped the idle session in repo" in said
