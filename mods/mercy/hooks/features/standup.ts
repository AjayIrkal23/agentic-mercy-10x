// Today's standup: made once, at the first session of the day in a repository, from his
// commits, this session and the open tasks. The pane shows it (tab s), `/standup` prints it.

import type { EngineInterface, On } from 'claude-code'
import { update } from 'claude-code'

import type { Card, Standup } from '../../types'
import { hostOffsetMinutes, noteError, rt, ui } from '../lib/runtime'
import { snapshot } from '../lib/snap'
import { PANE_ID } from '../lib/specs'
import { dayKey, parseLog, standupDays, standupMarkdown, withCard } from '../lib/standup'

const DECK = { plugin: 'mercy', key: 'deck' } as const
const VIEW = { plugin: 'mercy', key: 'view' } as const
const CARDS = { plugin: 'mercy', key: 'cards' } as const

async function makeStandup($: EngineInterface): Promise<Standup | undefined> {
  const root = rt.repoRoot
  if (!root) return undefined
  const now = await $.clock.now()
  const days = standupDays(now, hostOffsetMinutes())
  const email = await $.process.run(['git', 'config', 'user.email'], { cwd: root, timeoutMs: 3000, env: rt.gitEnv }).then(r => r.stdout.trim(), () => '')
  const argv = ['git', '--no-optional-locks', 'log', `--since=${days} days ago 00:00`, '--no-merges', '--format=%h%x1f%s%x1f%ct', ...(email ? [`--author=${email}`] : [])]
  const out = await $.process.run(argv, { cwd: root, timeoutMs: 5000, env: rt.gitEnv }).then(r => (r.exitCode === 0 ? r.stdout : ''), () => '')
  const since = days === 1 ? 'yesterday' : `${days} days ago`
  const standup: Standup = { day: dayKey(now, hostOffsetMinutes()), markdown: standupMarkdown(parseLog(out), since, snapshot(now), rt.deck), at: now }
  rt.deck.standup = standup
  await $.store.set(`standup:${root}`, standup)
  await $.state.set(DECK, rt.deck)
  return standup
}

function later($: EngineInterface, ms: number, job: () => Promise<unknown>): void {
  $.clock.after(ms, () => void job().catch(err => noteError('standup', err)))
}

export function registerStandup(on: On): void {
  // runs inside deck.tsx's session.start (registered earlier), after rt.deck is settled
  on('session.start', { isInteractive: true }, async ($, e, next) => {
    try {
      if (rt.repoRoot) {
        const standup = (await $.store.get(`standup:${rt.repoRoot}`)) as Standup | undefined
        if (standup?.markdown) rt.deck.standup = standup
        await $.state.set(DECK, rt.deck)
        if (standup?.day !== dayKey(await $.clock.now(), hostOffsetMinutes())) {
          later($, 4000, async () => (await makeStandup($)) && ui().toasts === 'all' && $.ui.toast("mercy: today's standup is ready (pane, s)", { timeoutMs: 6000 }))
        }
      }
    } catch (err) {
      noteError('standup start', err)
    }
    return next(e)
  })

  on('ui.press', { requestId: PANE_ID }, async ($, e, next) => {
    const r = await next(e)
    try {
      const force = e.element === 'refresh'
      const view = force ? (await $.state.get(VIEW)).value : e.element.replace(/^tab-/, '')
      if (view === 'today' && (force || !rt.deck.standup)) later($, 0, () => makeStandup($))
    } catch (err) {
      noteError('standup refresh', err)
    }
    return r
  })

  on('command.run', { command: 'standup' }, async $ => {
    try {
      const s = await makeStandup($)
      if (!s) return { text: 'standup: not in a git repo.' }
      rt.cardSeq = Math.max(s.at, rt.cardSeq + 1)
      const card: Card = { id: rt.cardSeq, command: 'standup', title: 'Standup', markdown: s.markdown, copy: s.markdown, at: s.at }
      await update($, CARDS, all => withCard(all, card))
      return { text: `standup #${card.id}: ready for ${s.day}` }
    } catch (err) {
      noteError('/standup', err)
      return { text: `/standup failed: ${err instanceof Error ? err.message : String(err)}` }
    }
  })
}
