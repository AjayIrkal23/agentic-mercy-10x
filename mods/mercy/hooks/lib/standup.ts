// Pure side of the daily standup and the command cards: which day it is, how far back to
// look, the markdown, and the map of cards kept for the transcript.

import type { Card, Deck } from '../../types'
import { ciLine } from './deckviews'
import { clip } from './format'
import { loops } from './ledger'
import { shortPath } from './paths'
import type { Snapshot } from './views'

export type Commit = { sha: string; subject: string; at: number }

/** `2026-10-05` in the host's local time. */
export function dayKey(now: number, offsetMinutes: number): string {
  return new Date(now + offsetMinutes * 60_000).toISOString().slice(0, 10)
}

/** How far back a standup looks: the last workday (Monday → Friday, Sunday → Friday). */
export function standupDays(now: number, offsetMinutes: number): number {
  const dow = new Date(now + offsetMinutes * 60_000).getUTCDay()
  return dow === 1 ? 3 : dow === 0 ? 2 : 1
}

/** `git log --format=%h%x1f%s%x1f%ct` */
export function parseLog(out: string): Commit[] {
  return out.split('\n').map(l => l.split('\x1f')).filter(p => p[0] && p[1] !== undefined).map(([sha, subject, ct]) => ({ sha: sha ?? '', subject: subject ?? '', at: Number(ct) * 1000 }))
}

export function standupMarkdown(commits: readonly Commit[], sinceLabel: string, s: Snapshot, deck: Deck | undefined): string {
  const files = Object.values(s.ledger.files).sort((a, b) => b.lastAt - a.lastAt)
  const doing = deck?.todos.filter(t => t.status !== 'completed') ?? []
  const blockers = [
    ...(deck?.ci?.overall === 'fail' ? [`CI failing: ${ciLine(deck.ci)}`] : []),
    ...loops(s.ledger).slice(0, 2).map(f => `\`${clip(f.command, 50)}\` keeps failing`),
  ]
  return [
    `### Standup (since ${sinceLabel})`,
    '**Done**',
    ...(commits.length ? commits.slice(0, 15).map(c => `- ${c.subject} (\`${c.sha}\`)`) : ['- no commits']),
    ...(files.length ? [`- This session: edited ${files.length} file(s) (${files.slice(0, 5).map(f => shortPath(f.path, 2)).join(', ')}${files.length > 5 ? ', …' : ''})`] : []),
    '**Next**',
    ...(doing.length ? doing.slice(0, 6).map(t => `- ${t.text}`) : ['- (no open tasks)']),
    '**Blockers**',
    ...(blockers.length ? blockers.map(b => `- ${b}`) : ['- none']),
  ].join('\n')
}

/** The cards map with `card` added, keeping the newest 30. */
export function withCard(all: Record<string, Card> | undefined, card: Card): Record<string, Card> {
  const kept = Object.values(all ?? {}).filter(c => c.id !== card.id).sort((a, b) => b.id - a.id).slice(0, 29)
  return Object.fromEntries([card, ...kept].map(c => [String(c.id), c]))
}
