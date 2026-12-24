<div align="center">

<a href="https://storage.googleapis.com/docketrunvalidationbucket/launch-videos/agentic-mercy-10x-launch-v2.mp4"><img src="assets/film.webp" alt="Preview of the launch film. Tap to watch, 3:34." width="100%"></a>

**[Watch the launch film (3:34, made for version 4)](https://storage.googleapis.com/docketrunvalidationbucket/launch-videos/agentic-mercy-10x-launch-v2.mp4)**

### A complete setup for Claude Code: agents, skills, checks and tools, installed with one command

![Version](https://img.shields.io/badge/version-6.1.0-2E7D32?style=flat-square)
![Claude Code](https://img.shields.io/badge/Claude_Code-2.1.348%2B-D97757?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-E95420?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-000000?style=flat-square)

**[What you can say](docs/SAY.md) · [Install](#install) · [What you get](#what-you-get) · [Updates](#updates) · [Uninstall](#uninstall) · [Changelog](docs/CHANGELOG.md)**

</div>

This repository is a whole `~/.claude`. You keep writing prompts; nothing here needs a command to work. The words that do something special
are on one page: **[What you can say](docs/SAY.md)**.

## Install

Linux and macOS:

```bash
git clone https://github.com/AjayIrkal23/agentic-mercy-10x ~/agentic-mercy
~/agentic-mercy/install.sh              # shows its progress in the browser
~/agentic-mercy/install.sh --headless   # in the terminal: servers, ssh, containers
```

Windows 10 and 11: clone or download it, then double-click `install.cmd` (or `install.cmd -Headless`).

It needs no administrator rights and asks nothing. Missing programs (Python, Node, Git on Windows, Claude Code, uv and others) come as exact
versions whose hash is checked, into a folder of their own; good copies you already have are used. What each program is for:
[PREREQUISITES.md](PREREQUISITES.md). At the end it lists the few steps only you can do, such as signing in.

**What happens to your own setup.** A `~/.claude` you already have keeps its settings, plugins, servers and hooks. Files the package replaces
are kept in `~/.claude/backups/`, your first `settings.json` also as `settings.json.pre-install`. A folder in it that is a link, for example into
your dotfiles, becomes a folder with a link to each thing you have there. Your permission mode stays as it was; a new
machine starts in Claude Code's `auto` mode. Outside that folder your shell's start files get one marked block for the PATH (on Windows the PATH of
your account gets the folders of the programs), `~/.claude.json` the servers, and jcodemunch its settings in `~/.code-index`. An ollama that the
installer brought starts with your login. On Linux two user services guard the memory, also while you are logged out. The whiteboard starts with
the computer (a user service on Linux, a LaunchAgent on macOS, a Run entry on Windows), with a command `excalidraw-canvas` and on Linux a menu entry
"Whiteboard".

**Read [`CLAUDE.md`](CLAUDE.md) first.** It holds the working rules of one developer, and they become the rules of every session on your machine: Claude
starts no dev server, commits only when told, keeps source files under 250 lines, makes every new app an installable PWA and takes images from paid
generators, to name a few. A `CLAUDE.md` of your own moves to `backups/`. Write your rules into a file such as `~/.claude/rules/mine.md`. Claude Code
reads it in every session too, updates leave it alone, and it can say which rules of the package do not hold for you.

**Your own settings** go into `~/.claude/settings.user.json`. It wins over the package, and `null` removes a key. Example:
[`settings.user.example.json`](settings.user.example.json).

**Another computer's ollama:** `OLLAMA_HOST=http://<host>:11434 ~/agentic-mercy/install.sh`. Search by meaning and code summaries then use it, and
source text goes there unencrypted: use a host you trust. The two models (2 GB) are loaded there when they are missing.

## What you get

**Agents.** What fits into one go Claude builds itself, and it calls an agent for a second look, for wide reading and for work beside the main task. "Use
helpers" hands over more. `/invoke-review`, `/invoke-debug` and the like anywhere in a message name the agent, or several at once:
`/invoke audit plan -- <task>`.

| Agent | For |
|---|---|
| backend-implementor-specialist | server code, migrations, data repair |
| frontend-implementor-specialist | client code: behaviour and data |
| implementation-engineer | tooling, refactoring, tests, joining both sides |
| frontend-uiux-designer | how something looks; critique of a design |
| debug-detective | bugs nobody can explain, and slow apps |
| planning-director | specification and plan |
| researcher | answers from outside sources |
| audit-specialist | the state of a module or repository |
| santa-reviewer | one review of a finished change |
| security-sentinel | access, input, private data |
| qa-verifier | proof that finished work works |
| release-engineer | deploys and servers |
| media-producer | video, images, voice |

Which model an agent runs on follows your plan and the kind of work: [docs/MODEL-ROUTING.md](docs/MODEL-ROUTING.md). How hard Claude thinks is up
to you: `/effort` goes up to `max`, "max effort" in a message counts for the agents that start after it, too, and a level you saved moves on when a
newer version of that model takes over.

**Workflows** for work that is too large for one agent; Claude starts them by itself. `spec` writes a specification and lets readers who do not know
the project test it until they find nothing serious. `build` works through a plan with several independent parts, `audit` reads a whole repository,
`migrate` plans a port, `review` reads a very large change. What a run takes in minutes and money: [docs/WORKFLOWS.md](docs/WORKFLOWS.md)

**Checks while Claude works.** Small programs that Claude Code starts at fixed moments (hooks). They stop commands that cannot be undone and
changes to production you did not ask for, bring Claude back to the editing tools when it writes source files through the shell, where your rules
would not reach it, and run the project's own checks before work is reported as done. When one of them breaks, work goes on; only the guards for
destructive commands and for production block then. Type errors in TypeScript, Python and Go come right after an edit, from language servers.
[hooks/README.md](hooks/README.md)

The project's own checks are its linter, type check and tests, so programs of a repository you opened run at the end of a turn, as `npm test`
would run them: only inside the folder the session was started in, only when folder and program belong to you, and without the keys and tokens of
your environment.

**A prompt hook that is mostly silent.** `hooks/prompt_hook.py` runs before Claude reads your prompt. It remembers what your words set (which
model, whether the work is critical, which task a short follow-up belongs to). It is silent on about 95 of 100 prompts, and when it speaks,
it states a fact that Claude cannot see.

**Servers.** jcodemunch finds symbols, callers and the impact of a change; jdocmunch searches documentation; graphify shows how modules
connect; context7 has current library documentation; semgrep looks for security faults. These five are there from the first message on.
lightpanda and playwright drive a browser, OpenArt makes images and video, excalidraw draws on the whiteboard; they load when a task needs them. What only one project needs is added there: `python3 ~/.claude/scripts/add-db-mcp.py` for its database
(read-only), with `--reticle` for a look into a running web app, with `--drawio` for diagrams.

**Skills** for back ends, front ends, reviews, video, releases and more. They load when a task needs them.

**A whiteboard** that you and Claude draw on together: an Excalidraw board on your own computer at `http://127.0.0.1:3939`
([mcp_excalidraw](https://github.com/yctimlin/mcp_excalidraw), MIT). Say "draw this" or "look at the board". The drawings are yours and stay in
`~/.local/share/excalidraw-canvas` (Windows `%LOCALAPPDATA%\excalidraw-canvas`). The board has no login. Every program you run can reach it; other
websites cannot, and on Linux no other account of the computer can. macOS and Windows do not say whose a connection is, so there everybody with an
account on the same computer can read and change your board, and Claude reads what they write on it: switch it off on a computer you share. `excalidraw-canvas stop` ends it until the next
command or start. To switch it off for good, set `"AGENTIC_MERCY_WHITEBOARD": "off"` in `settings.user.json`, `env`; the next run of the installer takes away what it set up. Disabling
the service or removing the server `excalidraw` also lasts. A board of your own under the same name stays, and the package sets none up beside it.

**The mod `mercy`** draws inside Claude Code: a pane with git, CI, usage and tasks, sounds when Claude waits, and the commands that worked in
this repository before. [mods/CLAUDE.md](mods/CLAUDE.md)

**A guard for memory** (Linux): every session runs in its own scope with a limit, so that a build that eats all memory does not take the
computer or the other sessions with it. [docs/OOM-GUARD.md](docs/OOM-GUARD.md)

## Health

```bash
python3 ~/.claude/check.py
```

One line per part: ok, to know, or broken. Running the installer again repairs what is broken; once a day a session does that by itself, in the
background, at low priority and not while memory is short. What it cannot repair in two days stands in the first lines of your next session. If a hook
ever gets in your way: `claude --safe-mode`. In PowerShell on Windows, here and below: `py $HOME\.claude\check.py`.

## Updates

Once a day the installation looks for a new release. It accepts only one that is signed with a key it already knows, tries it in an empty
folder first, and goes back by itself when a check fails that passed before. Files you edited in `~/.claude` stop an update; they are never
overwritten.

| `AGENTIC_MERCY_UPDATE` in `settings.user.json`, `env` | |
|---|---|
| `notify` (default) | tells you once, at the start of a session. "Install the update" does it, or `python3 ~/.claude/installer/self_update.py --apply` |
| `auto` | installs it a day after its release |
| `off` | does not look |

`self_update.py --back` returns to the version before; to one from before the whiteboard, it takes the board away first and your drawings stay. By hand: pull the clone and run the installer again.

## Uninstall

```bash
python3 ~/.claude/installer/uninstall.py            # shows what would go and what stays
python3 ~/.claude/installer/uninstall.py --apply
```

It removes what the installer brought and puts back what it replaced; the whiteboard's service, command and menu entry go too. Your conversations,
memory, `settings.user.json`, your drawings and Claude Code itself stay. So do three things that can be large: the browser in `~/.cache/ms-playwright`, the code index in `~/.code-index`, and the models in `~/.ollama`.

## What leaves your computer

Claude Code itself, as always. The browser servers open the pages Claude visits; context7, OpenArt and Higgsfield are hosted services that get
what is asked of them. The whiteboard stays on your computer, and opening it loads nothing from the internet, its fonts included; only its `share`
command and tool `export_to_excalidraw_url` upload a drawing to excalidraw.com (encrypted), and Claude uses them only on your word. The weekly look for known holes in your dependencies runs on your machine. The package sends no statistics and switches
off those of the programs it brings, except one: when semgrep fetches rules for a scan, it tells its maker which ones ran, on how many files and
for how long, without code or file names.

## For people who change this package

[installer/CLAUDE.md](installer/CLAUDE.md), [hooks/CLAUDE.md](hooks/CLAUDE.md), [docs/INDEX.md](docs/INDEX.md), [docs/RELEASING.md](docs/RELEASING.md).
Tests: `python3 -m pytest hooks/tests tests -q` and `python3 scripts/validate_mods.py`.

## Credits and licence

MIT for the work of this repository, see [LICENSE](LICENSE). Skills copied or adapted from other projects keep their own licences:
[skills/THIRD-PARTY.md](skills/THIRD-PARTY.md) and `hooks/skills-sources.json`. Programs, servers and plugins are listed in `installer/manifest.json`;
jcodemunch and jdocmunch are free for private use and need a licence of their author at work.
