# Standing directives

What the owner asked for, why, and what carries it. `tests/test_directives.py` checks that every file named here exists, not the wording.
Adding a row: say who asked, when and why. At each new main model, reread the oldest rows and drop the ones whose reason is gone.

"Text" means the model is trusted with it. "Code" means a hook or test holds it even when the model forgets.

| # | Directive | Reason | Since | Written in | Held by | Review |
|---|---|---|---|---|---|---|
| 1 | Agents and workflows start without asking | He wants help to start by itself | 2026-10 | `CLAUDE.md` | text; `agents/` descriptions | next model |
| 2 | Opus leads and designs, Sonnet does the daily work, the hook picks | Quality where it counts, limits last longer | 2026-12-22 | `CLAUDE.md`, `docs/MODEL-ROUTING.md` | `hooks/opus-guard.py`, `hooks/model-policy.json` | next model |
| 3 | "Opus only", "Sonnet only", "Fable only" hold until he changes them, and "use Opus for this project" pins one repository | He must be able to override | 2026-12-22 | `CLAUDE.md` | `hooks/lib/model_intent.py` | keep |
| 4 | Plan ceilings; Fable only on his word | Other logins have other plans; Fable bills extra | 2026-10 | `docs/MODEL-ROUTING.md` | `hooks/model-policy.json` | next model |
| 5 | No turn cap closes an agent | Caps ended 14 % of agents in mid-work | 2026-12-22 | this file | `tests/test_agent_frontmatter.py` | keep |
| 6 | Work is done when it was checked, part by part | His most common complaint | 2026-12-22 | `CLAUDE.md` | `hooks/finish-check.py` | next model |
| 7 | No dev servers, watchers or app copies | A second copy takes his port | 2026-09-26 | `CLAUDE.md` | `hooks/dangerous-bash-gate.py` | keep |
| 8 | Ask before deleting files or features | He lost work once | 2026-09-27 | `CLAUDE.md` | `hooks/dangerous-bash-gate.py` | keep |
| 9 | Commit and push only when he asks. A push that lands on `main`, `master`, `production`, `prod`, `live` or `release` waits for his word in the running task, from the main session too | He decides what is published, and in his largest project a push to `main` is a production deploy. On 18 November one went out after his "dev only until I say" | 2026-10, live branches 2026-12-22 | `CLAUDE.md`, `hooks/lib/push_target.py` | `hooks/commit-gate.py` | keep |
| 10 | Production changes only on his word for the running task: release, change, rows, stop and delete each need their own, and moving a system is one order for all but the deletion. Only what he typed is his word. While he is there he is asked with one click instead of being refused, never for a deletion. One start or restart of something that is named dev or staging needs none | Live customers; and a refusal in the middle of work that he had ordered minutes before stops his day | 2026-11-03, levels and click 2026-12-22 | private machines file, `hooks/lib/owner_word.py`, `hooks/lib/dev_target.py` | `hooks/production-gate.py`, `hooks/dangerous-bash-gate.py` | keep |
| 11 | Data destroyed on another machine never passes on a retry | No undo | 2026-12-22 | this file | `hooks/dangerous-bash-gate.py` | keep |
| 12 | Backend and frontend structure rules stay as he wrote them | His codebases depend on them | 2026-08 | `rules/backend.md`, `rules/frontend.md`, the structure skills | `tests/test_protected_text.py` | only he changes them |
| 13 | Source files under 250 lines | Reviewable files | 2026-08-23 | `CLAUDE.md`, structure skills | text | keep |
| 14 | Files are opened with Read and changed with Edit or Write | He reviews the diffs, and his structure rules, the folder notes and the checks come only with these tools. Claude Code advises the shell in his permission mode, and the sentence in `CLAUDE.md` alone did not hold against it: 0 of 11 changes | 2026-07-19, held by code 2026-12-22 | `CLAUDE.md` | `hooks/shell-write-gate.py`, `mods/mercy/hooks/lib/filetools.ts` | next version of Claude Code: does it still advise that |
| 15 | Tools and agents work by themselves; he runs nothing | He only prompts | 2026-10-05 | `CLAUDE.md` | `installer/daily.py` | keep |
| 16 | Folder notes stay true and short | Long files slowed every task | 2026-07-21 | `CLAUDE.md` | `hooks/lib/dox.py` | next model |
| 17 | "Remember" saves to memory | Decisions survive sessions | 2026-10 | `CLAUDE.md` | text | keep |
| 18 | Real generated assets, no placeholders | Finished look | 2026-07-19 | `CLAUDE.md`, `rules/frontend.md` | `hooks/after-write.py` says it once when a page points to a stock image | keep |
| 19 | New apps and sites are PWAs | He installs them on phones | 2026-10-25 | `CLAUDE.md`, `rules/frontend.md` | text | keep |
| 20 | scroll-craft before scroll-driven pages | Best results so far | 2026-08-26 | `CLAUDE.md`, `rules/frontend.md` | text | next model |
| 21 | Design agents are free in direction, strict in the checks | Rules made every page look alike | 2026-12-22 | `agents/frontend-uiux-designer.md`, `rules/frontend.md` | `hooks/ui-quality-autorun.py` (faults only) | next model |
| 22 | Short plain chat style, and no stock phrases of a machine in anything he or others read | He reads many replies, and texts that sound generated go back | 2026-09-28 | `output-styles/caveman.md`, `CLAUDE.md`, `skills/no-ai-slop/SKILL.md` | output style | ask at next model |
| 23 | The package runs on Ubuntu, Windows and macOS | His and his team's machines | 2026-10-05, macOS 2026-12-22 | `rules/claude-infra.md` | `scripts/grep_gates.py`, `.github/workflows/ci.yml` | keep |
| 24 | The installer does everything alone, without weakening anybody's permissions | Others install it too | 2026-12-22 | `README.md` | `installer/doctor.py` | keep |
| 25 | `permissions.deny` starts empty; rules he adds stay | Two programs once wrote his tools in there. They left the package, and with them the hook that emptied the list: it took his own rules away too | 2026-10-31, hook gone 2026-12-22 | `settings.template.json` | `hooks/settings-protection-gate.py` asks before Claude changes it; `installer/manifest.json` retires both programs | keep |
| 26 | Hooks fail open, except the two gates for things without an undo (destructive commands, production) | A broken hook must not stop work | 2026-10 | `hooks/CLAUDE.md` | `hooks/dispatch.py` | keep |
| 27 | Code search works up to a million files and says what it covers | A silent gap misleads | 2026-12-22 | `rules/claude-infra.md` | `hooks/lib/coverage.py` | keep |
| 28 | Work continues after a usage limit or a crash | Nobody has to sit there and wait | 2026-10-05 | this file | `scripts/restore_sessions.py`, `mods/mercy/hooks/lib/resume.ts` | next release |
| 29 | Private data never enters the repository | It is public | 2026-10 | private machines file | `.gitignore`, `scripts/grep_gates.py` | keep |
| 30 | One heavy job at a time, nothing left running | Orphaned test workers filled the memory and froze his PC | 2026-12-22 | `CLAUDE.md` | `hooks/run_contained.py`, `hooks/tools/memwatch.py` | keep |
| 31 | Motion for React; anime.js for SVG, standalone timelines and pages without React; GSAP only where a project has it or he names it | Each of the two does one job well, a third library is weight | 2026-07-23 | `skills/motion-dev/SKILL.md`, `rules/frontend.md` | text | only he changes it |
| 32 | KokonutUI only when he names it | Its look works against the project's own design | 2026-07-23 | `skills/design-sources/SKILL.md` | text | keep |
| 33 | The small, important tool servers load at the start | Tools fire by themselves; on demand, two of them had no call in 14 days | 2026-10-31 | `installer/manifest.json` | `tests/test_mcps_plugins.py` | next model |
| 34 | A large or unclear feature gets a specification that fresh readers test before the build, and a comparison with the code after it (Elephant-Goldfish) | He wants the whole chain in his workflows; a gap in a plan is cheap before the build | 2026-12-22 | `CLAUDE.md`, `skills/egm/SKILL.md` | `workflows/spec.js`, `workflows/build.js` | next model |
| 35 | Screens of an app: compact, little text, filters in one row, a table on the desktop and cards on the phone, wide dialogs instead of side drawers, like the approved pages | 334 prompts in nine projects ask for one of these, and 82 of the 205 screens he rejected | 2026-12-22 | `skills/app-screens/SKILL.md` | text | next model |
| 36 | Files that leave an app (Excel, CSV, PDF): nothing frozen, long text never stretches a row, links read "Click here", rupees the Indian way, A4, all exports of an app alike | Corrected in five projects; 10 of 11 later files had frozen panes again | 2026-12-10 | `skills/report-files/SKILL.md` | `skills/report-files/scripts/check_file.py` | keep |
| 37 | A whole app is checked for security holes when he asks for it in plain words, in a run of its own; Anthropic's plugin for it is installed and switched off | He wants it before big releases, and one scan costs a part of his week | 2026-12-22 | `skills/app-security-scan/SKILL.md`, `installer/manifest.json` | `tests/test_app_security_scan.py` | next model |
| 38 | No step tool, and no text of ours asks for reasoning or thoughts to be written out; the server `sequential-thinking` leaves every machine that has it from us, one the user added himself stays | "Do it", "Make it fully proper where i dont face this error": the API's `reasoning_extraction` safeguard ended the answers of five agents. Replaces his order of 2026-12-22, "Sequential thinking always on for all project" | 2026-12-23 | `hooks/CLAUDE.md`, `installer/manifest.json` (retired) | `installer/mcps.py`, `tests/test_mcps_plugins.py`, `hooks/tests/test_prompt_hook.py`, `hooks/tests/test_words_to_agents.py` | next model |
| 39 | Every agent thinks at `xhigh` on his plan; only his own words change it, a level on a call or in a workflow only raises it | "Basically all efforts always xhigh" | 2026-12-22 | `docs/MODEL-ROUTING.md` | `hooks/model-policy.json` (least_effort), `hooks/opus-guard.py` | keep |
| 40 | The local Excalidraw whiteboard is part of the package, for everybody who installs it, and starts by itself with the computer | His order; it ran on his PC as a hand-made install | 2026-12-24 | `installer/CLAUDE.md` | `installer/excalidraw_setup.py`, `tests/test_excalidraw_setup.py` | keep |

