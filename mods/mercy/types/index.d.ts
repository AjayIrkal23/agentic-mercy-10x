// The mercy plugin's $.state contract: every value the plugin keeps for the session,
// in one place. Self-contained (no imports): `claude plugin validate` holds every
// $.state key the hooks name to this file, and the hooks import these types from it.

export type CommandKind =
  | 'test' | 'typecheck' | 'lint' | 'format' | 'build' | 'install'
  | 'server' | 'watch' | 'git-commit' | 'git-push' | 'git' | 'other'

export type VerifyKind = 'test' | 'typecheck' | 'lint' | 'build'

export type FileTouch = { path: string; edits: number; lastAt: number; agents: string[]; code: boolean }
export type CommandRun = { key: string; command: string; kinds: CommandKind[]; verify: VerifyKind[]; ok: boolean; at: number; ms: number; turn: number; agent: string; error?: string }
export type AgentRun = { toolUseId: string; id?: string; type: string; description: string; model?: string; background: boolean; startedAt: number; endedAt?: number; ok?: boolean; tokens?: number; tools?: number }
export type Failure = { n: number; sig: string; lastAt: number; command: string }

export type Ledger = {
  sessionId: string
  startedAt: number
  turn: number
  files: Record<string, FileTouch>
  commands: CommandRun[]
  failures: Record<string, Failure>
  lastPass: Partial<Record<VerifyKind, number>>
  tools: Record<string, number>
  errors: Record<string, number>
  mcp: Record<string, number>
  skills: string[]
  agents: AgentRun[]
  usage: { input: number; output: number; cacheRead: number; cacheWrite: number }
  turnEdits: Record<string, number>
}

/** A command the repo brain saw pass or fail, kept across sessions. */
export type KnownCommand = { command: string; kind: VerifyKind; passes: number; fails: number; lastAt: number; lastOk: boolean; ms: number }

/** A failure that a later passing run of the same command resolved. */
export type FixNote = { command: string; error: string; files: string[]; at: number }

/** What the brain knows about one repo, persisted in $.store under `repo:<root>`. */
export type RepoFacts = {
  root: string
  name: string
  packageManager?: string
  stack: string[]
  commands: Record<string, KnownCommand>
  fixes: FixNote[]
  notes: Array<{ text: string; at: number }>
  sessions: number
  updatedAt: number
  /** He had it forget the repository then: nothing older comes back, whatever another open session still holds. */
  forgottenAt?: number
}

export type Health = {
  features: Record<string, 'on' | 'off' | 'error'>
  errors: number
  lastError?: string
}

export type PulseView = 'overview' | 'usage' | 'git' | 'ci' | 'todo' | 'today' | 'files' | 'commands' | 'agents' | 'brain' | 'memory'

export type MemLevel = 'ok' | 'warn' | 'crit'
/** state/mem-pressure.json as the mod reads it (hooks/tools/memwatch.py writes it every 5 s). */
export type MemState = {
  level: MemLevel
  rawLevel: MemLevel
  ts: number
  stale: boolean
  unsupported: boolean
  memAvailableMb?: number
  swapFreePct?: number
  psi?: number
  top: Array<{ name: string; rssMb: number; unit?: string }>
  stuck: number
  shed: number
  restorePending: boolean
}

/** UI loudness: full (everything), focus (no auto pane, failure toasts only), quiet (status line only), off. */
export type UiMode = 'full' | 'focus' | 'quiet' | 'off'
/** `/ui` overrides, kept across sessions in $.store `ui:prefs`; unset fields fall back to userConfig. */
export type UiPrefs = { mode?: UiMode; sound?: boolean; notify?: boolean; pane?: boolean }

export type GitFile = { path: string; state: string; add: number; del: number }
export type GitState = {
  branch: string
  /** HEAD's commit id; a change (a commit, pull or checkout from anywhere) re-probes the indexes. */
  head?: string
  upstream?: string
  ahead: number
  behind: number
  staged: number
  modified: number
  untracked: number
  conflicts: number
  /** Every changed path; `files` keeps the first 40. */
  total: number
  files: GitFile[]
  commits: Array<{ sha: string; subject: string; at: number }>
  at: number
}

export type CheckState = 'pass' | 'fail' | 'pending' | 'skip'
export type CiCheck = { name: string; state: CheckState; url?: string }
export type CiState = {
  source: 'pr' | 'runs' | 'none' | 'error'
  overall: CheckState | 'none'
  pr?: { number: number; title: string; url: string; state: string; draft: boolean; review?: string }
  checks: CiCheck[]
  error?: string
  at: number
}

export type Todo = { id: string; text: string; status: 'pending' | 'in_progress' | 'completed' }
export type TurnStat = { at: number; ms: number; input: number; output: number; costUsd: number; ctxPct: number }
export type Limit = { kind: string; percent: number; resetsAt?: string }

/** Today's standup, made by itself at the first session of the day in a repo. */
export type Standup = { day: string; markdown: string; at: number }

/** What the deck watches for the pane, band, toasts and sound. */
export type Deck = {
  sessionId?: string
  git?: GitState
  ci?: CiState
  standup?: Standup
  /** The OOM guard's state (memwatch); unset when the file is missing or never read. */
  mem?: MemState
  todos: Todo[]
  turns: TurnStat[]
  limits: Limit[]
  prefs: UiPrefs
}

/** A slash command's card, drawn in the transcript by a CommandOutput hook; the model reads only its one-line text. */
export type Card = { id: number; command: string; title: string; markdown: string; copy?: string; at: number }

declare module 'claude-code' {
  interface PluginState {
    mercy: {
      ledger: Ledger
      brain: RepoFacts | null
      health: Health
      view: PulseView
      bandHidden: boolean
      deck: Deck
      cards: Record<string, Card>
    }
  }
}
