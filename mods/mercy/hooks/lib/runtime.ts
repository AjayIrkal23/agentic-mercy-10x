// The plugin's in-memory runtime, shared by every feature file. One plugin environment
// holds one copy; a hot reload starts it over, and session.start restores what matters
// from $.state. No `$` here: features own their engine calls.

import type { PluginOptions, Timer } from 'claude-code'

import type { Deck, Health, Ledger, RepoFacts, UiMode } from '../../types'
import type { Flags } from './deck'
import { flags } from './deck'
import { gitEnv } from './gitenv'
import { emptyLedger } from './ledger'
import { statePathFrom } from './paths'

type OnOff = 'on' | 'off'

export type Options = {
  brain: OnOff
  autoResume: OnOff
  spawnText: OnOff
  pulse: UiMode
  sound: OnOff
  soundAfter: number // seconds a turn runs before its end sounds and toasts
  notify: OnOff
  notifyAfter: number // seconds a turn runs before its end sends a desktop notification
  quietHours: string
  paneAuto: OnOff
  ci: OnOff
}

/**
 * Fallbacks for a value missing from `options`. The engine fills each field from the
 * plugin.json `userConfig` default before `register` runs, so the manifest is the source.
 */
export const DEFAULTS: Options = {
  brain: 'on',
  autoResume: 'on',
  spawnText: 'off',
  pulse: 'full',
  sound: 'on',
  soundAfter: 20,
  notify: 'on',
  notifyAfter: 60,
  quietHours: '',
  paneAuto: 'on',
  ci: 'on',
}

function pick<T extends string>(v: unknown, allowed: readonly T[], fallback: T): T {
  return typeof v === 'string' && (allowed as readonly string[]).includes(v) ? (v as T) : fallback
}

function seconds(v: unknown, fallback: number): number {
  return typeof v === 'number' && Number.isFinite(v) ? Math.max(0, Math.min(3600, Math.round(v))) : fallback
}

export function parseOptions(raw: PluginOptions | undefined): Options {
  const o = raw ?? {}
  const onOff = (key: 'brain' | 'autoResume' | 'spawnText' | 'sound' | 'notify' | 'paneAuto' | 'ci'): OnOff => pick(o[key], ['on', 'off'], DEFAULTS[key])
  return {
    brain: onOff('brain'),
    autoResume: onOff('autoResume'),
    spawnText: onOff('spawnText'),
    pulse: pick(o['pulse'], ['full', 'focus', 'quiet', 'off'], DEFAULTS.pulse),
    sound: onOff('sound'),
    soundAfter: seconds(o['soundAfter'], DEFAULTS.soundAfter),
    notify: onOff('notify'),
    notifyAfter: seconds(o['notifyAfter'], DEFAULTS.notifyAfter),
    quietHours: typeof o['quietHours'] === 'string' ? o['quietHours'] : DEFAULTS.quietHours,
    paneAuto: onOff('paneAuto'),
    ci: onOff('ci'),
  }
}

export type Runtime = {
  options: Options
  interactive: boolean
  /** The session waits for the next prompt after a turn: a terminal, or one served to Remote Control. A `-p` run ends. */
  stays: boolean
  sessionId: string
  repoRoot: string | undefined
  branch: string | undefined
  /** For every start of git (lib/gitenv.ts), so that it runs no program that the open repository names. */
  gitEnv: Record<string, string>
  hooksDir: string
  python: string[]
  windows: boolean; systemRoot: string | undefined // lib/os.ts: `OS` and `SystemRoot` of the engine env, set once at session start
  ledger: Ledger
  brain: RepoFacts | null
  /** The brain as last read from or written to $.store: the base its merge measures deltas against. */
  brainBase: RepoFacts | null
  /** Command runs after this time are not in the brain yet. */
  brainCursor: number
  health: Health
  contextTokens: number
  contextPct: number
  costUsd: number
  lastFlush: number
  resumeTimer: Timer | undefined
  resumeAt: number | undefined
  /** Claude Code itself waits for the reset and shows when: the plan here is only the second line, and its time stays off the screen. */
  resumeNative: boolean
  /** A stop on an API error is saved in $.store and the session has not gone on since. */
  resumeSaved: boolean
  resumeAttempts: number
  /** What the deck UI watches (git, CI, todos, per-turn usage, limits, /ui prefs). */
  deck: Deck
  cardSeq: number // last command card id (clock-based)
  lastSoundAt: number // 3 s throttle
  /** Session cost when the current main turn started, for its per-turn cost. */
  turnCostBase: number
  /** What features/model-caps.ts changed this session, for `/mercy status`. */
  modelCaps: { applied: number; last: string | undefined }
  /** Repeating `$.clock.every` pollers by name; session.end cancels them all. */
  timers: Map<string, Timer>
}

