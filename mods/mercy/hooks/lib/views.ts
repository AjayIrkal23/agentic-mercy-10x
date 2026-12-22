// Pure view models for the pulse UI: the status line, the action band and the pane rows.
// The render hooks only map these to elements, so every surface draws the same facts.

import type { Deck, Ledger, PulseView, RepoFacts } from '../../types'
import { contextLabel, deckBand } from './deckviews'
import { ago, clip, compact, duration, usd } from './format'
import { lastEvidenceAt, loops, runningAgents } from './ledger'
import { shortPath } from './paths'

export type Snapshot = {
  now: number
  ledger: Ledger
  brain: RepoFacts | null
  contextTokens: number
  /** Share of the model's whole window. */
  contextPct: number
  costUsd: number
  resumeLabel?: string
  /** The deck's watched state, and the host's minutes east of UTC for clock labels. */
  deck?: Deck
  offset?: number
  errors?: number
}

/**
 * Workflow facts only: model, context, cost and git live in the settings status line. Claude Code writes the name of the mod in front of it.
 * Undefined, which clears the line, when there is nothing to say: for a long time a row "⚠ mercy: mercy" stood under every prompt.
 */
export function statusText(s: Snapshot): string | undefined {
  const l = s.ledger
  const files = Object.values(l.files).filter(f => f.code).length
  const parts: string[] = []
  if (files) parts.push(`✎ ${files}`)
  const ev = lastEvidenceAt(l)
  if (ev) parts.push(`✓ checks ${ago(s.now, ev)}`)
  const todos = s.deck?.todos ?? []
  if (todos.length) parts.push(`☑ ${todos.filter(t => t.status === 'completed').length}/${todos.length}`)
  const ci = s.deck?.ci?.overall
  if (ci === 'fail' || ci === 'pending' || ci === 'pass') parts.push(`CI ${ci === 'fail' ? '✗' : ci === 'pending' ? '◌' : '✓'}`)
  const agents = runningAgents(l).length
  if (agents) parts.push(`⚙ ${agents} agent${agents > 1 ? 's' : ''}`)
  if (s.resumeLabel) parts.push(`⏰ resume ${s.resumeLabel}`)
  if (s.errors) parts.push(`⚠ ${s.errors} hook error${s.errors > 1 ? 's' : ''}`)
  const mem = s.deck?.mem?.level
  if (mem === 'warn' || mem === 'crit') parts.push(`mem ${mem === 'crit' ? '✗' : '⚠'}`) // numbers: the Python status line
  return parts.join(' · ') || undefined
}

export type BandAction = { key: string; label: string; prompt?: string; command?: 'hide' | 'cancel-resume' | 'open-pane' | 'open-ci' | 'open-mem' }
export type BandModel = { lines: string[]; actions: BandAction[] }

/** Only what the user can act on; undefined keeps the band empty. */
export function bandModel(s: Snapshot): BandModel | undefined {
  const lines: string[] = []
  const actions: BandAction[] = []
  const loop = loops(s.ledger)[0]
  if (loop) {
    lines.push(`⟳ \`${clip(loop.command, 48)}\` failed ${loop.n}× with the same error`)
    actions.push({ key: 'debug', label: 'Root-cause it', prompt: `\`${loop.command}\` keeps failing with: ${clip(loop.sig, 160)}. Find the root cause before you run it again.` })
  }
  if (s.resumeLabel) {
    lines.push(`⏰ the last turn was cut off; it continues by itself at ${s.resumeLabel}`)
    actions.push({ key: 'cancel-resume', label: 'Cancel resume', command: 'cancel-resume' })
  }
  for (const d of deckBand(s)) {
    lines.push(d.line)
    if (d.label) actions.push({ key: d.key, label: d.label, prompt: d.prompt, command: d.command })
  }
  if (s.deck?.ci?.overall === 'fail') actions.push({ key: 'ci-pane', label: 'Checks', command: 'open-ci' })
  if (lines.length === 0) return undefined
  actions.push({ key: 'pane', label: 'Pulse', command: 'open-pane' }, { key: 'hide', label: 'Hide', command: 'hide' })
  return { lines, actions }
}

