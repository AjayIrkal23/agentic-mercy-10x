# What the installer needs and brings

| System | You need first |
|---|---|
| Ubuntu 22.04 or newer, Debian 12 | `git` and `curl` |
| macOS on Apple silicon; Intel Macs as far as programs still exist for them | `git` (macOS offers to install it when you clone) |
| Windows 10 and 11 | nothing |

No administrator rights. Programs go into one folder of yours, one version beside the other: `~/.local/share/agentic-mercy`, on Windows
`%LOCALAPPDATA%\Programs\agentic-mercy`. `~/.local/bin` holds links to them. The first run downloads about 1.3 GB, about 3.7 GB more when
ollama comes along (2.2 GB on a Mac), and takes 3 GB of the disk without ollama. One exception on Ubuntu and Debian: where `sudo` asks for no
password, or as root, it installs `tmux` and the desktop's sound and notification programs with `apt-get`, and shows each such command.

## Programs

A copy you already have stays when it is new enough. Your `node` stays in any case; one older than 22.22.2 gets ours beside it, for these programs
and the skills only. Ours are exact versions with a hash per system, in
[`installer/tools.lock.json`](installer/tools.lock.json), [`installer/python/`](installer/python) and [`installer/node/`](installer/node). Only the
Chromium and the two models are fetched by playwright and ollama themselves, without a hash of ours.

The skills start such programs with `~/.claude/bin/mercy-run <command>`: our Node, and our FFmpeg where yours is older than 6.1 (Linux and Windows;
on a Mac `brew upgrade ffmpeg`), come first on the PATH of that one command, and your own `node` and `ffmpeg` stay as they are.

| Program | Without it |
|---|---|
| Python 3.10, uv, Node, Claude Code; Git with its bash on Windows | nothing works |
| jcodemunch, jdocmunch, graphify | no symbol search, search in documents, map of modules |
| semgrep, ruff, pyright, TypeScript; gopls and golangci-lint where Go is installed | no check of that kind |
| ripgrep, ast-grep | slower and coarser text search |
| gh | no pull requests, releases, CI results |
| lightpanda (not on Windows), a Chromium for playwright | no browser |
| osv-scanner | no weekly look for known holes in dependencies |
| ffmpeg, the Higgsfield command | no video editing, no generated media |
| ollama with two small models | search finds words only, not meaning |
| mcp-excalidraw-server | no whiteboard |
| tmux (needs `sudo`, the installer prints the line) | sessions are not reopened after a crash |

Homebrew is used for `tmux` and `ffmpeg` on a Mac when it is there, and never installed.

The skill ghost-editor also needs a Whisper command, which the installer does not bring: `uv tool install openai-whisper` (several GB).

The whiteboard needs port 3939 on 127.0.0.1. It starts with the computer through a systemd user service on Linux, a LaunchAgent on macOS and a Run
entry on Windows; on Linux without a systemd user manager (a container) the first `excalidraw-canvas` command starts it instead. When another program
or another user of the computer holds the port, there is no board, and `check.py` says so. Two people on one computer cannot both have one.

## Steps only you can do

- Run `claude` once and sign in.
- `/mcp` in Claude Code, for OpenArt. Higgsfield is a connector you switch on at claude.ai.
- `gh auth login`, if you use GitHub.
- Open a new terminal, so that it finds the programs.

Files here that can hold a key (`.env`, `settings.user.json`, `CLAUDE.machines.local.md` and others) are made readable for you alone on Linux and
macOS; on Windows the health check says when others can read one.

## Variables for the first run

| Variable | Meaning |
|---|---|
| `OLLAMA_HOST=http://<host>:11434` | use another computer's ollama and install none here |
| `AGENTIC_MERCY_PERMISSION_MODE=<mode>` | the permission mode of a new machine |
| `CONTEXT7_API_KEY=<key>` | higher limits for library documentation |
| `AGENTIC_MERCY_TOOLS_DIR=<folder>` | the programs go into `agentic-mercy-tools` inside that folder |
| `CLAUDE_CONFIG_DIR=<folder>` | another place than `~/.claude` |
| `AGENTIC_MERCY_SKIP_BASE_TOOLS=1` | no downloads: only files, settings and checks |
| `AGENTIC_MERCY_WHITEBOARD=off` | no whiteboard; in `settings.user.json`, `env`, it lasts |

`./install.sh --ci` shows a plan: it renders the settings and checks everything, and only lists what would reach the network or the rest of the
machine.
