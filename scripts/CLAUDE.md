# `scripts/`

Programs run by a person, by CI, by a skill, or by the installer. None is a hook. Standard library only; the docstring of each says how to use it.
`--check` and `--dry-run` never write and exit 1 when something differs. Generated tracked files are written with `newline="\n"`.

| Script | What to know |
|---|---|
| `bump_tools.py` | raises the versions in `installer/tools.lock.json` to releases at least seven days old, with their hashes. Read what changed first |
| `release.py` | says whether a commit can be a release, and signs the tag (`docs/RELEASING.md`) |
| `statusline.py` | runs on every refresh, so it is one file and never raises |
| `model-mode.py` | shows pin, modes, plan and usage guard; pins or clears one repository; `set`, `ban` and `end` store what he meant when the prompt hook left it to the lead, and only what his own prompts named |
| `codefind.py` | finds text, definitions, uses and package dependencies in a repository of any size without an index; its last line says what was covered. Needs `rg` and `ast-grep` |
| `restore_sessions.py`, `restore_launch.py` | which sessions come back, and opening one. Success is the session's own sign of life, never the exit code of tmux: for seven weeks every restore was booked as done and none had worked. `--dry-run` first |
| `vendor_skill.py` | copies third-party skills at a reviewed commit and applies our changes from `hooks/skills-sources.json`. Never edit a copied file: the next run replaces it. A tag that moved is refused until `<name> --ref <tag>`. Git runs with `core.autocrlf=false`, or every hash changes on Windows |
| `validate_skills.py`, `skills_lib.py` | the skill catalogue; `--listing` shows what each skill costs a session |
| `validate_mods.py` | the contract of the mods, then Claude Code's own check and their tests; `SKIPPED` when the tests did not run |
| `grep_gates.py`, `validate_imports.py` | seven rules for code that must run on every system and may be public; the seventh is the second script (hidden characters, unpinned programs, private data), which leaves `docs/archive/` out. An exception needs a row with a reason in its `_ALLOW` |
| `secrets_scan.py` | looks for this machine's own secret values in what would be public; prints names, never values |
| `prove_test_fails.py` | runs new tests on the code before the change in a temporary worktree; a test that passes there proves nothing |
| `prompt_replay.py` | what the prompt hook would have said to this machine's real prompts, in order, with a temporary state folder; counts and times only, never a prompt; `--labels` scores labelled rows, `--hint` switches the agent hint on; exit 1 when the hook raised or answered machine text |
| `context_cost.py` | what a session or an agent carries before it does anything |
| `agent_costs.py` | which model really answered, per day and agent type, with list-price cost; the price table carries the date it was read |
| `add-db-mcp.py` | a server for one project: a read-only database, Reticle or draw.io; writes `${VAR}`, never a secret. `.mcp.json` is shared, so it keeps plain `npx`; where this machine's Node is too old, a local-scope entry in `~/.claude.json` starts the server with `bin/mercy-run`. That entry starts without a question, so its npx runs in `state/npx`: in the project it would take `node` and `sh` from there, also with `--prefix`. `is_ours` compares the start commands word for word: when one changes, keep the old one there. It takes the Node check from `installer/` and `hooks/lib/` |
| `drop_folder_lists.py` | takes the list of folders that versions up to 5 wrote out of the root `CLAUDE.md` of a user's projects. Changes files outside this package, so only on the owner's word; without `--apply` it only says what would go |
| `openmontage_engine.py` | installs OpenMontage (AGPL-3.0, 1.4 GB, outside this repository) when the skill `video` needs it. It leaves a checkout with local edits alone. Raise `PIN` only after a look at upstream |
| `sudo-askpass.example.sh` | becomes the private `sudo-askpass.sh` only when the owner put `LOCAL_SUDO_PASS` into `.env` |
