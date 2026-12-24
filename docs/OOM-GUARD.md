# OOM guard

Keeps Claude Code sessions alive when the machine runs out of memory, and acts on memory pressure before the kernel does.

## Why

The kernel OOM killer takes one process. systemd's default `DefaultOOMPolicy=stop` then stops the whole unit that process lived in. A terminal tab is one unit (`ptyxis-spawn-<uuid>.scope`, `gnome-terminal-*.scope`), so one runaway `vitest` or browser tab took every Claude session, MCP server and tmux server in that tab with it. Recorded losses: 2026-10-18, 10-20, 10-24, 10-26, 10-27.

tmux 3.6 puts each pane in its own `tmux-spawn-*.scope`, so wrapping the tmux server does nothing for the panes. The protective scope has to be created inside the pane, by the command that starts `claude`.

## Layers

| Layer | What | Where |
|---|---|---|
| L0 | `DefaultOOMPolicy=continue` for every new user scope | `~/.config/systemd/user.conf.d/10-oom.conf` (template `hooks/tools/oomguard/10-oom.conf`) |
| L1 | every interactive `claude` in its own `claude-<pid>.scope` with `OOMPolicy=continue`, `ManagedOOMPreference=avoid`, `MemoryHigh` = a third of MemTotal (rule below; `bin/claude-tmux` gives the tmux server the same); RAM-derived agent caps | `bin/claude`, `bin/claude-tmux`, the PATH block that `installer/shellpath.py` writes; the launcher also passes the tier's main model (`docs/MODEL-ROUTING.md`) |
| L2 | machine-wide tool memory cap (ONE cgroup, `app.slice/claude-code-bash`, shared by every session's Bash/tool commands) and default agent caps | `installer/render.py` `machine_limits` writes them into `settings.json` for this machine |
| L3 | the sentinel: tiers, kill ladder, journal readers, announcements | `hooks/tools/memwatch.py` as `claude-memwatch.service`; its parts are `hooks/lib/memwatch_*.py` |
| L4 | session ledger and restore after a crash | `hooks/session-ledger.py`, `scripts/restore_sessions.py`, `scripts/restore_launch.py`, `claude-restore.service` |
| L5 | statusline segment, once-per-session notice, pane and relay of the mod | `scripts/statusline.py`, `hooks/lib/session_notices.py`, `mods/mercy` |
| L6 | doctor rows and self-heal | `installer/doctor_oomguard.py`, `installer/oomguard_setup.py` |

### L1: the launcher

`bin/claude` finds the real binary (`CLAUDE_REAL_BIN`, else the next `claude` on PATH that is not a copy of the launcher) and runs it through `systemd-run --user --scope`. It passes straight through, with no scope and no caps, when:

- `$1` is a subcommand (`plugin`, `mcp`, `update`, … the list that also skips the tier model): a
  management command is not a session, and `--settings` in front of one made `claude plugin test` refuse;
- the call is `-p` / `--print` (it also exports `CLAUDE_WORKBENCH_UNATTENDED=1`) or `--bare` (hook helpers);
- `CLAUDECODE` is set or `CLAUDE_WORKBENCH_SCOPE=1` (nested launch: no scope inside a scope);
- there is no `$XDG_RUNTIME_DIR/bus` or no `systemd-run`.

`remote-control` / `rc` (hidden from `claude --help`) hosts sessions, so it keeps the scope and the env
caps, but gets no `--settings` and no tier `--model`: 2.1.314 refuses either flag before the verb.

Launch caps from `MemAvailable` (GiB, rounded down), exported only when the shell did not set them:

- `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` = ⌊GiB×2/3⌋, at least 2
- `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` = GiB, at least 3; both at most what `settings.json` says for this machine
- `workflowSizeGuideline` (passed with `--settings state/launch-settings-<pid>.json` unless the caller gave `--settings`): `small` under 4 GiB, `medium` under 8, else `large`.

Settings `env` beats the process environment, so the two caps also go into the launch-settings file's `env` block (it outranks the user settings file). Launches that skip `bin/claude` (`-p`, `--bare`, nested, no user bus, the desktop app, Windows) use the numbers in `settings.json`. When you pass your own `--settings`, a user settings `env` value wins. The numbers land in `state/launch-caps/<pid>.json`. The scope's `MemoryHigh` is `CLAUDE_SCOPE_MEMORY_HIGH`, else `oomguard.local.json` `memory_high`, else a third of MemTotal, at least 4 GiB, never more than half. `bin/claude-tmux` puts the tmux server in its own continue-scope with the same `MemoryHigh`; the panes are covered by `bin/claude`.

### L3: the sentinel

`claude-memwatch.service` (`MemoryMax=200M`, `MemorySwapMax=0`, `Restart=always`) samples `/proc/meminfo`, `/proc/pressure/memory` and the process table every 5 s, sooner when a PSI trigger fires.

Its loop only looks, decides and sends signals. Everything that waits for the disk, the desktop or systemd is done by a second thread (`hooks/lib/memwatch_clerk.py`): on a busy disk one write of the state file took up to nine seconds, 62 times in one afternoon, and the next look waited for it.

The unit runs in `session.slice`, with the desktop's shell and sound. systemd gives that slice a processor share of its own, beside `app.slice`, so the guard is on time while every core is busy with builds and tests. A `CPUWeight` inside `app.slice` would help the guard too, but it would switch the shares on for every unit there, and all tool commands of all sessions live in one single group, `claude-code-bash`: a build would get no more than one idle window. Its highest use in three days was 98 MB, half of its limit.

| Tier | Enters when | Leaves when, 60 s after the last change at the earliest |
|---|---|---|
| warn | MemAvailable < 15 % of MemTotal, and PSI some avg10 > 10 or swap free < 5 % | the same rule with a margin no longer holds: MemAvailable ≥ the line + 1024 MB, or PSI < 5 and enough swap |
| crit | MemAvailable < 8 % of MemTotal, or < 15 % with PSI > 25 | the same with a margin: + 1024 MB, PSI < 12.5 |

Free memory decides. Pressure alone is no level: one group of processes at its own limit (all tool commands share one) makes pressure for the whole machine while 12 GB are free, and
a full swap alone is a normal afternoon. The rule was replayed with 13 December, when memory and swap ran out 20 times with hardly any pressure, and with the crash of 22 December
(`hooks/tests/fixtures/memory-curves.json`). Rising is immediate; falling waits. Thresholds live in `hooks/memwatch.config.json` (percent; the MB lines per machine are in "Small or headless machine").

Two journal readers report kills the sentinel did not make:

- kernel: `Out of memory: Killed process <pid> (<name>) total-vm:…kB, anon-rss:…kB, …` (and `Memory cgroup out of memory: …` for a capped scope). The name may hold spaces and parentheses: `node (vitest 4)`.
- systemd-oomd: `Killed /user.slice/user-1000.slice/user@1000.service/app.slice/<unit> due to memory pressure for … being 91.07% > 50.00% for > 20s with reclaim activity`.
- the user manager (`journalctl --user`): `<unit>: The kernel OOM killer killed some processes in this unit.` and `Stopped <unit>.` A `Stopped` line within 60 s of a kill for that scope records the scope's death; each kill is matched once, and a unit-less kernel kill only matches the scope its pid was last seen in.

Units named `claude-test-*` are test scopes and `claude-check-*` are the project checks of the finish check at their own limit; neither becomes a kill row. Neither does a line of the user manager about a slice (`app.slice`, `-.slice`): it repeats the kill of a unit below it, sometimes an hour later. The scope of a kill by the kernel comes from its line `oom-kill:… task_memcg=…`, one line before.

Each tier change and each kill is announced once: `notify-send` (warn `normal`, crit and kills `critical`), one per machine; the mod toasts in its pane as well. `notify.quiet_hours` (`"23:00-07:00"`) silences warn only.

### The kill ladder

| Stage | Trigger | Action | Never |
|---|---|---|---|
| 0 | ok / warn | nothing | |
| 1 | crit | SIGTERM to the processes of our own `claude-index-*` scopes, then `systemctl --user --no-block stop` for what is left (`shed_mode: known-heavy` also kills headless chrome and vitest under claude) | any scope we did not start |
| 2 | crit for 20 s, or MemAvailable < 4 % of MemTotal (emergency) | SIGTERM (SIGKILL after 3 s) to the biggest browser tab (`Isolated Web Co`, `Web Content`, `chrome --type=renderer`, …) or stray test or build process (`tsserver`, `cargo`, `node (vitest 1)`, …) outside every claude tree and owned by your uid; the largest first, memory plus swap, at least 100 MB; one victim per 10 s | browser parents and the helpers that all their tabs share, editors and other Electron apps, anything under a `claude` process, dev servers and what they started, databases, a process with a `claude` below it, other users' processes, the protected list (`tmux`, `gnome-shell`, `sshd`, `systemd`, `pipewire`, `ollama`, …) |
| 3 | stage 2 active for 40 s, or an emergency with no stage-2 victim | SIGTERM (SIGKILL after 3 s) the session that has been idle for longest, stop its scope 5 s later only when it is a `claude-*` scope. It comes back when memory has been fine for a minute | the session that worked last, the one in the tmux pane you look at, a `-p` run, a session that would not come back, a terminal or editor scope |

Idle means that for ten minutes neither the session nor one of its agents wrote anything, nobody typed into its terminal, and none of its commands runs, also not in the background.

A build process is recognised by its program and its script, not by a word in its other arguments. A Claude session is recognised by command line, not only by the process name `claude`: the native installer's binary shows its version (`2.1.312`) as the name and the npm cli runs as `node`, so `kill_policy.claude_cmd_re` in `hooks/memwatch.config.json` (`/claude/versions/<n>`, `claude bg-pty-host`, `@anthropic-ai/claude-code/`, …) decides for those. A `--dry-run` pass writes `dry_run: true` rows and a `DRY-RUN would kill` journal line, never a desktop toast.

A test or build worker often replaces its command line by a title such as `node (vitest 1)`. The guard knows these titles and checks the working folder: it has to belong to a JavaScript project, or be gone. A worker whose parent died is a victim even in a `claude-*` scope; what was detached there on purpose (`timeout ...`, an index builder) stays. The kill row holds the folder.

Stages 2 and 3 act on the current sample: when MemAvailable climbs back above the crit enter line, the tier can stay crit (hysteresis) but nothing more is killed, and the stage-3 clock restarts. A refused SIGTERM (EPERM) is logged with `"ok": false`, is not announced, and frees the kill slot. A browser parent kill closes every window, while a killed renderer reloads its tab. Children of claude belong to the machine-wide tool cap (L2). Before stage 3 stops a session it writes `<sid>.stopped` beside the session's entry, because the session's own SessionEnd hook would
remove the entry and nobody would bring it back. When no restore can run (switched off, or no tmux), the notice says so and names the command.

### L5: what you see

- An open session is told only about a change to or from `crit`; the pane and the status line show the rest.
- Statusline: `mem 11G sw99% wf4` (green, yellow at warn, red at crit; hidden when the state is older than 30 s), a plan tier suffix (`ultra`, `max`, `pro`, `api`) and `↓` while the usage guard is active.
- SessionStart: `OOM guard since last session: 2 kills (node 3.9 GB, kernel; Isolated Web Co 2.4 GB, memwatch stage 2), 1 session restored`, said once per event, for Claude. A session that did not come back is named first, with the reason. You read one sentence about the sessions: `2 sessions came back: tmux attach -t claude`, or which one did not and how to open it. A `claude -p` run leaves both for the next session.

## Files

```text
state/mem-pressure.json  {"schema":1,"ts":<epoch>,"level":"ok|warn|crit","mem_available_mb":11210,"swap_free_pct":1.2,
                          "psi_some_avg10":3.4,"top":[{"name":"tsserver","rss_mb":3800,"unit":"ptyxis-spawn-....scope"}],
                          "stuck":[{"sid":"...","since":<epoch>}],"shed":[],
                          "kill_policy":{"stage":0,"crit_since":null,"stage2_since":null,"last_kill_ts":null},
                          "restore_pending":false,"unsupported":false}
state/oomguard.events    one JSON per line:
   {"ts","kind":"tier","from":"ok","to":"warn","mem_available_mb","psi_some_avg10","swap_free_pct"}
   {"ts","kind":"kill","victim":"node","pid":123,"rss_mb":3900,"unit":"x.scope","source":"kernel|oomd|user-manager|memwatch","stage":2,"cmd":"...","dry_run":false}
   {"ts","kind":"shed","unit":"claude-index-graphify-ab12cd34.scope","dry_run":false,"ok":true}
   {"ts","kind":"restore","sid":"...","name":"<folder>","ok":true,"why":""}
state/oomguard.cursor    {"reported_until": <ts>}
state/live-sessions/<sid>.json  {"sid","pid","cwd","transcript","tmux","scope","kind":"terminal|bridge|print","started","seen","ended":null,"restores":[<ts>, ...],
                                 "twin":{the same fields, of another process that has the session open; only while there is one}}
state/live-sessions/<sid>.stopped   "idle" (stage 3) or "killed": the memory cost this session, and it has to come back
state/<sid>.stop-failure.json   {"sid","reason","ts","resume_at","cwd","transcript"}  a session stopped by a usage limit
state/session-bridge/<sid>.json {"context_pct","cost_usd","five_hour_pct","five_hour_resets_at","ts"}
state/launch-caps/<pid>.json {"mem_available_mb","workflow_agents","subagents","size_guideline","ts"}
~/.claude/oomguard.local.json  {"restore_enabled":true,"shed_mode":"own-builders","memory_high":"8G",
                               "kill_policy":{"enabled":true},"protected_extra":[],"victims_extra":[],
                               "linger":true,"tiers":{"warn":{"mem_available_mb":5000}}}   (every key optional)
```

A missing or stale (> 30 s) state file reads as `ok` everywhere.

## Runbook

```sh
systemctl --user status claude-memwatch
journalctl --user -u claude-memwatch -n 50
cat ~/.claude/state/mem-pressure.json
tail ~/.claude/state/oomguard.events
# dry-run the ladder against a fixture (nothing is signalled; fixture pids are never signalled anyway)
python3 hooks/tools/memwatch.py --once --dry-run --proc-root hooks/tests/fixtures/proc-kill \
  --state /tmp/mw.json --events /tmp/mw.jsonl
# (re)install: drop-in, units, PATH block, attach running sessions
python3 installer/oomguard_setup.py --apply
# is this shell's scope protected?
systemctl --user show "$(basename "$(cut -d: -f3 /proc/self/cgroup)")" -p OOMPolicy
```

Move one running session into a continue-scope by hand (what `attach_live` does): list the session's pids (the `claude` pid and its descendants), then

```sh
busctl --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager \
  StartTransientUnit 'ssa(sv)a(sa(sv))' claude-safe-<pid>.scope fail 3 \
  PIDs au <n> <pid> <child pids…> OOMPolicy s continue ManagedOOMPreference s avoid 0
```

### What comes back

`scripts/restore_sessions.py` opens sessions again in the tmux session `claude`, one window each, one after the other:

- after a start of the machine (150 s later, so that whatever else resumes sessions goes first): those that died without an end and were active in the two hours before;
- while the machine runs: those that a memory kill or stage 3 cost, as soon as memory has been fine for a minute;
- those that a usage limit stopped and that a crash or a shutdown of the PC ended since, once the limit has reset. An open session goes on by itself.

The guard looks once a minute whether one is due. A session that you ended yourself (`/exit`, Ctrl+D, `/clear`, `/logout`, its window closed) stays closed, one where you
pressed Esc at the limit does not go on, and a `-p` run is never brought back.

- A session counts as restored when its own SessionStart hook has reported a running process, not when tmux has opened a window. Otherwise the event row says `"ok": false` with the
  reason, the next session is told, and the window stays open and shows what happened. The guard has it tried once more after ten minutes.
- It starts through your login shell, because the service has a bare PATH, and in the folder that the conversation belongs to.
- It gets one sentence that says what happened and that background work is gone. A session that was stopped while it was idle gets none and only waits for you.
- A session that was brought back twice without coming to the end of a turn is left alone: its own work may be what brings the machine down.
- At most six per run and per hour, 15 s apart, and only while the memory level is `ok` and 5 GB are free (40 % of MemTotal on a small machine), because a session with its tool servers
  takes about 2 GB. What does not fit now is asked for again every minute.

`--dry-run` shows what would happen. By hand: `claude --resume <id>` in the folder of the session.

## Opt-out

`~/.claude/oomguard.local.json` (gitignored; absent means defaults):

| Key | Effect |
|---|---|
| `restore_enabled: false` | no restore spawn, `claude-restore` disabled |
| `shed_mode` | `none` (no stage 1), `own-builders` (default), `known-heavy` |
| `memory_high` | scope `MemoryHigh` for `bin/claude` (`8G`, `16384M`); unset = a third of MemTotal, at least 4 GiB, never more than half |
| `linger: false` | the installer does not run `loginctl enable-linger` (the doctor row then PASSes as opted out) |
| `tiers.warn` / `tiers.crit` | absolute MemAvailable / swap / psi numbers (MB) that replace the percent lines |
| `kill_policy.enabled: false` | crit stays at stage 0: no shed, no kill |
| `kill_policy.stage_holdoff_s`, `emergency_mb`, `idle_min` | stage timings |
| `protected_extra` | process names never touched (wins over `victims_extra`) |
| `victims_extra` | process names stage 2 may kill |

To drop the launcher from PATH, remove the `# >>> claude-workbench >>>` block from your shell start files.

## Small or headless machine

Every memory line follows MemTotal. Two rules:

- **Caps** (each session's scope `MemoryHigh`, and the machine-wide `CLAUDE_CODE_TOOL_MEMORY_LIMIT`): a third of MemTotal, at
  least 4 GiB, never more than half. With "MemTotal minus 4 GiB" a 30 GB computer crashed on 2026-12-22: several sessions
  together could take far more than there was. The rule stands in `installer/render.py` `machine_limits`; the two launchers repeat it.
- **memwatch lines**: percent of MemTotal; hysteresis stays 1024 MB and 60 s.

| Knob | Rule | 16 GB laptop (MemTotal 15650 MB) | 30 GB desktop (MemTotal 30669 MB) |
|---|---|---|---|
| scope `MemoryHigh` (per session, also the tmux server) | a third, 4 GiB to 50 % | 5216M | 10223M |
| `CLAUDE_CODE_TOOL_MEMORY_LIMIT` (one cgroup, all sessions) | same | 5216M | 10223M |
| warn `mem_available_mb` | 15 % | 2347 | 4600 |
| crit `mem_available_mb` | 8 % | 1252 | 2453 |
| `kill_policy.emergency_mb` | 4 % | 626 | 1226 |
| subagents and workflow agents, each | one per 3800 MB of memory and per two processor threads, whichever is fewer, in 2..32 | 4 | 8 |
| start of an index build | free: 300 MB + 0.045 MB per code file + 1 GB | the same | the same |

`"memory_high": "12G"` in `oomguard.local.json` and `env.CLAUDE_CODE_TOOL_MEMORY_LIMIT` in `settings.user.json` pin other values. A
local `tiers` number stays absolute and wins.

- **Tool cap:** not per session: every session's tool commands share that one cgroup, so one type-check
  plus another session's vitest must fit in it. A tool killed by it shows as rc 137 / signal 9; the
  doctor's `mod-tests` row then says "stopped by the memory limit". A value already in
  `settings.user.json` is yours and is kept.
- **Linger:** the installer runs `loginctl enable-linger <you>` (no sudo; polkit allows it for
  yourself). The user manager then starts at boot, so `claude-memwatch` runs from boot,
  `claude-restore` runs at boot (see "What comes back"), and scopes and the tmux server survive logout. Opt out with `"linger": false`; the doctor
  row `linger` FAILs when the guard is installed without it.
- **tmux:** sessions come back into tmux. Without it the doctor's `restore-unit` row WARNs, and the notice
  of stage 3 names the command instead of a promise; the session is still stopped (it saves the machine). `sudo apt-get install -y tmux`.
- **zram:** when swap is under half of RAM and no zram is active, the end-of-run checklist prints
  a one-time `systemd-zram-generator` command (`zram-fraction = 0.5`, `max-zram-size = 8192`, zstd:
  zram-generator 0.3.x on Ubuntu 22.04 ignores `zram-size`, 1.x still accepts the pair). The
  installer never runs it.
- **No desktop:** `notify-send`, `canberra-gtk-play` and `pw-play` are skipped on a server (no
  toasts there); the OOM guard reports through the journal and the SessionStart notice line.
- **No user manager** (container, SSH without a bus): the PATH block is still written; the
  `oomguard` post step reports `SKIP`, never `FAIL`.

## Windows

The sentinel does not run there: it prints `unsupported` and writes `{"level":"ok","unsupported":true}`; the statusline stays silent; the installer and doctor print SKIP rows; `bin/claude` is never on a PowerShell PATH. Nor are sessions brought back, because that needs tmux.

## Not doing

- Killing browser parents or any user-launched process outside the victim classes.
- A second kill daemon next to systemd-oomd.
- Anything that needs sudo (system-wide `DefaultOOMPolicy`, swap size): that lives in the go-live plan.
