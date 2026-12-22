import { describe, expect, test } from 'claude-code/testing'

import { emptyLedger, recordEdit } from '../hooks/lib/ledger'
import { dayKey, parseLog, standupDays, standupMarkdown, withCard } from '../hooks/lib/standup'

describe('standup and cards: pure rules', () => {
  test('the day follows the local offset across midnight UTC; a Monday looks back to Friday', () => {
    expect(dayKey(Date.UTC(2026, 9, 5, 20, 0), 330)).toBe('2026-10-06')
    expect(dayKey(Date.UTC(2026, 9, 5, 20, 0), 0)).toBe('2026-10-05')
    expect(standupDays(Date.UTC(2026, 9, 5, 9, 0), 0)).toBe(3) // Monday
    expect(standupDays(Date.UTC(2026, 9, 6, 9, 0), 0)).toBe(1)
    expect(standupDays(Date.UTC(2026, 9, 4, 9, 0), 0)).toBe(2)
  })
  test('commits, this session and open tasks make the text; done tasks are not "next"', () => {
    const l = emptyLedger('s', 0)
    recordEdit(l, '/r/src/a.ts', 10, '')
    const snap = { now: 60_000, ledger: l, brain: null, contextTokens: 0, contextPct: 0, costUsd: 0 }
    const deck = { todos: [{ id: '1', text: 'ship it', status: 'pending' as const }, { id: '2', text: 'old', status: 'completed' as const }], turns: [], limits: [], prefs: {} }
    const md = standupMarkdown(parseLog('abc1234\x1ffeat: export\x1f1000\n\n'), 'yesterday', snap, deck)
    expect(md).toContain('- feat: export (`abc1234`)')
    expect(md).toContain('edited 1 file(s) (src/a.ts)'.replace('src/', '…/src/'))
    expect(md).toContain('- ship it')
    expect(md).not.toContain('old')
    expect(md).toContain('- none')
  })
  test('cards keep the newest 30 and replace by id', () => {
    const card = (id: number) => ({ id, command: 'wrapup', title: 't', markdown: 'm', at: id })
    let all = {}
    for (let i = 1; i <= 35; i++) all = withCard(all, card(i))
    expect(Object.keys(all).length).toBe(30)
    expect(withCard(all, { ...card(35), title: 'new' })['35']?.title).toBe('new')
  })
})
