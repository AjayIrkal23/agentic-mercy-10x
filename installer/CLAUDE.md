# `installer/`

One pass (`selfheal.run_pass`) is install, repair and update at once: every step looks first and changes only what differs. The doctor uses
the same rules in plan mode, so both always agree. `bootstrap.py` puts the files into `~/.claude` and starts again from there.

| Question | File |
|---|---|
| Which program, and which older copy of the user is good enough | `manifest.json`, `deps.py`; `probe.py` starts it |
| How it gets here | `sources.py` (one function per kind of dependency), `node_js.py`, `windows.py`, `macos.py`; `safe_fetch.py` downloads, `unpack.py` unpacks |
| Which version and hash | `tools.lock.json`, `python/*.txt`, `node/`; raised with `scripts/bump_tools.py` |
| Where programs lie, what is ours | `places.py`, `receipt.py` |
| Settings | `render.py` (build), `settings_merge.py` (three-way merge), `settings_file.py` (first install, version 5) |
| Servers, plugins | `mcps.py`, `plugins.py` |
| The package's own files, updates, the way back | `package.py`, `landing.py` (files change under open sessions), `releases.py` (which one, and may it come in), `self_update.py`, `daily.py` |
| The memory guard (Linux) | `oomguard_setup.py`, `oomguard_unit.py`, `oomguard_attach.py` |
| Health | `doctor.py`, `doctor_*.py` |
| What earlier versions left behind | `outside.py`, `files.v5.json` (dropped rules, agents and skills of version 5, with hashes) |
| Removal | `uninstall.py` |

**Rules that cost something to learn**

- "It is there" is not "it is right": a raised version reaches a machine only through the comparison with the lock. What the user installed
  stays when it reaches `min`, and only what the receipt names as ours is ever removed.
- A program of ours counts only when it starts (`probe.dead`). ast-grep's build for musl needs a loader that Ubuntu does not have; it was reported as
  installed on every Linux machine and never ran once.
- Never make a stranger's machine less careful. A setup without a permission mode keeps none. Version 5 broke this.
- Claude Code saves the effort level under the model's id, so a new model silently starts at its own default. When a new version of a model
  comes out, put its id into `modelSettings` of the template: the render then takes over the level the user saved for the one before. The
  template sets no `maxEffortLevel` and no `CLAUDE_CODE_SUBAGENT_EFFORT`; the first caps `/effort max`, the second keeps it from the agents.
- `uv tool install --constraints` does not check hashes. `uv pip sync --require-hashes` does.
- No age limit for packages in the user's own `.npmrc` or `uv.toml`: with `min-release-age` `npm update` goes back a version and rewrites the lockfile, and
  `exclude-newer` makes `uv sync --locked` fail in every project (tried 2026-12-22). Ours have hashes; `bump_tools.py` takes nothing younger than a week.
- A folder that the user names holds other things. With `AGENTIC_MERCY_TOOLS_DIR=D:\Dev` one pass would have deleted most of `D:\Dev\Git` and taken their
  entries off the PATH. So `places.tools_dir()` is always a folder of ours alone, and only below it anything is deleted without a question whose it is.
- `~/.local/bin` comes first on the PATH, so a link there replaces the command of the same name everywhere. Ours for `node` put nvm out of work, and a daily
  run that an editor had started did not see `~/go/bin` and put another major version of golangci-lint in front of theirs. So the installer adds the PATH of a new
  terminal to its own (`places.put_on_path`), looks behind our folder, and steps back when they installed a good one later (`deps.find`).
- A download timeout is the time of silence, not of the whole file; with an hour, a dead address stopped the install for an hour. The browser for playwright
  (170 MB) gets five minutes in an install; after that the daily run loads it, which is due at once then (`selfheal._post_steps`).
- Settings of servers go to `claude mcp add-json ... -` on standard input: in the command line, everybody on the machine could read keys.
- `ours` of a server in the manifest is a form, and strangers have the same form: the address of context7, `semgrep mcp`. It counts only on a machine that
  came from version 5 (`mcps.is_ours`). Elsewhere it took over their entries, with their key, and the uninstaller then removed them.
- A server moves from `mcp_servers` to `retired` when we stop shipping it, and its `ours` there lists every form any version of ours
  registered (`sequential-thinking` had no version pin until 4.3). `mcps.retire` takes it away once; a receipt row that is back afterwards
  means a rollback ran the old installer, and it goes again.
- `CLAUDE_CONFIG_DIR` is set only for another folder. Set to `~/.claude`, Claude Code looks for `~/.claude/.claude.json` and misses every server.
- Claude Code itself is `claude_code.real()`, never `bin/claude`, which would start a session scope.
- graphify replaces a skill folder with its stamp on the first command after an upgrade; `GRAPHIFY_NO_AUTO_REFRESH=1` and no stamp stop it.
- Marketplaces are added at a commit somebody read (`owner/repo#<sha>`). ponytail stays at 5.3.2: 5.4.0 reads every transcript on each start.
- jcodemunch without its `config.jsonc` offers six menu tools, and agents lose the index silently. The bundle must hold every tool an agent names.
- jcodemunch, jdocmunch, graphify, context7 and semgrep load at the start (`alwaysLoad`), because a tool that shows only its name is not used.
  Every session and every agent without a tool list of its own pays for them: 16,600 tokens with the lists cut as they are, 29,300 uncut.
  Measure it again after raising one of them (`scripts/context_cost.py`); switch off what nobody uses rather than hiding a server.
- On a Mac `/usr/bin/python3` is 3.9 or a dialog, Claude's temporary folder is `/tmp`, and there is no `/proc`.
- On Windows a running `.exe` cannot be replaced but renamed, links need special rights, and the bash of WSL or the Store's Python do not count.
- `installer/doctor.py --json`, `install.py --headless`, `--ci` and `state/` files are read by the version before or after this one during an
  update. Change them only so that both sides still work.
- `/tmp` can be memory. Large files go to `<tools>/cache`, and there the render sets `CLAUDE_CODE_TMPDIR=/var/tmp`. A restart does not empty that
  folder: systemd-tmpfiles removes what is 30 days old. An open session keeps the folder it started with (tried with 2.1.355).
- A hook whose script is missing ends with 2, and Claude Code reads 2 as "block": no prompt gets through, in any session. So files change through
  `landing.land`, never through `git reset` or `git merge` alone, and uninstall takes the hooks out of `settings.json` before it deletes a file.
- On a full disk git deletes the old file and leaves the new one empty, so `landing.land` looks for room first. At a first copy `.git` comes in last: a
  copy that was stopped with `.git` already there passed for a finished one, and the next run ended with 0 and had installed nothing.
- `~/.claude/skills`, `hooks` and others can be links into somebody's dotfiles. git puts folders of its own in their place, so `package._unfold` makes a
  folder with a link to each thing of theirs first. `Path.resolve()` leaves `~/.claude` through such a link.
- The daily run shares the machine with his work: low priority, one download at a time, its own scope with 2 GB, and nothing while memory is short.
- It is started by a session, in the open project, and the doctor is called from anywhere. Programs read settings from that folder: `ast-grep --version` loaded a
  library that a project's `sgconfig.yml` named. So every new entry calls `places.leave_project()` first.

**Proof:** `python3 install.py --ci` with a throwaway `HOME`, then a clean container: twice, over an existing setup, and an upgrade. The CI job
`install` does it on all systems before a release. Lines and folders outside `~/.claude` go into the receipt, or uninstall cannot find them.
