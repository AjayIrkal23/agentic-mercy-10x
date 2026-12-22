# `workflows/`

Saved workflows, run with `Workflow({name, args})`. What each does, its arguments and its result: [`../docs/WORKFLOWS.md`](../docs/WORKFLOWS.md).

| File | Role |
|---|---|
| `spec.js`, `build.js`, `audit.js`, `review.js`, `migrate.js` | the scripts; plain files, edit them directly |
| `pieces.py` | the file work a script cannot do: cuts a repository into parts, keeps the queue on disk, merges findings |
| `pieces_tree.py` | its command `tree`: a repository in pieces, the queue, and what a reader left behind |
| `pieces_change.py` | its command `diff`: a change in parts, without what was read already; `screens`: the design check for the last step of `build` |
| `pieces_packages.py` | its command `packages`: checks the file, who owns what, waves, what an earlier run began |
| `pieces_before.py` | keeps the state before a build, as a commit without a branch; its command `before` runs a command there, or on the present state without some files |
| `pieces_spec.py` | its command `spec`: which document a run folder is about, and how far an earlier run got |
| `pieces_common.py` | what they share: git, which files count, cutting, free memory |

Traps:

- A script has no file access and no clock: `Date.now()`, `Math.random()` and `new Date()` throw. The first agent runs `pieces.py` and returns its JSON.
- The part between `--- shared` and `--- end of shared ---` is the same text in every script, because a script cannot import. Change all of them;
  a test compares them.
- `agent()` returns `null` when an agent died and also when a usage limit hit. `ask()` tries once more, lists the loss in `lost`, and stops starting agents
  after two silent ones.
- A result is complete when `open_points` (`build`, `spec`) or `not_read`, `unsure` and `lost` (`review`) are empty. A new step that can fail needs its line there.
- Every call has an `agentType` and mostly no `model`: the agent file and the model rules decide. The final check of `review` names Opus on purpose.
- An `agentType` that does not exist makes `agent()` throw "agent type ... not found". `spec` catches that for the readers of the plugin `egm@egm` and runs
  the same reader as `Explore` with a short task. The plugin's files name no model and no effort, and a type that `hooks/model-policy.json` does not list
  runs on those of the main session, which is Opus. So the readers have their rows there, and `spec` names the effort.
- An `effort` in a script is for the smaller plans. On Ultra every agent thinks at `xhigh`, and a script can only raise that (`least_effort` in
  `hooks/model-policy.json`).
- `git` lists what programs write beside the source as well, unless the project ignores it: our module graph (`graphify-out/`) grows during a build. `TOOL_DIR`
  in `pieces_common.py` keeps that out of a change. Test in a folder below the home folder: below `/tmp` and `/var/tmp` nothing is indexed, and nobody sees it.
- The readers of `spec` get the document and their task, never the notes, the owner's words or the opinion of the planner. That is what makes them useful;
  only the reader `requests` gets his words. The reader that compares in `build` is told to leave the reports closed, for the same reason.
- What counts as serious decides whether `spec` ends. Defined as "they would have to guess", two rounds brought 16 and 9 points. Of the nine, four were
  made by the corrections of the first round, and three were points of it that had only been half settled. Defined as "the owner would get something wrong
  or missing", the next round ended it, but then readers call almost everything small. So the first round is answered for its small points too, and those
  of the last round go to the workers.
- He works in one repository with two sessions at once. A worker that was told "nobody else works in it" would complete the half-done file of the other
  one, and a check over everything turns that file, or a test that was red for months, into a failure of the build. So the workers name what they change
  outside their package, and the last check needs a proof for what it calls older or somebody else's. The review does the same with `git show`.
- His own uncommitted change in a file of a package looks like a deviation of the build to everybody who compares with the start commit. A worker renamed his menu
  entry back. So `packages` returns these files (`open`), and the sentence `HIS` in `build.js` goes to everybody.
- What an agent returns follows the words of the schema. Without "a test that had to fail first is no check" every worker listed its red test as a failed
  check, and each got a second, stronger worker. So did a finished package whose worker had run the whole suite too and listed a test that was red for
  weeks; and it stayed "partly" for good. Without a field for remarks, "tests ran on Node 24" stood among the open points and nothing was ever complete.
- The lead reads the result object, and a long one reaches it cut off at the end. What is open comes first, and every list of findings says what became of
  them: a bare list of differences was reported to the owner as still missing, although all were built.
- The planner of `spec` saves the object it returns in the run folder after each step (`brief.json`, `draft.json`, `round-<n>.json`). The next run goes on from these files.
- The top-level `return` is legal in a workflow and an error for `node --check`; `tests/test_workflows.py` checks the syntax the right way.
- An agent with a schema is through when it has returned its object. A SubagentStop hook can no longer send it back, and gets no `last_assistant_message`: whatever a hook
  should achieve at that moment belongs into the script. The object stands in the transcript (`lib/spawn_ledger.py` reads it there).
- `.claude/runs/` can be closed to an agent outside bypass mode, whatever the allow rules say. The agent then returns its result and says so.

Tests: `python3 -m pytest tests -q -k workflow`. They run the scripts in `tests/fixtures/workflows/stub.mjs`, without a model.