## Directives of version 5 that are gone, and why

| Row there | It said | Why it is gone |
|---|---|---|
| 3 | A `name` only for members of an agent team | Agent teams are off: a named agent of a team lost its preloaded skills |
| 7 | Find with jcodemunch, then read, then edit | The index held two thirds of the largest repository. Now a session hears how much it holds, and only a symbol searched as text is stopped once (`hooks/search-gate.py`) |
| 10 | Tool servers are mandatory, one of them before every decision | "Mandatory" was the word of an earlier session; he had asked that tools start by themselves. Thinking first came back on his own word (row 38 above) |
| 13 | Search the memory server at the start of project work | Claude Code loads its own memory at the start; the server left the default setup |
| 23 | No `lean-ctx` in the settings | The program that wrote itself in there is gone (row 25 above) |
| 26 | Agents read a file before they edit it | Claude Code refuses an edit without it, and row 14 above holds it for the shell |
| 27 | ollama only on the computer he names, never a local copy instead | It is a setting now (`OLLAMA_HOST`), and `installer/ollama_setup.py` keeps to it |
| 31 | A question of a gate becomes advice when he is away | It let through what it should have stopped, or a night's work stood still. A gate refuses with a reason now, and his words open it (`rules/claude-infra.md`) |
| | `ultracode` only when he types it | Nothing has to hold it: it is off in Claude Code, and the saved workflows start by themselves |

The whole old file, with the exact sentences it guarded, is in
[`archive/2026-12/docs/DIRECTIVES-v5.md`](archive/2026-12/docs/DIRECTIVES-v5.md).
