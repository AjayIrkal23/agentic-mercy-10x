"""shell-write-gate.py: the first shell command that writes into a source file is held back once, so that the file is opened and changed with its own tools.
In the lists REPO is the repository and PAD a scratch folder beside it."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import dispatch  # noqa: E402


def text(command, *lines):
    return "\n".join([command + " <<'E'", *lines, "E"])


def py(*lines):
    return text("python3 -", *lines)


OLD, NEW = "server/src/a.service.ts", "server/src/new.ts"
SCRIPT = py("def sub(p, a, b):", "    s = open(p).read(); assert s.count(a) == 1; open(p, 'w').write(s.replace(a, b))", f"sub('{OLD}', '1', '2')")
WRITES = [
    text("cat > server/src/new.controller.ts", "export const a = 1"),
    "cd server && cat >> src/a.service.ts <<EOF\nx\nEOF",
    f"cat <<'E' > {NEW}\nx\nE",
    f"printf 'x' > \"{NEW}\"",
    f"echo x | tee -a {OLD}",
    f"sed -i 's/1/2/' {OLD} && git diff",
    f"sed -n 1p x; sed -i.bak -e 's/1/2/' {OLD}; rm {OLD}.bak",
    f"perl -0pi -e 's/1/2/' {OLD}",
    text("git apply", f"--- a/{OLD}", f"+++ b/{OLD}", "@@ -1 +1 @@", "-1", "+2"),
    f"Set-Content -Path {OLD} -Value $text",
    # the folder that the step stands in
    "mkdir -p server/src/fresh && cd server/src/fresh && " + text("cat > new.ts", "x"),
    "cd PAD && ls; cd REPO/server && " + text("cat > src/new.ts", "x") + "\ncd PAD",
    "(cd PAD && ls); " + text(f"cat > {NEW}", "x"),
    "D=REPO/server/src; cd $D && sed -i 's/1/2/' a.service.ts",
    # programs
    SCRIPT,
    text("cat > PAD/e.py", f"p = '{OLD}'", "s = open(p).read()", "open(p, 'w').write(s)") + "\npython3 PAD/e.py",
    "S=PAD; " + text("cat > $S/e.py", f"open('{OLD}', 'a').write('x')") + "\npython3 $S/e.py",
    f"python3 -c \"from pathlib import Path; p = Path('{OLD}'); p.write_text(p.read_text(encoding='utf-8').replace('1', '2'))\"",
    f"node -e \"const f = '{OLD}'; fs.writeFileSync(f, fs.readFileSync(f, 'utf8').replace('1', '2'))\"",
    # how a program names its file
    "cd server && " + py("s = open('src/a.service.ts').read()", "for p in ['src/a.service.ts']:", "    open(p, 'w').write(s)"),
    py("EDITS = [", f"    ('{OLD}', '1', '2'),", "]", "for name, old, new in EDITS:", "    p = Path(name)", "    s = open(p).read()", "    p.write_text(s.replace(old, new))"),
    py("root = Path('REPO')", "f = root / 'server' / 'src/a.service.ts'", "with open(f, 'w') as out:", "    out.write('x')"),
    py("base = 'server/src'", "if base:", "    open(f'{base}/a.service.ts', mode='w').write('x')"),
    py("import os", "open(os.path.join('server', 'src', 'a.service.ts'), 'a').write('x')"),
]
NO_SOURCE_FILE = [
    f"cat {OLD} | head -40 > /tmp/part.txt",
    f"sed -n '1,80p' {OLD}",
    f"grep -rn 'open(' {OLD} 2>/dev/null; echo done > /tmp/ok",
    f"npx prettier --write {OLD} && npx eslint --fix {OLD}",
    f"npx supabase gen types typescript --local > {NEW}",
    text("cat > dist/out.js", "x"),
    text("cat > README.md", OLD),
    text("cat > server/src/gone/a.ts", "x"),
    text("cat > PAD/look.py", f"print(open('{OLD}').read())") + "\npython3 PAD/look.py",
    py(f"s = open('{OLD}').read()", "open('/tmp/out.txt', 'w').write(s)"),
    # a text is no command
    "git commit -m 'sed -i is gone from the docs'",
    "git commit -m \"$(" + text("cat", f"cat > {OLD} is what it did, and don't ask", f"sed -i 's/1/2/' {OLD}") + "\n)\"",
    f"echo 'cat > {OLD}' >> notes.md",
    text("cat > PAD/bench.ts", f'import {{ a }} from "REPO/{OLD}";', f"import b from '{OLD}';", "writeFileSync(out, String(a));") + "\nnpx tsx PAD/bench.ts",
    # a scratch folder, also one that the command makes itself
    "mkdir -p PAD/new && cd PAD/new && " + text("cat > lib.js", "module.exports = 1") + "\nnode lib.js",
    "cd PAD; " + text("cat > look.mjs", "x") + "\ncd REPO/server && node PAD/look.mjs",
    "S=PAD; mkdir -p $S/run && cd $S/run && " + text("cat > a.ts", "x") + "\ncd REPO && npx tsx $S/run/a.ts",
    "cd PAD && " + py("p = 'probe.mts'", "s = open(p).read().replace('./a', 'x')", f"s = 'import {{ a }} from \"REPO/{OLD}\";' + s", "open(p, 'w').write(s)"),
    f"cd REPO && git show HEAD:{OLD} > PAD/a.ts && sed -i 's#\"./b\"#\"REPO/server/src/b\"#' PAD/a.ts",
    f"F=PAD/a.ts; cp {OLD} $F; sed -i 's/1/2/;s/3/4/' \"$F\"",
    "cd server && sed -i.bak 's|(a; b)|c|' /dev/null; npx vitest run src/a.service.ts",
    "cd REPO/gone && " + text("cat > new.ts", "x"),
    # what is written is not what is named beside it
    py("for p in ('CLAUDE.md', 'server/CLAUDE.md'):", "    s = open(p).read()", "    open(p, 'w').write(s + 'x')") + f"\ngit diff {OLD}",
    py("s = 'PAD'", f"t = open('{OLD}').read()", "open(s + '/a.test.ts', 'w').write(t)"),
    py(f"out = 'PAD/x.ts'; s = open('{OLD}').read()", "open(out, 'w').write(s)"),
    py(f"p = '{OLD}'", "s = open(p).read()", "p = '/tmp/x.ts'", "open(p, 'w').write(s)"),
    py("import re", "def sub(p, t):", "    open(p, 'w').write(t)", f"sub('PAD/x.ts', re.sub('{OLD}', 'b', 'text'))"),
    # which file it is cannot be said
    py("import os", "s = os.environ['S']", f"open(s + '/{OLD}', 'w').write('x')"),
    py("import os", "os.chdir('PAD')", f"open('{OLD}', 'w').write('x')"),
    py("p = 'server/src/a.service'", "p += '.ts'", "open(p, 'w').write('x')"),
    "cd \"$(cat place.txt)\" && " + text(f"cat > {NEW}", "x"),
    "cd server && python3 -c 'import sys\nopen(sys.argv[1], \"w\").write(\"x\")' PAD/names.txt && npx tsx src/a.service.ts",
    py("this is no Python", f"open('{OLD}', 'w')"),
    # one mechanical change in many files
    "sed -i 's/1/2/' server/src/a.service.ts server/src/b.ts server/src/c.ts",
    "sed -i 's/1/2/' server/src/*.ts",
    "grep -rl 1 server/src | xargs sed -i 's/1/2/'",
    "for f in server/src/a.service.ts server/src/b.ts; do sed -i 's/1/2/' \"$f\"; done",
    # somewhere else, or only for a moment
    text(f"ssh box 'cat > {OLD}'", "x"),
    text("docker exec -i app python3 -", f"open('{OLD}', 'w').write('x')"),
    text("cat > server/src/probe.test.ts", "x") + "\nnpx vitest run server/src/probe.test.ts; rm server/src/probe.test.ts",
]


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path / "temporary"))
    root = tmp_path / "repo"
    for folder in (root / "server" / "src", root / "dist", tmp_path / "pad"):
        folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("dist/\n", encoding="utf-8")
    for file in (root / OLD, root / "server/src/b.ts", root / "server/src/c.ts", tmp_path / "pad/a.ts", tmp_path / "pad/probe.mts"):
        file.write_text("export const a = 1\n", encoding="utf-8")
    return root


def gate(repo, command, **payload):
    """What the dispatcher does with this command: the cheap look first, then the script."""
    link = next(ln for ln in json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]["pre-tool-use"] if ln["id"] == "shell-write-gate")
    command = command.replace("REPO", str(repo)).replace("PAD", str(repo.parent / "pad"))
    call = {"session_id": "s", "cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": command}, **payload}
    if not dispatch._matches(link, call["tool_name"], call):
        return {}
    return dispatch.run_inline(HOOKS / "shell-write-gate.py", [], json.dumps(call)).get("hookSpecificOutput", {})


@pytest.mark.parametrize("command", WRITES)
def test_a_write_into_a_source_file_is_held_back_once(repo, command):
    first = gate(repo, command)
    assert first["permissionDecision"] == "deny" and "Read" in first["permissionDecisionReason"] and ".ts`" in first["permissionDecisionReason"]
    assert gate(repo, command) == {} and gate(repo, WRITES[0]) == {}


@pytest.mark.parametrize("command", NO_SOURCE_FILE)
def test_what_writes_no_source_file_of_the_project_passes(repo, command):
    assert gate(repo, command) == {}


def test_a_windows_path_is_read_in_powershell(repo):
    assert gate(repo, "(Get-Content server\\src\\a.service.ts) -replace '1', '2' | Set-Content server\\src\\a.service.ts", tool_name="PowerShell")


def test_every_agent_and_every_session_hears_it(repo):
    assert gate(repo, SCRIPT) and gate(repo, SCRIPT, agent_id="a1") and gate(repo, SCRIPT, session_id="other")
    assert not gate(repo, SCRIPT, agent_id="a1")


@pytest.mark.parametrize("file, rule", [("server/src/new.ts", "backend"), ("src/pages/new.tsx", "frontend"), ("tools/new.rb", "")])
def test_the_structure_rule_of_the_file_comes_along_when_it_has_not_loaded(repo, tmp_path, file, rule):
    """For a new file nothing is read first, and Claude Code brings the rule only after the first write."""
    texts = {name: (HOOKS.parent / "rules" / f"{name}.md").read_text(encoding="utf-8").split("\n---\n", 1)[1].strip() for name in ("backend", "frontend")}
    talk = tmp_path / "talk.jsonl"
    talk.write_text('{"type":"user"}\n', encoding="utf-8")

    def told(**payload):
        command = f"mkdir -p {file.rsplit('/', 1)[0]} && " + text(f"cat > {file}", "x")
        said = gate(repo, command, transcript_path=str(talk), **payload)["permissionDecisionReason"]
        return [name for name, rules in texts.items() if rules in said]
    assert told() == ([rule] if rule else [])
    talk.write_text('{"attachment":{"type":"nested_memory","path":"~/.claude/rules/%s.md"}}\n' % rule, encoding="utf-8")
    assert told(session_id="later") == []
    assert told(session_id="later", agent_id="a1") == ([rule] if rule else [])  # what the main session read, its agent has not


def test_after_a_compaction_it_starts_over_with_the_rule(repo, tmp_path):
    talk = tmp_path / "talk.jsonl"
    talk.write_text('{"attachment":{"type":"nested_memory","path":"~/.claude/rules/backend.md"}}\n', encoding="utf-8")
    assert "# Backend" not in gate(repo, SCRIPT, transcript_path=str(talk))["permissionDecisionReason"] and not gate(repo, SCRIPT)
    with open(talk, "a", encoding="utf-8") as fh:
        fh.write('{"type":"system","subtype":"compact_boundary"}\n')
    dispatch.run_inline(HOOKS / "session-start.py", [], json.dumps({"session_id": "s", "cwd": str(repo), "source": "compact"}))
    assert "# Backend" in gate(repo, SCRIPT, transcript_path=str(talk))["permissionDecisionReason"] and not gate(repo, SCRIPT)


def test_a_project_without_git_and_a_trial_repository_in_the_temporary_folder_are_free(tmp_path):
    (tmp_path / "plain" / "src").mkdir(parents=True)
    assert gate(tmp_path / "plain", text("cat > src/a.ts", "x")) == {}
    trial = tmp_path / "temporary" / "trial"
    subprocess.run(["git", "init", "-q", str(trial)], check=True)
    assert gate(trial, text("cat > a.ts", "x")) == {}


def test_a_flood_is_read_quickly(repo):
    start = time.perf_counter()
    gate(repo, SCRIPT)
    calm = time.perf_counter() - start
    doubling = [f"def f{i}(p): f{i - 1}(p); f{i - 1}(p)" for i in range(1, 60)]
    for flood in ("echo " * 40_000, "cat a " * 30_000 + ">", "sed -i " * 30_000, "a/" * 80_000 + ".ts; sed -i", "cd x; sed -i " * 15_000, "echo > a.ts " * 20_000, "sed -i " + "-" * 200_000,
                  "sed -i " + "a.ts " * 30_000, "cat > a.ts <<a " * 15_000, "sed -i '" + "\"\\'" * 40_000, "A=ab; " + "A=$A$A; " * 9_000 + "cat > $A.ts", "bash -c 'sed -i " * 9_000,
                  py("open(" * 15_000), py("open(p" + "x" * 90_000), py("open(" + "p + " * 20_000 + "p, 'w')"), py("x = 'ab'", *["x = x + x"] * 7_000, "open(x, 'w')"),
                  py("def f0(p): open(p, 'w')", *doubling, "f59('a.ts')"), py("def f(p): f(p); open(p, 'w')", "f('a.ts')"), text("node", "writeFile(p, a); " * 5_000)):
        start = time.perf_counter()
        gate(repo, flood)
        assert time.perf_counter() - start < 1.5 + 20 * calm, flood[:60]