export function freshRuntime(options: Options): Runtime {
  return {
    options,
    interactive: false,
    stays: false,
    sessionId: '',
    repoRoot: undefined,
    branch: undefined,
    gitEnv: gitEnv(),
    hooksDir: '',
    python: ['python3'],
    windows: false, systemRoot: undefined,
    ledger: emptyLedger('', 0),
    brain: null,
    brainBase: null,
    brainCursor: 0,
    health: { features: {}, errors: 0 },
    contextTokens: 0,
    contextPct: 0,
    costUsd: 0,
    lastFlush: 0,
    resumeTimer: undefined,
    resumeAt: undefined,
    resumeNative: false,
    resumeSaved: false,
    resumeAttempts: 0,
    deck: { todos: [], turns: [], limits: [], prefs: {} },
    cardSeq: 0,
    lastSoundAt: 0,
    turnCostBase: 0,
    modelCaps: { applied: 0, last: undefined },
    timers: new Map(),
  }
}

/** Starts (or restarts) the named repeating poller; one per name. */
export function keepTimer(name: string, timer: Timer): void {
  rt.timers.get(name)?.cancel()
  rt.timers.set(name, timer)
}

/** Cancels every named poller (session.end). */
export function dropTimers(): void {
  for (const t of rt.timers.values()) t.cancel()
  rt.timers.clear()
}

/** The one runtime of this plugin environment; register() replaces its options. */
export const rt: Runtime = freshRuntime(DEFAULTS)

/** What the current UI mode turns on: `/ui` prefs over the userConfig defaults. */
export function ui(): Flags {
  const o = rt.options
  return flags(rt.deck.prefs.mode ?? o.pulse, rt.deck.prefs, { sound: o.sound === 'on', notify: o.notify === 'on', paneAuto: o.paneAuto === 'on' })
}

export function noteError(where: string, err: unknown): void {
  rt.health.errors += 1
  rt.health.lastError = `${where}: ${err instanceof Error ? err.message : String(err)}`.slice(0, 300)
}

/** Fresh on/off rows, keeping a feature whose register() threw marked `error`. */
export function withErrors(prev: Health['features'], fresh: Record<string, 'on' | 'off'>): Health['features'] {
  const out: Health['features'] = { ...fresh }
  for (const [k, v] of Object.entries(prev)) if (v === 'error') out[k] = 'error'
  return out
}

/** Feature on/off rows for `/mercy status` and the pulse pane. */
export function featureHealth(o: Options): Record<string, 'on' | 'off'> {
  return { modelCaps: 'on', brain: o.brain, resume: o.autoResume, spawnText: o.spawnText, pulse: o.pulse === 'off' ? 'off' : 'on', sound: o.sound, notify: o.notify, ci: o.ci }
}

/** The `$.store` key of one session's saved stop. */
export function resumeKey(sessionId: string): string {
  return `resume:${sessionId}`
}

/** Cancels a scheduled auto-resume; true when a stop was saved (the caller deletes its store key). */
export function dropResume(): boolean {
  const had = rt.resumeSaved || rt.resumeAt !== undefined
  rt.resumeTimer?.cancel()
  rt.resumeTimer = undefined
  rt.resumeAt = undefined
  rt.resumeNative = false
  rt.resumeSaved = false
  return had
}

/** What hooks/stop-failure-log.py saved about a usage limit. Without it nobody goes on: hooks/session-ledger.py removes it when he closes the session. */
export function stopFile(): string {
  return statePathFrom(rt.hooksDir, `${rt.sessionId}.stop-failure.json`)
}

/** Minutes east of UTC on this host (the mod environment has no Intl guarantee). */
export function hostOffsetMinutes(): number {
  return -new Date().getTimezoneOffset()
}
