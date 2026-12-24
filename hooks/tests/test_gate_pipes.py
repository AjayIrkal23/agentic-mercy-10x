"""The settings gate, inside `~/.claude/hooks`: names that one step hands to another, through a process substitution, a file, an array or `parallel`. The plain pipes are in
`test_gate_reach_by_folder.py`."""
import pytest

from test_gate_reach_by_folder import decision, home  # noqa: F401 (home is a fixture)


@pytest.mark.parametrize("command", [
    "while read f; do rm \"$f\"; done < <(ls *.py)", "while IFS= read -r f; do echo \"$f\"; rm -f \"$f\"; done < <(find . -name '*.py')", "ls *.py | while read -r f; do echo \"$f\"; rm \"$f\"; done",
    "while read f; do rm $f; done <<< \"$(ls *.py)\"", "while read f; do rm $f; done < list.txt", "while read f; do rm \"$f\"; done <<< dispatch.py",
    "xargs -a list.txt rm", "xargs --arg-file=list.txt rm -f", "xargs rm < list.txt", "xargs rm < <(ls *.py)", "sort -u < list.txt | xargs rm", "rm $(< list.txt)",
    "mapfile -t a < <(ls *.py); rm \"${a[@]}\"", "readarray -t a < <(ls *.py); echo ok; rm ${a[@]}", "mapfile a < list.txt && rm \"${a[0]}\"",
    "ls *.py | parallel rm", "ls | parallel -j 4 rm {}", "parallel rm ::: *.py", "parallel -a list.txt rm", "parallel rm :::: list.txt", "ls *.py | sudo parallel rm -f"])
def test_a_name_that_another_step_hands_over_is_asked_about(home, command):  # noqa: F811
    assert decision(command, home[0] / "hooks") == "ask"


@pytest.mark.parametrize("command", [
    "while read f; do rm \"$f\"; done < <(ls *.pyc)", "while read -r f; do rm \"$f\"; done < <(find . -name '*.pyc')", "ls *.py; while read f; do rm $f; done < <(ls *.pyc)", "while read f; do wc -l \"$f\"; done < list.txt",
    "while read f; do echo \"$f\"; rm -f /tmp/x; done < list.txt", "xargs -a list.txt wc -l", "xargs rm < <(ls *.pyc)", "mapfile -t a < <(ls *.pyc); rm \"${a[@]}\"", "mapfile -t a < <(ls *.py); echo \"${a[@]}\"",
    "ls *.pyc | parallel rm", "parallel rm ::: a.pyc b.pyc", "ls *.py | parallel wc -l", "rm -f notes.md < /dev/null", "read -p ok x; rm notes.md"])
def test_the_harmless_ones_beside_them_stay_free(home, command):  # noqa: F811
    assert decision(command, home[0] / "hooks") is None


def test_the_same_in_a_project_stays_free(home):  # noqa: F811
    for command in ("xargs -a list.txt rm", "ls *.py | parallel rm", "while read f; do rm \"$f\"; done < <(ls *.py)"):
        assert decision(command, home[1]) is None, command
