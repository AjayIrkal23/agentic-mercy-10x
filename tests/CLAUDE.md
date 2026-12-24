# `tests/`

Installer, doctor, scripts, skills, agents and workflows. Hook tests are in `hooks/tests/`. Run: `python3 -m pytest tests -q`.

- A test says what a user would notice. No tests of wording, and none that only repeat the code.
- Never the live machine: use the fixture `machine` (home, `~/.claude`, tools folder and PATH under `tmp_path`, with a space in the name).
  `Path.home()` reads `USERPROFILE` on Windows, so both are set. Any test that starts a real graphify, jcodemunch or jdocmunch needs it.
  `box` is the same machine with the real settings template: `box.install()` runs the settings step of an install.
- Parts for one system are tested on every system with fakes: `winfakes.py` (registry, started programs, archives), `oomfakes.py` (systemd and
  `/proc`), `launcherfakes.py` (a PC for `bin/claude`), `ccfakes.py` (the commands of Claude Code), `repofakes.py` (a published package). What only the real system can show runs in CI.
- Standard library and pytest only, and always `encoding="utf-8"`.
- `conftest.py` puts hook state and telemetry into temporary folders and restores the environment after each test. A script that starts the
  dispatcher itself needs `CLAUDE_HOOK_STATE_DIR` too, or it writes into the live state.

| File | What it holds |
|---|---|
| `test_tools_lock.py`, `test_deps.py` | versions, hashes, whose copy of a program stays |
| `test_settings_files.py` | nobody's settings get looser or lost, and every link of the dispatcher is started by some hook |
| `test_settings_effort.py` | `max` stays reachable; a saved effort level moves on to the next model of its family |
| `test_mcps_plugins.py`, `test_plugins.py` | servers; plugins and their marketplaces; what the user changed or removed stays so |
| `test_package_update.py`, `test_landing.py`, `test_self_update.py` | first copy and later versions; no moment without a hook file; signed releases and the way back. Real git (`repofakes.py`) |
| `test_daily.py` | the daily run: once a day, never in the way, and what it does when memory is short |
| `test_post_steps.py` | a browser that loads slowly does not hold up an install, and nothing of it stays behind |
| `test_leave_project.py` | no entry of the installer starts a program in the folder it was called from |
| `test_machine_parts.py` | shell files, services, registry |
| `test_uninstall.py` | everything of ours goes, from version 5 too; files of the user keep their links, rights and bytes |
| `test_ollama_setup.py` | a server that answers is used, one that somebody switched off stays off |
| `test_install_entry_run.py` | the Windows entry for real, on Windows only, behind two guards |
| `test_doctor.py`, `test_doctor_win.py` | what each health row calls broken |
| `test_claude_wrapper.py`, `test_claude_wrapper_model.py` | the launcher: scope and limits; whose choice of a model wins, and commands that are no session |
| `test_oomguard_*.py`, `test_doctor_oomguard.py` | the memory guard. `_integration` asks the real systemd of this machine; the one real memory kill needs `CLAUDE_TEST_LIVE_OOM=1` |
| `test_restore_sessions.py`, `test_restore_launch.py` | which sessions come back and what stops the run; opening one |
| `test_restore_real.py`, `realclaude.py` | the same with the real Claude Code and tmux in a box without network, so without a model. Skipped without bubblewrap, tmux and Claude Code |
| `test_prove_test_fails.py` | the script with real git, pytest and go, and a stand-in for Vitest |
| `test_prompt_replay.py` | the replay on a made-up history and transcript |
| `test_agent_costs.py` | every response counts once, for the model that answered |
| `test_add_db_mcp.py` | a server for one project lands only there, at an exact version |
| `test_excalidraw_*.py`, `excalidrawfakes.py` | the whiteboard: guard and page (also with the real server and a browser when the locked npm folder is installed), port, launcher, setup per system, and how it goes again. Never port 3939: a board of the user may run there |
| `test_agent_frontmatter.py` | every agent file is valid, small, on the model of the policy, and names only tools, skills and scripts that exist |
| `test_skills_catalogue.py` | the skill catalogue is clean, and `validate_skills.py` notices each kind of fault |
| `test_workflows.py`, `test_workflow_{spec,build,compare,proof}.py` | the saved workflows in a stand-in runtime: lost agents, limits, who gets what, and that nothing open is called complete |
| `test_workflow_{pieces,diff,packages}.py` | their file work on small real repositories |
| `test_vendor_*.py` | copying third-party skills, against a small git repository made by the test |
| `test_app_security_scan.py` | the scan's `python3` for Windows really is one, and its command switches on what the installer brings switched off |
| `test_skill_scripts.py` | scripts that skills bring along, run for real: deployment watcher (mock Coolify), page measurement (Chrome) |

Every other file says in its first line what it holds. `fixtures/hook-events/` holds one made-up payload per event; the doctor uses them too.