export const VIEWS: readonly PulseView[] = ['overview', 'usage', 'git', 'ci', 'todo', 'today', 'files', 'commands', 'agents', 'brain', 'memory']
/** The pane's tab hotkeys: mnemonic letters (a Button hotkey is one digit or lowercase letter). */
export const VIEW_KEYS: Record<PulseView, string> = {
  overview: 'o', usage: 'u', git: 'g', ci: 'i', todo: 't', today: 's', files: 'f', commands: 'c', agents: 'a', brain: 'b', memory: 'm',
}

export function paneRows(view: PulseView, s: Snapshot, width: number): string[] {
  const w = Math.max(30, width)
  const l = s.ledger
  const fit = (t: string): string => clip(t, w)
  const ev = lastEvidenceAt(l)
  if (view === 'files') {
    const files = Object.values(l.files).sort((a, b) => b.lastAt - a.lastAt)
    if (!files.length) return ['No files edited this session.']
    // ● = code changed after the last passing test, type check or build
    return files.slice(0, 40).map(f => fit(`${f.code && f.lastAt > ev ? '●' : '·'} ${shortPath(f.path, 3)}  ×${f.edits}  ${ago(s.now, f.lastAt)}${f.agents.some(a => a) ? '  (subagent)' : ''}`))
  }
  if (view === 'commands') {
    if (!l.commands.length) return ['No Bash commands yet.']
    return l.commands.slice(-30).reverse().map(c => fit(`${c.ok ? '✓' : '✗'} ${c.kinds.filter(k => k !== 'other').join('+') || 'cmd'}  ${duration(c.ms)}  ${c.command.replace(/\s+/g, ' ')}`))
  }
  if (view === 'agents') {
    if (!l.agents.length) return ['No subagents yet.']
    return l.agents.slice(-25).reverse().map(a => fit(`${a.endedAt === undefined ? '⚙' : a.ok === false ? '✗' : '✓'} ${a.type}${a.model ? ` [${a.model}]` : ''}  ${a.endedAt ? duration(a.endedAt - a.startedAt) : `${duration(s.now - a.startedAt)} running`}  ${a.description}`))
  }
  if (view === 'brain') {
    const f = s.brain
    if (!f) return ['No repo brain yet (not in a git repo, or nothing learned).']
    return [
      fit(`${f.name} · ${f.sessions} session(s) · toolchain: ${[f.packageManager, ...f.stack].filter(Boolean).join(', ') || '?'}`),
      ...Object.values(f.commands).map(k => fit(`${k.lastOk ? '✓' : '✗'} ${k.kind}  ${k.command}  (${k.passes} pass / ${k.fails} fail)`)),
      ...f.fixes.slice(-5).map(x => fit(`fix: ${x.command} ← ${x.files.join(', ')}`)),
      ...f.notes.slice(-6).map(n => fit(`note: ${n.text}`)),
    ]
  }
  return [
    fit(`Turn ${l.turn} · session ${duration(s.now - l.startedAt)} · tools ${compact(Object.values(l.tools).reduce((a, b) => a + b, 0))} · errors ${compact(Object.values(l.errors).reduce((a, b) => a + b, 0))}`),
    fit(`Context ${contextLabel(s)} · cost ${usd(s.costUsd) || '?'} · tokens in ${compact(l.usage.input + l.usage.cacheRead + l.usage.cacheWrite)} out ${compact(l.usage.output)}`),
    fit(`Files edited ${Object.keys(l.files).length} · last passing check ${ev ? ago(s.now, ev) : 'none yet'}`),
    fit(`Agents ${l.agents.length} (${runningAgents(l).length} running) · skills loaded ${l.skills.length} · MCP servers used ${Object.keys(l.mcp).length}`),
    ...(s.resumeLabel ? [fit(`Continues by itself at ${s.resumeLabel}`)] : []),
    ...loops(l).slice(0, 3).map(f => fit(`⟳ ${f.command} failed ${f.n}×: ${f.sig}`)),
  ]
}
